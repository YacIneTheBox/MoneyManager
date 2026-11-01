import base64
import calendar
from datetime import date
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple
import httpx
from dotenv import load_dotenv
from app.schemas import ALLOWED_CATEGORIES, TransactionClassifiedResponse, normalize_category

load_dotenv()

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma2:2b")
OLLAMA_VISION_MODEL = os.getenv("OLLAMA_VISION_MODEL", "qwen3.5:9b")

DATE_ISO_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
DATE_SLASH_RE = re.compile(r"\b0?(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?\b")
AMOUNT_RE = re.compile(
    r"(?:[-+]?\s*\d+(?:[.,]\d{1,2})\s*(?:EUR|€|euro|euros|\$)?)|(?:[-+]?\s*\d+\s*(?:EUR|€|euro|euros|\$))",
    re.IGNORECASE,
)
FALLBACK_FLOAT_RE = re.compile(r"[-+]?\d+(?:[.,]\d{1,2})?")

KEYWORD_CATEGORY_MAP: List[Tuple[Tuple[str, ...], str, bool]] = [
    (
        ("carrefour", "leclerc", "lidl", "auchan", "intermarche", "super u", "u express", "monoprix", "franprix", "casino", "picard", "biocoop", "aldi"),
        "Groceries",
        False,
    ),
    (
        ("bistrot", "restaurant", "mcdo", "mcdonald", "burger king", "kfc", "kebab", "tacos", "sushi", "pizza", "boulangerie", "paul", "starbucks", "cafe", "bar ", "joker bar", "uber eats", "deliveroo", "rayan"),
        "Dining",
        False,
    ),
    (
        ("irigo", "sncf", "trainline", "ratp", "navigo", "uber", "bolt", "blablacar", "totalenergies", "esso", "shell", "parking", "peage", "tram", "bus"),
        "Transport",
        False,
    ),
    (
        ("leroy merlin", "decathlon", "amazon", "fnac", "darty", "ikea", "zara", "h&m", "uniqlo", "action", "boulanger", "cdiscount", "vinted"),
        "Shopping",
        False,
    ),
    (
        ("edf", "engie", "eau ", "veolia", "loyer", "foncia", "assurance", "maif", "macif", "allianz", "impots"),
        "Utilities",
        True,
    ),
    (
        ("netflix", "spotify", "deezer", "disney", "prime video", "youtube", "icloud", "chatgpt", "openai", "claude", "basic-fit", "basic fit", "fitness", "orange", "sosh", "free mobile", "free telecom", "sfr", "bouygues"),
        "Subscriptions",
        True,
    ),
    (
        ("pharmacie", "doctolib", "medecin", "dentiste", "optique", "mutuelle", "hopital", "laboratoire"),
        "Health",
        False,
    ),
    (
        ("cinema", "pathe", "gaumont", "ugc", "concert", "theatre", "bowling", "laser", "steam", "playstation", "nintendo"),
        "Entertainment",
        False,
    ),
]


def extract_date_from_text(raw_text: str, ref_date: Optional[date] = None) -> Optional[date]:
    """
    Extrait une date explicite depuis le libellé (ex: '26/10', '028/10', '25/10/2026', '2026-10-25').
    """
    ref = ref_date or date.today()

    iso_match = DATE_ISO_RE.search(raw_text)
    if iso_match:
        year, month, day = map(int, iso_match.groups())
        try:
            return date(year, month, day)
        except ValueError:
            pass

    for match in DATE_SLASH_RE.finditer(raw_text):
        # Ignorer si c'est précédé ou suivi immédiatement d'un symbole monétaire (ex: 5.90 euro)
        span_start, span_end = match.span()
        sep = raw_text[span_start:span_end]
        if "." in sep and not "/" in sep and not "-" in sep:
            # Ne traiter 'DD.MM.YYYY' avec points que s'il y a 3 parties (année incluse)
            if not match.group(3):
                continue

        day_str, month_str, year_str = match.groups()
        day_val = int(day_str)
        month_val = int(month_str)
        if year_str:
            year_val = int(year_str)
            if year_val < 100:
                year_val += 2000
        else:
            year_val = ref.year
            if month_val > ref.month and (month_val - ref.month) >= 10:
                year_val -= 1

        if 1 <= month_val <= 12:
            max_day = calendar.monthrange(year_val, month_val)[1]
            if 1 <= day_val <= max_day:
                return date(year_val, month_val, day_val)

    return None


