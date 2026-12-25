import base64
import calendar
from datetime import date, timedelta
import io
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple
import httpx
from PIL import Image
from dotenv import load_dotenv
from app.schemas import ALLOWED_CATEGORIES, TransactionClassifiedResponse, normalize_category

load_dotenv()

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:7b-instruct")
OLLAMA_VISION_MODEL = os.getenv("OLLAMA_VISION_MODEL", "gemma4:e2b")

# Fournisseurs IA externes compatibles avec l'API OpenAI (/chat/completions).
# Les modèles par défaut sont modifiables dans les Paramètres (liste live via GET /ai/models).
CLOUD_PROVIDER_PRESETS: Dict[str, Dict[str, str]] = {
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "text_model": "gpt-4o-mini",
        "vision_model": "gpt-4o-mini",
    },
    "groq": {
        "label": "Groq",
        "base_url": "https://api.groq.com/openai/v1",
        "text_model": "llama-3.3-70b-versatile",
        "vision_model": "meta-llama/llama-4-scout-17b-16e-instruct",
    },
    "mistral": {
        "label": "Mistral AI",
        "base_url": "https://api.mistral.ai/v1",
        "text_model": "mistral-small-latest",
        "vision_model": "mistral-small-latest",
    },
    "custom": {
        "label": "Personnalisé (compatible OpenAI)",
        "base_url": "",
        "text_model": "",
        "vision_model": "",
    },
}
SUPPORTED_PROVIDERS = ("ollama",) + tuple(CLOUD_PROVIDER_PRESETS.keys())


class LLMProviderError(RuntimeError):
    """Erreur de configuration ou d'appel du fournisseur IA (message affichable)."""


def _extract_json_object(text: str) -> Dict[str, Any]:
    """Parse une réponse JSON, en tolérant les blocs ```json ... ``` ajoutés par certains modèles."""
    text = (text or "").strip()
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        data = json.loads(text[start : end + 1])
        return data if isinstance(data, dict) else {}
    raise ValueError("Réponse IA non JSON")

DATE_ISO_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
DATE_SLASH_RE = re.compile(r"\b0?(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?\b")

FRENCH_MONTHS = {
    "janvier": 1, "janv": 1, "jan": 1,
    "fevrier": 2, "février": 2, "fevr": 2, "févr": 2, "fev": 2,
    "mars": 3, "mar": 3,
    "avril": 4, "avr": 4,
    "mai": 5,
    "juin": 6,
    "juillet": 7, "juil": 7,
    "aout": 8, "août": 8,
    "septembre": 9, "sept": 9, "sep": 9,
    "octobre": 10, "oct": 10,
    "novembre": 11, "nov": 11,
    "decembre": 12, "décembre": 12, "dec": 12, "déc": 12,
}

DATE_FRENCH_TEXT_RE = re.compile(
    r"\b(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)?\s*(\d{1,2})(?:er)?\s+"
    r"(janvier|janv|jan|février|fevrier|févr|fevr|fev|mars|mar|avril|avr|mai|juin|juillet|juil|août|aout|septembre|sept|sep|octobre|oct|novembre|nov|décembre|decembre|déc|dec)\.?"
    r"(?:\s+(\d{4}))?\b",
    re.IGNORECASE,
)
DATE_RELATIVE_FR_RE = re.compile(r"\b(avant[-\s]hier|aujourd['’]hui|hier)\b", re.IGNORECASE)

AMOUNT_RE = re.compile(
    r"(?:[-+]?\s*\d+(?:[.,]\d{1,2})\s*(?:EUR|€|euro|euros|\$)?)|(?:[-+]?\s*\d+\s*(?:EUR|€|euro|euros|\$))",
    re.IGNORECASE,
)
FALLBACK_FLOAT_RE = re.compile(r"[-+]?\d+(?:[.,]\d{1,2})?")

