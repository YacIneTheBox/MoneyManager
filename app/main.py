from fastapi import FastAPI, HTTPException, Depends
from sqlalchemy.orm import Session
from datetime import date
from fastapi.middleware.cors import CORSMiddleware
import asyncio
import calendar

# 1. Import all necessary schemas
from app.schemas import (
    BudgetCalculationRequest,
    BudgetCalculationResponse,
    TransactionClassifyRequest,
    TransactionClassifiedResponse,
    CalendarBudgetSyncResponse
)

# 2. Import the logic engines
from app.services.calculator import BudgetEngine
from app.services.llm_client import LLMService
from app.services.calendar_service import CalendarService

# NEW IMPORTS FOR DATABASE
from app.database import engine, get_db
from app import models

# YOU MISSED THIS LINE! This is what physically creates budget.db on your hard drive
models.Base.metadata.create_all(bind=engine)

# 3. Initialize the app BEFORE any routes or decorators
app = FastAPI(title="Local Dynamic Budgeting Engine", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # In production, restrict this to your frontend's exact URL
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 4. Initialize the services
llm_service = LLMService()
calendar_service = CalendarService() # Make sure you dropped "my_calendar.ics" in your root folder

# 5. Define your routes (using the decorators)
@app.get("/health")
def health_check():
    return {"status": "ok"}

@app.post("/budget/calculate", response_model=BudgetCalculationResponse)
def calculate_budget(payload: BudgetCalculationRequest, db: Session = Depends(get_db)):
    try:
        today = date.today()
        # Calcul automatique à la volée depuis la base
        payload.already_spent_liquid = BudgetEngine.get_monthly_spent_liquid(db, today)
        return BudgetEngine.calculate_daily_limit(payload)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/transactions/classify", response_model=TransactionClassifiedResponse)
async def classify_transaction(
    payload: TransactionClassifyRequest,
    db: Session = Depends(get_db) # INJECT THE DATABASE SESSION
):
    try:
        # 1. Ask Gemma to categorize the raw text
        ai_result = await llm_service.classify_transaction(payload.raw_text)

        # 2. Create a new database row based on your models.py
        new_db_transaction = models.Transaction(
            raw_text=payload.raw_text,
            clean_merchant=ai_result.clean_merchant,
            amount=ai_result.amount,
            category=ai_result.category,
            is_recurring=ai_result.is_recurring
        )

        # 3. Save it to SQLite
        db.add(new_db_transaction)
        db.commit()

        return ai_result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"LLM or DB error: {str(e)}")


@app.post("/budget/sync-calendar", response_model=CalendarBudgetSyncResponse)
async def sync_calendar_budget(base_payload: BudgetCalculationRequest, db: Session = Depends(get_db)):
    try:
        today = date.today()

        # FIX: Empêcher le crash ValueError pour les mois courts
        max_days = calendar.monthrange(today.year, today.month)[1]
        safe_day = min(base_payload.current_day, max_days)
        ref_date = date(today.year, today.month, safe_day)

        base_payload.already_spent_liquid = BudgetEngine.get_monthly_spent_liquid(db, today)
        upcoming_events = calendar_service.extract_month_events(ref_date)

        # FIX: Paralléliser les appels LLM pour la vitesse
        estimation_tasks = [llm_service.estimate_event_cost(event.title) for event in upcoming_events]
        estimated_costs = await asyncio.gather(*estimation_tasks)

        total_reserves = 0.0
        for event, cost in zip(upcoming_events, estimated_costs):
            event.estimated_cost = cost
            total_reserves += cost

        base_payload.upcoming_event_reserves = total_reserves
        new_budget = BudgetEngine.calculate_daily_limit(base_payload)

        return CalendarBudgetSyncResponse(
            events_found=upcoming_events,
            total_event_reserves=total_reserves,
            recalculated_budget=new_budget
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Calendar Sync error: {str(e)}")