def extract_amount_from_text(raw_text: str) -> Optional[float]:
    """
    Extrait de manière déterministe le montant financier depuis le libellé brut,
    après suppression des motifs de dates (ex: 26/10) pour éviter toute confusion.
    """
    cleaned = DATE_ISO_RE.sub(" ", raw_text)
    cleaned = re.sub(r"\b0?\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", " ", cleaned)
    cleaned = re.sub(r"\b0?\d{1,2}-\d{1,2}-\d{2,4}\b", " ", cleaned)

    matches = AMOUNT_RE.findall(cleaned)
    if matches:
        candidate = matches[-1]
        num_match = FALLBACK_FLOAT_RE.search(candidate)
        if num_match:
            val = float(num_match.group(0).replace(",", "."))
            return round(abs(val), 2)

    decimal_matches = re.findall(r"[-+]?\d+[.,]\d{1,2}", cleaned)
    if decimal_matches:
        val = float(decimal_matches[-1].replace(",", "."))
        return round(abs(val), 2)

    return None


def clean_merchant_heuristically(raw_text: str) -> str:
    """
    Nettoie un libellé bancaire brut sans LLM (supprime CB, dates, montants, devises).
    """
    text = DATE_ISO_RE.sub(" ", raw_text)
    text = re.sub(r"\b0?\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", " ", text)
    text = re.sub(
        r"\b(CB|CARTE|PAIEMENT|PRLV|SEPA|VIREMENT|VIR|ACHAT|FACTURE|EUR|EURO|EUROS)\b",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"[-+]?\d+(?:[.,]\d{1,2})?\s*(?:€|\$)?", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" -_*/:,;.")
    return text.title() if text else raw_text.strip()


def classify_with_heuristics(raw_text: str) -> Optional[Tuple[str, str, bool]]:
    """
    Retourne (clean_merchant, category, is_recurring) si un mot-clé connu est détecté.
    """
    lowered = raw_text.lower()
    for keywords, category, is_rec in KEYWORD_CATEGORY_MAP:
        for kw in keywords:
            if kw in lowered:
                merchant = clean_merchant_heuristically(raw_text)
                return (merchant or kw.title(), category, is_rec)
    return None


