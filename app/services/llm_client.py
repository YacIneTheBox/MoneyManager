import httpx
import json
import os
from dotenv import load_dotenv
from app.schemas import TransactionClassifiedResponse

load_dotenv()

# Point to your laptop's IP or localhost
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3")

class LLMService:
    def __init__(self, base_url: str = OLLAMA_HOST, model: str = OLLAMA_MODEL):
        self.base_url = base_url
        self.model = model

    def _build_prompt(self, raw_transaction: str) -> str:
        """
        TODO (LOGIC PART 1):
        Build a concise prompt that instructs the LLM to parse raw bank text
        and output ONLY a valid JSON object matching this structure:
        {
            "clean_merchant": "Merchant Name",
            "amount": 55.00,
            "category": "Dining" | "Groceries" | "Transport" | "Utilities" | "Other",
            "is_recurring": true | false
        }
        """
        prompt = "" # <-- Fill this in
        return prompt

    async def classify_transaction(self, raw_transaction: str) -> TransactionClassifiedResponse:
        prompt = self._build_prompt(raw_transaction)

        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "format": "json"  # Forces Ollama to constrain decoding to valid JSON
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(f"{self.base_url}/api/generate", json=payload)
            response.raise_for_status()

            result = response.json()
            raw_json_str = result.get("response", "{}")
            parsed_data = json.loads(raw_json_str)

            return TransactionClassifiedResponse(**parsed_data)
