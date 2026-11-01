import asyncio
import calendar
from datetime import date
from pathlib import Path
from typing import List, Optional

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import extract
from sqlalchemy.orm import Session

from app import models
from app.database import BASE_DIR, engine, get_db
from app.schemas import (
    BudgetCalculationRequest,
    BudgetCalculationResponse,
    BudgetSettingsSchema,
    CalendarBudgetSyncResponse,
    EventCostUpdateRequest,
    TransactionClassifiedResponse,
    TransactionClassifyRequest,
    TransactionRead,
    TransactionUpdate,
)
from app.services.calculator import BudgetEngine
from app.services.calendar_service import CalendarService
from app.services.llm_client import (
    LLMService,
    extract_amount_from_text,
    extract_date_from_text,
)

models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="Local Dynamic Budgeting Engine", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

llm_service = LLMService()
calendar_service = CalendarService()


def _get_safe_ref_date(current_day: int, base_date: Optional[date] = None) -> date:
    today = base_date or date.today()
    max_days = calendar.monthrange(today.year, today.month)[1]
    safe_day = max(1, min(current_day, max_days))
    return date(today.year, today.month, safe_day)


@app.get("/", include_in_schema=False)
def serve_frontend():
    index_path = BASE_DIR / "frontend" / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    return {"message": "Frontend not found. Visit /docs for API documentation."}


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.get("/settings", response_model=BudgetSettingsSchema)
def get_settings(db: Session = Depends(get_db)):
    row = db.query(models.BudgetSettings).first()
    if not row:
        row = models.BudgetSettings(
            monthly_income=2000.0,
            savings_target_percent=20.0,
            fixed_bills=800.0,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    return BudgetSettingsSchema(
        monthly_income=row.monthly_income,
        savings_target_percent=row.savings_target_percent,
        fixed_bills=row.fixed_bills,
    )


@app.put("/settings", response_model=BudgetSettingsSchema)
def update_settings(payload: BudgetSettingsSchema, db: Session = Depends(get_db)):
    row = db.query(models.BudgetSettings).first()
    if not row:
        row = models.BudgetSettings()
        db.add(row)
    row.monthly_income = payload.monthly_income
    row.savings_target_percent = payload.savings_target_percent
    row.fixed_bills = payload.fixed_bills
    db.commit()
    db.refresh(row)
    return BudgetSettingsSchema(
        monthly_income=row.monthly_income,
        savings_target_percent=row.savings_target_percent,
        fixed_bills=row.fixed_bills,
    )


@app.post("/budget/calculate", response_model=BudgetCalculationResponse)
def calculate_budget(payload: BudgetCalculationRequest, db: Session = Depends(get_db)):
    try:
        ref_date = _get_safe_ref_date(payload.current_day)
        payload.already_spent_liquid = BudgetEngine.get_monthly_spent_liquid(db, ref_date)
        return BudgetEngine.calculate_daily_limit(payload)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/transactions/classify", response_model=TransactionClassifiedResponse)
async def classify_transaction(
    payload: TransactionClassifyRequest,
    db: Session = Depends(get_db),
):
    try:
        today = date.today()
        extracted_date = payload.transaction_date or extract_date_from_text(
            payload.raw_text, ref_date=today
        )
        tx_date = extracted_date or today

        # 1. Appel LLM (avec extraction déterministe par regex pour le montant et la date)
        ai_result = await llm_service.classify_transaction(
            payload.raw_text, ref_date=today
        )

        # 2. Appliquer une éventuelle règle commerçant mémorisée par l'utilisateur
        merchant_key = ai_result.clean_merchant.strip().lower()
        rule = (
            db.query(models.MerchantRule)
            .filter(models.MerchantRule.merchant_key == merchant_key)
            .first()
        )
        if rule:
            ai_result.clean_merchant = rule.clean_merchant
            ai_result.category = rule.category
            ai_result.is_recurring = rule.is_recurring

        ai_result.transaction_date = tx_date

        # 3. Enregistrement en base SQLite
        new_db_transaction = models.Transaction(
            date=tx_date,
            raw_text=payload.raw_text,
            clean_merchant=ai_result.clean_merchant,
            amount=abs(float(ai_result.amount)),
            category=ai_result.category,
            is_recurring=ai_result.is_recurring,
        )

        db.add(new_db_transaction)
        db.commit()
        db.refresh(new_db_transaction)

        ai_result.id = new_db_transaction.id
        return ai_result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"LLM or DB error: {str(e)}")


@app.get("/transactions", response_model=List[TransactionRead])
def list_transactions(
    year: Optional[int] = Query(default=None),
    month: Optional[int] = Query(default=None, ge=1, le=12),
    db: Session = Depends(get_db),
):
    query = db.query(models.Transaction)
    if year is not None:
        query = query.filter(extract("year", models.Transaction.date) == year)
    if month is not None:
        query = query.filter(extract("month", models.Transaction.date) == month)
    return query.order_by(models.Transaction.date.desc(), models.Transaction.id.desc()).all()