class LLMService:
    def __init__(
        self,
        base_url: str = OLLAMA_HOST,
        model: str = OLLAMA_MODEL,
        vision_model: str = OLLAMA_VISION_MODEL,
    ):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.vision_model = vision_model

    def _build_prompt(self, raw_transaction: str) -> str:
        safe_raw = json.dumps(raw_transaction, ensure_ascii=False)
        categories_str = json.dumps(list(ALLOWED_CATEGORIES))
        prompt = f"""You are a strict financial data parsing assistant.
Analyze the following raw bank transaction string and extract structured information.

RAW TRANSACTION: {safe_raw}

RULES:
1. Output MUST be strictly valid JSON. Do not include markdown formatting or extra text.
2. 'clean_merchant': Extract only the core merchant name (e.g., "Uber", "Carrefour", "Leroy Merlin"). Remove dates, card prefixes (CB, PRLV), or amounts.
3. 'amount': Extract the numeric transaction amount ONLY as a POSITIVE float (absolute value). Convert commas to dots and remove currency symbols.
4. 'category': Choose EXACTLY ONE from this list: {categories_str}.
   - Supermarkets (Carrefour, Lidl, Auchan, Leclerc) -> "Groceries"
   - Restaurants, bars, fast-food, bakeries -> "Dining"
   - DIY, clothes, electronics, stores (Leroy Merlin, Decathlon, Amazon, Fnac) -> "Shopping"
   - Bus, tram, train, fuel, Uber (SNCF, Irigo, RATP) -> "Transport"
   - Electricity, water, internet, rent (EDF, Engie, Orange) -> "Utilities"
   - Cinema, concerts, games, outings -> "Entertainment"
   - Doctor, pharmacy, mutuelle -> "Health"
   - Netflix, Spotify, gym membership -> "Subscriptions"
5. 'is_recurring': true ONLY if this is a fixed monthly subscription or rent/utility bill (Netflix, Spotify, Loyer, EDF); false for everyday purchases.

EXPECTED JSON STRUCTURE:
{{
    "clean_merchant": "string",
    "amount": 0.0,
    "category": "string",
    "is_recurring": false
}}"""
        return prompt.strip()

    async def classify_transaction(
        self,
        raw_transaction: str,
        ref_date: Optional[date] = None,
        model_override: Optional[str] = None,
    ) -> TransactionClassifiedResponse:
        regex_amount = extract_amount_from_text(raw_transaction)
        extracted_date = extract_date_from_text(raw_transaction, ref_date=ref_date)
        heuristic_match = classify_with_heuristics(raw_transaction)

        prompt = self._build_prompt(raw_transaction)
        payload = {
            "model": model_override or self.model,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "think": False,
            "options": {"temperature": 0},
        }

        parsed_data: Dict[str, Any] = {}
        try:
            async with httpx.AsyncClient(timeout=45.0) as client:
                response = await client.post(f"{self.base_url}/api/generate", json=payload)
                response.raise_for_status()
                result = response.json()
                raw_json_str = result.get("response", "{}")
                parsed_data = json.loads(raw_json_str)
        except Exception:
            # Si Ollama est indisponible mais qu'on a le montant par regex, utiliser le fallback heuristique
            if regex_amount is None:
                raise
            if heuristic_match:
                merch, cat, is_rec = heuristic_match
                parsed_data = {
                    "clean_merchant": merch,
                    "amount": regex_amount,
                    "category": cat,
                    "is_recurring": is_rec,
                }
            else:
                parsed_data = {
                    "clean_merchant": clean_merchant_heuristically(raw_transaction),
                    "amount": regex_amount,
                    "category": "Other",
                    "is_recurring": False,
                }

        llm_amount = parsed_data.get("amount")
        final_amount = regex_amount if regex_amount is not None else llm_amount
        if final_amount is None:
            raise ValueError(
                "Impossible de déterminer le montant de la transaction. Exemple attendu : 'Carrefour 12.50€'"
            )

        clean_merchant = str(parsed_data.get("clean_merchant") or "").strip()
        if not clean_merchant:
            clean_merchant = clean_merchant_heuristically(raw_transaction)

        category = normalize_category(parsed_data.get("category", "Other"))
        is_recurring = bool(parsed_data.get("is_recurring", False))

        # Si le LLM renvoie "Other" ou une catégorie générique alors que notre dictionnaire heuristique connaît exactement l'enseigne (ex: Leroy Merlin -> Shopping)
        if heuristic_match and category in ("Other", "Utilities") and heuristic_match[1] != category:
            category = heuristic_match[1]
            is_recurring = heuristic_match[2]

        return TransactionClassifiedResponse(
            clean_merchant=clean_merchant,
            amount=abs(float(final_amount)),
            category=category,
            is_recurring=is_recurring,
            transaction_date=extracted_date or (ref_date or date.today()),
        )

    async def extract_transactions_from_image(
        self,
        image_bytes: bytes,
        vision_model: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Utilise un modèle Vision Ollama (ex: qwen3.5:9b) pour extraire les transactions
        depuis une capture d'écran d'application bancaire ou une photo de ticket de caisse.
        """
        b64_image = base64.b64encode(image_bytes).decode("utf-8")
        categories_str = json.dumps(list(ALLOWED_CATEGORIES))

        prompt = f"""Analyze this image (bank app screenshot, bank statement, or store receipt).
Extract ALL expense transactions visible in the image.
If it is a store receipt (ticket de caisse), extract a single transaction with the store name and the final TOTAL amount paid.
If it is a bank app screenshot or list of transactions, extract each expense transaction.

Output MUST be strictly valid JSON with this structure:
{{
  "transactions": [
    {{
      "date": "DD/MM/YYYY or DD/MM or empty string if not visible",
      "clean_merchant": "Merchant or store name",
      "amount": 12.50,
      "category": "One of {categories_str}",
      "is_recurring": false,
      "raw_text": "Original line text"
    }}
  ]
}}"""

        payload = {
            "model": vision_model or self.vision_model,
            "prompt": prompt,
            "images": [b64_image],
            "stream": False,
            "format": "json",
            "think": False,
            "options": {"temperature": 0},
        }

        async with httpx.AsyncClient(timeout=90.0) as client:
            response = await client.post(f"{self.base_url}/api/generate", json=payload)
            response.raise_for_status()
            raw_json = response.json().get("response", "{}")
            data = json.loads(raw_json)
            txs = data.get("transactions", [])
            if isinstance(txs, list):
                return txs
            return []

    async def estimate_event_cost(
        self, event_title: str, model_override: Optional[str] = None
    ) -> float:
        safe_title = json.dumps(event_title, ensure_ascii=False)
        prompt = f"""Evaluate the following calendar event and estimate its cost in EUR.

EVENT TITLE: {safe_title}

RULES:
1. Output MUST be strictly valid JSON.
2. If the event is free or routine (Study, Gym, Running, Work, Zoom call, Movie at home), estimated_cost is 0.0 and has_cost is false.
3. If it is a paid social outing or trip (Dinner, Drinks, Bar, Concert, Cinema, Trip/Going to another city), make a reasonable student/young adult estimate in EUR (e.g., 15.0 to 60.0) and set has_cost to true.

EXPECTED JSON STRUCTURE:
{{
    "estimated_cost": 0.0,
    "has_cost": false
}}"""

        payload = {
            "model": model_override or self.model,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "think": False,
            "options": {"temperature": 0},
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(f"{self.base_url}/api/generate", json=payload)
            response.raise_for_status()
            data = json.loads(response.json().get("response", "{}"))
            cost = float(data.get("estimated_cost", 0.0) or 0.0)
            return round(abs(cost), 2)
