import calendar
from datetime import date, datetime
import json
import os
import re
from typing import Optional
import httpx
from dotenv import load_dotenv
from app.schemas import ALLOWED_CATEGORIES, TransactionClassifiedResponse, normalize_category

load_dotenv()

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma2:2b")

DATE_ISO_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
DATE_SLASH_RE = re.compile(r"\b0?(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b")
AMOUNT_RE = re.compile(
    r"(?:[-+]?\s*\d+(?:[.,]\d{1,2})\s*(?:EUR|€|euro|euros|\$)?)|(?:[-+]?\s*\d+\s*(?:EUR|€|euro|euros|\$))",
    re.IGNORECASE,
)
FALLBACK_FLOAT_RE = re.compile(r"[-+]?\d+(?:[.,]\d{1,2})?")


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
        day_str, month_str, year_str = match.groups()
        day_val = int(day_str)
        month_val = int(month_str)
        if year_str:
            year_val = int(year_str)
            if year_val < 100:
                year_val += 2000
        else:
            year_val = ref.year
            # Si on est en début d'année (ex: janvier) et qu'on saisit une dépense de décembre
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
    cleaned = DATE_SLASH_RE.sub(" ", cleaned)

    matches = AMOUNT_RE.findall(cleaned)
    if matches:
        candidate = matches[-1]
        num_match = FALLBACK_FLOAT_RE.search(candidate)
        if num_match:
            val = float(num_match.group(0).replace(",", "."))
            return round(abs(val), 2)

    # Fallback: chercher un nombre décimal (ex: "6.50")
    decimal_matches = re.findall(r"[-+]?\d+[.,]\d{1,2}", cleaned)
    if decimal_matches:
        val = float(decimal_matches[-1].replace(",", "."))
        return round(abs(val), 2)

    return None


class LLMService:
    def __init__(self, base_url: str = OLLAMA_HOST, model: str = OLLAMA_MODEL):
        self.base_url = base_url.rstrip("/")
        self.model = model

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
        self, raw_transaction: str, ref_date: Optional[date] = None
    ) -> TransactionClassifiedResponse:
        prompt = self._build_prompt(raw_transaction)
        regex_amount = extract_amount_from_text(raw_transaction)
        extracted_date = extract_date_from_text(raw_transaction, ref_date=ref_date)

        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0},
        }

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(f"{self.base_url}/api/generate", json=payload)
            response.raise_for_status()

            result = response.json()
            raw_json_str = result.get("response", "{}")
            parsed_data = json.loads(raw_json_str)

        # Le montant extrait par regex est prioritaire sur le LLM pour garantir l'exactitude comptable
        llm_amount = parsed_data.get("amount")
        final_amount = regex_amount if regex_amount is not None else llm_amount
        if final_amount is None:
            raise ValueError(
                "Impossible de déterminer le montant de la transaction. Exemple attendu : 'Carrefour 12.50€'"
            )

        clean_merchant = str(parsed_data.get("clean_merchant") or raw_transaction).strip()
        category = normalize_category(parsed_data.get("category", "Other"))
        is_recurring = bool(parsed_data.get("is_recurring", False))

        return TransactionClassifiedResponse(
            clean_merchant=clean_merchant,
            amount=abs(float(final_amount)),
            category=category,
            is_recurring=is_recurring,
            transaction_date=extracted_date or (ref_date or date.today()),
        )

    async def estimate_event_cost(self, event_title: str) -> float:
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
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0},
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(f"{self.base_url}/api/generate", json=payload)
            response.raise_for_status()
            data = json.loads(response.json().get("response", "{}"))
            cost = float(data.get("estimated_cost", 0.0) or 0.0)
            return round(abs(cost), 2)
