from fastapi import FastAPI, HTTPException
from app.schemas import (
    BudgetCalculationRequest,
    BudgetCalculationResponse,
    TransactionClassifyRequest,
    TransactionClassifiedResponse
)
from app.services.calculator import BudgetEngine
from app.services.llm_client import LLMService

app = FastAPI(title="Local Dynamic Budgeting Engine", version="0.1.0")
llm_service = LLMService()

@app.post("/budget/calculate", response_model=BudgetCalculationResponse)
def calculate_budget(payload: BudgetCalculationRequest):
    try:
        return BudgetEngine.calculate_daily_limit(payload)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/transactions/classify", response_model=TransactionClassifiedResponse)
async def classify_transaction(payload: TransactionClassifyRequest):
    try:
        return await llm_service.classify_transaction(payload.raw_text)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"LLM Processing error: {str(e)}")

@app.get("/health")
def health_check():
    return {"status": "ok"}


{
  "raw_text": "CB 20/10/2026 Alimentation 5.6E"
}