@app.patch("/transactions/{tx_id}", response_model=TransactionRead)
def update_transaction(
    tx_id: int,
    payload: TransactionUpdate,
    db: Session = Depends(get_db),
):
    tx = db.query(models.Transaction).filter(models.Transaction.id == tx_id).first()
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction introuvable")

    if payload.clean_merchant is not None:
        tx.clean_merchant = payload.clean_merchant.strip()
    if payload.amount is not None:
        tx.amount = abs(float(payload.amount))
    if payload.category is not None:
        tx.category = payload.category
    if payload.is_recurring is not None:
        tx.is_recurring = payload.is_recurring
    if payload.date is not None:
        tx.date = payload.date

    # Mémoriser la règle commerçant pour les prochaines classifications
    merchant_key = tx.clean_merchant.strip().lower()
    if merchant_key:
        rule = (
            db.query(models.MerchantRule)
            .filter(models.MerchantRule.merchant_key == merchant_key)
            .first()
        )
        if not rule:
            rule = models.MerchantRule(
                merchant_key=merchant_key,
                clean_merchant=tx.clean_merchant,
                category=tx.category,
                is_recurring=tx.is_recurring,
            )
            db.add(rule)
        else:
            rule.clean_merchant = tx.clean_merchant
            rule.category = tx.category
            rule.is_recurring = tx.is_recurring

    db.commit()
    db.refresh(tx)
    return tx


@app.delete("/transactions/{tx_id}")
def delete_transaction(tx_id: int, db: Session = Depends(get_db)):
    tx = db.query(models.Transaction).filter(models.Transaction.id == tx_id).first()
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction introuvable")
    db.delete(tx)
    db.commit()
    return {"status": "deleted", "id": tx_id}


@app.put("/events/cost")
def override_event_cost(payload: EventCostUpdateRequest, db: Session = Depends(get_db)):
    title_key = payload.title.strip()
    cached = (
        db.query(models.EventCostCache)
        .filter(models.EventCostCache.event_title == title_key)
        .first()
    )
    if not cached:
        cached = models.EventCostCache(
            event_title=title_key,
            estimated_cost=round(abs(payload.estimated_cost), 2),
        )
        db.add(cached)
    else:
        cached.estimated_cost = round(abs(payload.estimated_cost), 2)
    db.commit()
    return {"title": title_key, "estimated_cost": cached.estimated_cost}


@app.post("/budget/sync-calendar", response_model=CalendarBudgetSyncResponse)
async def sync_calendar_budget(
    base_payload: BudgetCalculationRequest,
    db: Session = Depends(get_db),
):
    try:
        ref_date = _get_safe_ref_date(base_payload.current_day)

        # Persister automatiquement les paramètres de base
        settings_row = db.query(models.BudgetSettings).first()
        if not settings_row:
            settings_row = models.BudgetSettings()
            db.add(settings_row)
        settings_row.monthly_income = base_payload.monthly_income
        settings_row.savings_target_percent = base_payload.savings_target_percent
        settings_row.fixed_bills = base_payload.fixed_bills
        db.commit()

        # 1. Calcul des dépenses variables du mois de référence
        base_payload.already_spent_liquid = BudgetEngine.get_monthly_spent_liquid(db, ref_date)

        # 2. Extraction des événements du calendrier
        upcoming_events = calendar_service.extract_month_events(ref_date)

        # 3. Récupération depuis le cache SQLite ou estimation LLM (uniquement pour les nouveaux événements)
        cached_rows = db.query(models.EventCostCache).all()
        cost_map = {row.event_title: row.estimated_cost for row in cached_rows}

        missing_titles = list(
            {
                ev.title.strip()
                for ev in upcoming_events
                if ev.title.strip() and ev.title.strip() not in cost_map
            }
        )

        if missing_titles:
            async def _safe_estimate(title: str) -> tuple[str, float]:
                try:
                    cost = await llm_service.estimate_event_cost(title)
                    return title, cost
                except Exception:
                    return title, 0.0

            results = await asyncio.gather(*(_safe_estimate(t) for t in missing_titles))
            for title, cost in results:
                cost_map[title] = cost
                db.add(models.EventCostCache(event_title=title, estimated_cost=cost))
            db.commit()

        total_reserves = 0.0
        for event in upcoming_events:
            cost = round(float(cost_map.get(event.title.strip(), 0.0)), 2)
            event.estimated_cost = cost
            total_reserves += cost

        base_payload.upcoming_event_reserves = round(total_reserves, 2)
        new_budget = BudgetEngine.calculate_daily_limit(base_payload)

        return CalendarBudgetSyncResponse(
            events_found=upcoming_events,
            total_event_reserves=round(total_reserves, 2),
            recalculated_budget=new_budget,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Calendar Sync error: {str(e)}")
