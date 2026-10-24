import httpx
import json
import os
from dotenv import load_dotenv
from app.schemas import TransactionClassifiedResponse

load_dotenv()

# Point to your laptop's IP or localhost
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma2:2b")

class LLMService:
    def __init__(self, base_url: str = OLLAMA_HOST, model: str = "gemma2:2b"):
        self.base_url = base_url
        self.model = model

    def _build_prompt(self, raw_transaction: str) -> str:
        prompt = f"""
        You are a strict financial data parsing assistant.
        Your task is to analyze the following raw bank transaction string and extract structured information.

        RAW TRANSACTION: "{raw_transaction}"

        RULES:
        1. Output MUST be strictly valid JSON. Do not include any markdown formatting (no ```json), no explanations, and no extra text.
        2. 'clean_merchant': Extract only the core merchant name (e.g., "Uber", "Carrefour", "Netflix"). Remove dates, transaction IDs, or locations.
        3. 'amount': Extract the numeric value ONLY. Convert commas to dots, and remove any currency symbols (€, $, etc.). It must be a float (e.g., 24.50).
        4. 'category': Choose EXACTLY ONE from this list: ["Dining", "Groceries", "Transport", "Utilities", "Entertainment", "Other"].
        5. 'is_recurring': Infer if this is likely a subscription or regular payment (e.g., Netflix, Spotify, Loyers) -> true or false.

        EXPECTED JSON STRUCTURE:
        {{
            "clean_merchant": "string",
            "amount": float,
            "category": "string",
            "is_recurring": boolean
        }}
        """
        return prompt.strip()

    async def classify_transaction(self, raw_transaction: str) -> TransactionClassifiedResponse:
        prompt = self._build_prompt(raw_transaction)

        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "format": "json"  # Forces Ollama to constrain decoding to valid JSON
        }

        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(f"{self.base_url}/api/generate", json=payload)
            response.raise_for_status()

            result = response.json()
            raw_json_str = result.get("response", "{}")
            parsed_data = json.loads(raw_json_str)

            return TransactionClassifiedResponse(**parsed_data)

    async def estimate_event_cost(self, event_title: str) -> float:
        prompt = f"""
                    Evaluate the following calendar event and estimate its cost in EUR.

                    EVENT TITLE: "{event_title}"

                    RULES:
                    1. Output MUST be strictly valid JSON.
                    2. If the event is free or routine (Study, Gym, Work, Zoom call), estimated_cost is 0.0 and has_cost is false.
                    3. If it is a social outing (Dinner, Drinks, Concert, Cinema), make a reasonable estimate (e.g., 20.0 to 60.0) and set has_cost to true.

                    EXPECTED JSON STRUCTURE:
                    {{
                        "estimated_cost": float,
                        "has_cost": boolean
                    }}
                """

        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "format": "json"
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(f"{self.base_url}/api/generate", json=payload)
            response.raise_for_status()
            data = json.loads(response.json().get("response", "{}"))
            return float(data.get("estimated_cost", 0.0))