KEYWORD_CATEGORY_MAP: List[Tuple[Tuple[str, ...], str, bool]] = [
    (
        ("carrefour", "leclerc", "lidl", "auchan", "intermarche", "super u", "u express", "monoprix", "franprix", "casino", "picard", "biocoop", "aldi", "superm", "epicerie"),
        "Groceries",
        False,
    ),
    (
        ("bistrot", "restaurant", "mcdo", "mcdonald", "burger king", "kfc", "kebab", "tacos", "sushi", "pizza", "boulangerie", "paul", "starbucks", "cafe", "bar ", "joker bar", "uber eats", "deliveroo", "rayan", "newwai", "traiteur", "brasserie"),
        "Dining",
        False,
    ),
    (
        ("irigo", "sncf", "trainline", "ratp", "navigo", "velib", "vélib", "uber", "bolt", "blablacar", "totalenergies", "esso", "shell", "parking", "peage", "tram", "bus", "metro"),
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


def _normalize_image_for_vision(image_bytes: bytes) -> bytes:
    """
    Convertit toute image (ex: PNG RGBA avec transparence) en PNG RGB propre sur fond blanc
    pour optimiser la reconnaissance par les modèles Vision et l'OCR.
    """
    try:
        img = Image.open(io.BytesIO(image_bytes))
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            alpha = img.convert("RGBA")
            bg = Image.new("RGB", alpha.size, (255, 255, 255))
            bg.paste(alpha, mask=alpha.split()[3])
            img = bg
        else:
            img = img.convert("RGB")

        out = io.BytesIO()
        img.save(out, format="PNG")
        return out.getvalue()
    except Exception:
        return image_bytes


def extract_date_from_text(raw_text: str, ref_date: Optional[date] = None) -> Optional[date]:
    """
    Extrait une date explicite depuis le libellé :
    - '2026-10-25'
    - '26/10', '028/10', '25/10/2026'
    - 'Lundi 5 octobre', 'Vendredi 2 octobre 2026'
    """
    if not raw_text:
        return None
    ref = ref_date or date.today()

    iso_match = DATE_ISO_RE.search(raw_text)
    if iso_match:
        year, month, day = map(int, iso_match.groups())
        try:
            return date(year, month, day)
        except ValueError:
            pass

    # Date écrite en français (ex: "Lundi 5 octobre", "2 octobre")
    fr_match = DATE_FRENCH_TEXT_RE.search(raw_text)
    if fr_match:
        day_str, month_name, year_str = fr_match.groups()
        day_val = int(day_str)
        month_val = FRENCH_MONTHS.get(month_name.lower().rstrip("."))
        if month_val:
            year_val = int(year_str) if year_str else ref.year
            if not year_str and month_val > ref.month and (month_val - ref.month) >= 10:
                year_val -= 1
            max_day = calendar.monthrange(year_val, month_val)[1]
            if 1 <= day_val <= max_day:
                return date(year_val, month_val, day_val)

    # Dates relatives françaises (espaces bancaires web type Nickel : "Aujourd'hui", "Hier", "Avant-hier")
    rel_match = DATE_RELATIVE_FR_RE.search(raw_text)
    if rel_match:
        token = rel_match.group(1).lower().replace("-", " ").replace("’", "'")
        if "avant" in token:
            return ref - timedelta(days=2)
        if token == "hier":
            return ref - timedelta(days=1)
        return ref

    for match in DATE_SLASH_RE.finditer(raw_text):
        span_start, span_end = match.span()
        sep = raw_text[span_start:span_end]
        if "." in sep and "/" not in sep and "-" not in sep:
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
    après suppression des motifs de dates et d'heures (ex: 14h14, 26/10) et codes postaux (ex: 94800).
    """
    cleaned = DATE_ISO_RE.sub(" ", raw_text)
    cleaned = DATE_FRENCH_TEXT_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\b0?\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", " ", cleaned)
    cleaned = re.sub(r"\b0?\d{1,2}-\d{1,2}-\d{2,4}\b", " ", cleaned)
    cleaned = re.sub(r"\b\d{1,2}h\d{2}\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b\d{5}\b", " ", cleaned)  # Code postal français (ex: 94800)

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
    Nettoie un libellé bancaire brut sans LLM (supprime CB, dates, heures, codes postaux, montants, devises).
    """
    text = DATE_ISO_RE.sub(" ", raw_text)
    text = DATE_FRENCH_TEXT_RE.sub(" ", text)
    text = DATE_RELATIVE_FR_RE.sub(" ", text)
    text = re.sub(r"\b0?\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", " ", text)
    text = re.sub(r"\b\d{1,2}h\d{2}\b", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\b\d{5}\b", " ", text)
    text = re.sub(
        r"\b(CB|CARTE|PAIEMENT|PRLV|SEPA|VIREMENT|VIR|ACHAT|FACTURE|EUR|EURO|EUROS)\b",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"[-+]?\d+(?:[.,]\d{1,2})?\s*(?:€|\$)?", " ", text)
    text = re.sub(r"[•>]", " ", text)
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
        self._installed_models_cache: Optional[List[Dict[str, Any]]] = None
        # Fournisseur actif : "ollama" (local, par défaut) ou un fournisseur cloud compatible OpenAI
        self.provider = "ollama"
        self.cloud_base_url = ""
        self.cloud_api_key = ""
        self.cloud_text_model = ""
        self.cloud_vision_model = ""

    # ------------------------------------------------------------------
    # Configuration du fournisseur
    # ------------------------------------------------------------------
    def configure(
        self,
        provider: Optional[str] = "ollama",
        api_base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        text_model: Optional[str] = None,
        vision_model: Optional[str] = None,
    ) -> None:
        provider = (provider or "ollama").strip().lower()
        if provider not in SUPPORTED_PROVIDERS:
            provider = "ollama"
        self.provider = provider
        preset = CLOUD_PROVIDER_PRESETS.get(provider, {})
        self.cloud_base_url = (api_base_url or preset.get("base_url") or "").strip().rstrip("/")
        self.cloud_api_key = (api_key or "").strip()
        self.cloud_text_model = (text_model or preset.get("text_model") or "").strip()
        self.cloud_vision_model = (vision_model or preset.get("vision_model") or self.cloud_text_model).strip()
        self._installed_models_cache = None

    @property
    def is_cloud(self) -> bool:
        return self.provider != "ollama"

    def _cloud_headers(self) -> Dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.cloud_api_key:
            headers["Authorization"] = f"Bearer {self.cloud_api_key}"
        return headers

    def _ensure_cloud_ready(self) -> None:
        if not self.cloud_base_url:
            raise LLMProviderError("URL de l'API du fournisseur IA non configurée.")
        if self.provider != "custom" and not self.cloud_api_key:
            label = CLOUD_PROVIDER_PRESETS[self.provider]["label"]
            raise LLMProviderError(f"Clé API {label} manquante (Paramètres → Fournisseur IA).")

    async def _generate_json(
        self,
        prompt: str,
        model: str,
        timeout: float,
        images_b64: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Point d'entrée unique : envoie le prompt au fournisseur actif et renvoie le JSON parsé."""
        if not self.is_cloud:
            payload: Dict[str, Any] = {
                "model": model,
                "prompt": prompt,
                "stream": False,
                "format": "json",
                "options": {"temperature": 0},
            }
            if images_b64:
                payload["images"] = images_b64
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(f"{self.base_url}/api/generate", json=payload)
                response.raise_for_status()
                return _extract_json_object(response.json().get("response", "{}"))

        self._ensure_cloud_ready()
        content: Any = prompt
        if images_b64:
            content = [{"type": "text", "text": prompt}] + [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}}
                for img in images_b64
            ]
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": content}],
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                f"{self.cloud_base_url}/chat/completions",
                json=payload,
                headers=self._cloud_headers(),
            )
            if response.status_code in (401, 403):
                raise LLMProviderError("Clé API refusée par le fournisseur IA (401/403).")
            if response.status_code == 429:
                raise LLMProviderError("Quota du fournisseur IA dépassé (429). Réessayez plus tard.")
            response.raise_for_status()
            message = (response.json().get("choices") or [{}])[0].get("message") or {}
            return _extract_json_object(message.get("content") or "{}")

    async def list_available_models(self) -> List[str]:
        """Liste les modèles du fournisseur actif (Ollama : modèles installés ; cloud : GET /models)."""
        if not self.is_cloud:
            return [m.get("name", "") for m in await self.discover_installed_models() if m.get("name")]
        self._ensure_cloud_ready()
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(f"{self.cloud_base_url}/models", headers=self._cloud_headers())
            if response.status_code in (401, 403):
                raise LLMProviderError("Clé API refusée par le fournisseur IA (401/403).")
            response.raise_for_status()
            items = response.json().get("data", [])
            return sorted({str(m.get("id")) for m in items if isinstance(m, dict) and m.get("id")})

    async def test_connection(self) -> Dict[str, Any]:
        """Vérifie la connexion avec une mini-requête JSON réelle."""
        model = await self._resolve_text_model()
        data = await self._generate_json(
            'Réponds uniquement avec ce JSON : {"ok": true}', model=model, timeout=30.0
        )
        return {"ok": bool(data.get("ok", True)), "provider": self.provider, "model": model}

    async def discover_installed_models(self) -> List[Dict[str, Any]]:
        if self.is_cloud:
            return []
        if self._installed_models_cache is not None:
            return self._installed_models_cache
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                resp = await client.get(f"{self.base_url}/api/tags")
                if resp.status_code == 200:
                    models_list = resp.json().get("models", [])
                    if isinstance(models_list, list):
                        self._installed_models_cache = models_list
                        return models_list
        except Exception:
            pass
        return []

    async def _resolve_text_model(self, preferred: Optional[str] = None) -> str:
        # En mode cloud, les préférences de modèles Ollama ne s'appliquent pas
        if self.is_cloud:
            return self.cloud_text_model
        installed = await self.discover_installed_models()
        installed_names = [m.get("name", "") for m in installed if m.get("name")]
        candidates = [
            preferred.strip() if preferred else "",
            self.model,
            "qwen2.5:7b-instruct",
            "gemma4:e2b",
            "gemma2:2b",
        ]
        if installed_names:
            for cand in candidates:
                if cand and cand in installed_names:
                    return cand
            return installed_names[0]
        return next((c for c in candidates if c), "qwen2.5:7b-instruct")

    async def _resolve_vision_candidates(self, preferred: Optional[str] = None) -> List[str]:
        if self.is_cloud:
            return [self.cloud_vision_model] if self.cloud_vision_model else []
        installed = await self.discover_installed_models()
        installed_names = [m.get("name", "") for m in installed if m.get("name")]
        vision_capable_installed = [
            m.get("name", "")
            for m in installed
            if "vision" in (m.get("capabilities") or [])
            or any(
                v in (m.get("name") or "").lower()
                for v in ("gemma4", "vl", "vision", "llava", "minicpm", "qwen3.5")
            )
        ]

        raw_candidates = [
            preferred.strip() if preferred else "",
            self.vision_model,
            "gemma4:e2b",
            "qwen2.5-vl:7b",
            "qwen3.5:9b",
            "llava:latest",
        ]

        ordered: List[str] = []
        if installed_names:
            for c in raw_candidates:
                if c and c in installed_names and c not in ordered:
                    ordered.append(c)
            for vc in vision_capable_installed:
                if vc and vc not in ordered:
                    ordered.append(vc)
        if not ordered:
            for c in raw_candidates:
                if c and c not in ordered:
                    ordered.append(c)
        return ordered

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
   - Supermarkets (Carrefour, Lidl, Auchan, Leclerc, Superm) -> "Groceries"
   - Restaurants, bars, fast-food, bakeries -> "Dining"
   - DIY, clothes, electronics, stores (Leroy Merlin, Decathlon, Amazon, Fnac) -> "Shopping"
   - Bus, tram, train, bike, fuel, Uber (SNCF, Irigo, RATP, Velib) -> "Transport"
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

        chosen_model = await self._resolve_text_model(model_override)
        prompt = self._build_prompt(raw_transaction)
        parsed_data: Dict[str, Any] = {}
        try:
            parsed_data = await self._generate_json(prompt, model=chosen_model, timeout=45.0)
        except Exception:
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
    ) -> Tuple[List[Dict[str, Any]], str]:
        """
        Utilise un modèle Vision Ollama (ex: gemma4:e2b) pour extraire les transactions
        depuis une capture d'écran d'application bancaire ou une photo de ticket de caisse.
        """
        clean_png_bytes = _normalize_image_for_vision(image_bytes)
        b64_image = base64.b64encode(clean_png_bytes).decode("utf-8")
        categories_str = json.dumps(list(ALLOWED_CATEGORIES))

        prompt = f"""Analyze this image (bank app screenshot, meal voucher app like Swile/Edenred, bank statement, or store receipt).
Extract ALL individual expense transactions visible in the image.
IMPORTANT RULES:
1. Dates may appear as section headers above one or more transactions (e.g. "Lundi 5 octobre", "Vendredi 2 octobre") or next to each item.
2. Amounts may be on the right side with a minus sign (e.g. "-0,50 €", "-9,80 €"). Convert all amounts to POSITIVE floats (e.g. 0.50, 9.80, 0.37).
3. IGNORE summary lines, account balances ("Solde", "Débit sur le mois", "Total des débits", "Plafond"), and salary/credit inflows (+).

Output MUST be strictly valid JSON with this structure:
{{
  "transactions": [
    {{
      "date": "DD/MM or French date header like Lundi 5 octobre",
      "clean_merchant": "Merchant name only (e.g. VILLEJUIF SUPERM, NEWWAI, VELIB METROPOLE)",
      "amount": 9.80,
      "category": "One of {categories_str}",
      "is_recurring": false,
      "raw_text": "Original merchant and details"
    }}
  ]
}}"""

        candidate_models = await self._resolve_vision_candidates(vision_model)
        last_err: Optional[Exception] = None
        for model_name in candidate_models:
            try:
                data = await self._generate_json(
                    prompt, model=model_name, timeout=90.0, images_b64=[b64_image]
                )
                txs = data.get("transactions", [])
                if isinstance(txs, list) and len(txs) > 0:
                    return txs, model_name
            except LLMProviderError:
                raise
            except Exception as e:
                last_err = e
                continue

        if last_err:
            raise last_err
        return [], ""

    async def extract_transactions_from_statement_text(
        self,
        statement_text: str,
        model_override: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], str]:
        """
        Utilise le modèle LLM texte (ex: qwen2.5:7b-instruct) pour structurer un relevé bancaire PDF complexe
        en excluant formellement les lignes de totaux ("Débit sur le mois", "Solde au...", "Total des débits").
        """
        chosen_model = await self._resolve_text_model(model_override)
        categories_str = json.dumps(list(ALLOWED_CATEGORIES))
        trimmed_text = statement_text[:12000]

        prompt = f"""Tu es un expert en extraction de relevés bancaires français.
Voici le texte brut extrait d'un relevé de compte PDF :
---
{trimmed_text}
---

RÈGLES STRICTES :
1. Extrais UNIQUEMENT les opérations individuelles de dépenses (achats carte, prélèvements, virements émis).
2. EXCLUS FORMELLEMENT toutes les lignes récapitulatives ou de synthèse :
   - "Débit sur le mois", "Débits sur le mois", "Total des débits", "Total des opérations", "Cumul débits"
   - "Solde précédent", "Nouveau solde", "Solde au ...", "Solde créditeur", "Solde débiteur"
   - "Plafond carte", "Autorisation de découvert", "Frais bancaires cumulés"
   - Les entrées d'argent (salaires, virements reçus, remboursements).
3. Convertis tous les montants en nombres décimaux POSITIFS (ex: 14.50).
4. Choisis 'category' parmi : {categories_str}.

Réponds UNIQUEMENT en JSON valide sous cette forme :
{{
  "transactions": [
    {{
      "date": "DD/MM/YYYY ou DD/MM",
      "clean_merchant": "Nom propre du commerçant",
      "amount": 14.50,
      "category": "Groceries",
      "is_recurring": false,
      "raw_text": "Ligne brute d'origine"
    }}
  ]
}}"""

        data = await self._generate_json(prompt, model=chosen_model, timeout=60.0)
        txs = data.get("transactions", [])
        if isinstance(txs, list):
            return txs, chosen_model
        return [], chosen_model

    async def estimate_event_cost(
        self, event_title: str, model_override: Optional[str] = None
    ) -> float:
        chosen_model = await self._resolve_text_model(model_override)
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

        data = await self._generate_json(prompt, model=chosen_model, timeout=30.0)
        cost = float(data.get("estimated_cost", 0.0) or 0.0)
        return round(abs(cost), 2)
