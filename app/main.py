import asyncio
import calendar
from datetime import date
from typing import List, Optional

from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import extract, func, text
from sqlalchemy.orm import Session

from app import models
from app.database import BASE_DIR, engine, get_db
from app.schemas import (
    BalancePredictionRequest,
    BalancePredictionResponse,
    BudgetCalculationRequest,
    BudgetCalculationResponse,
    BudgetSettingsSchema,
    BulkIngestionResponse,
    CalendarBudgetSyncResponse,
    EventCostUpdateRequest,
    FixedBillCreate,
    FixedBillRead,
    FixedBillUpdate,
    MerchantRuleCreate,
    MerchantRuleRead,
    TransactionClassifiedResponse,
    TransactionClassifyRequest,
    TransactionRead,
    TransactionUpdate,
)
from app.services.calculator import BudgetEngine
from app.services.calendar_service import CalendarService
from app.services.ingestion_service import IngestionService, match_saved_merchant_rule
from app.services.llm_client import (
    LLMService,
    extract_date_from_text,
)

models.Base.metadata.create_all(bind=engine)


def _ensure_schema_migrations() -> None:
    """
    Ajoute sans perte de données les nouvelles colonnes SQLite si budget.db existait déjà.
    """
    with engine.begin() as conn:
        cols = [
            row[1]
            for row in conn.execute(text("PRAGMA table_info(budget_settings)")).fetchall()
        ]
        if cols:
            if "current_bank_balance" not in cols:
                conn.execute(
                    text(
                        "ALTER TABLE budget_settings ADD COLUMN current_bank_balance FLOAT DEFAULT 1500.0 NOT NULL"
                    )
                )
            if "preferred_llm_model" not in cols:
                conn.execute(
                    text(
                        "ALTER TABLE budget_settings ADD COLUMN preferred_llm_model VARCHAR DEFAULT 'gemma2:2b' NOT NULL"
                    )
                )
            if "preferred_vision_model" not in cols:
                conn.execute(
                    text(
                        "ALTER TABLE budget_settings ADD COLUMN preferred_vision_model VARCHAR DEFAULT 'qwen3.5:9b' NOT NULL"
                    )
                )


_ensure_schema_migrations()

app = FastAPI(title="Local Dynamic Budgeting Engine", version="0.4.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

llm_service = LLMService()
calendar_service = CalendarService()
ingestion_service = IngestionService(llm_service=llm_service)


def _get_safe_ref_date(current_day: int, base_date: Optional[date] = None) -> date:
    today = base_date or date.today()
    max_days = calendar.monthrange(today.year, today.month)[1]
    safe_day = max(1, min(current_day, max_days))
    return date(today.year, today.month, safe_day)


def _get_or_create_settings(db: Session) -> models.BudgetSettings:
    row = db.query(models.BudgetSettings).first()
    if not row:
        row = models.BudgetSettings(
            current_bank_balance=1500.0,
            monthly_income=2000.0,
            savings_target_percent=20.0,
            fixed_bills=800.0,
            preferred_llm_model="gemma2:2b",
            preferred_vision_model="qwen3.5:9b",
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def _sync_fixed_bills_total(db: Session) -> Optional[float]:
    count = db.query(func.count(models.FixedBill.id)).scalar() or 0
    if count == 0:
        return None
    active_sum = (
        db.query(func.sum(models.FixedBill.amount))
        .filter(models.FixedBill.is_active.is_(True))
        .scalar()
    )
    total = round(float(active_sum or 0.0), 2)
    settings_row = _get_or_create_settings(db)
    settings_row.fixed_bills = total
    db.commit()
    return total


@app.get("/", include_in_schema=False)
def serve_frontend():
    index_path = BASE_DIR / "frontend" / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    return {"message": "Frontend not found. Visit /docs for API documentation."}


@app.get("/health")
def health_check():
    return {"status": "ok"}


# ============================================================================
# PRÉFÉRENCES UTILISATEUR, CHARGES FIXES & RÈGLES COMMERÇANTS
# ============================================================================

@app.get("/settings", response_model=BudgetSettingsSchema)
def get_settings(db: Session = Depends(get_db)):
    row = _get_or_create_settings(db)
    return BudgetSettingsSchema(
        current_bank_balance=row.current_bank_balance,
        monthly_income=row.monthly_income,
        savings_target_percent=row.savings_target_percent,
        fixed_bills=row.fixed_bills,
        preferred_llm_model=row.preferred_llm_model,
        preferred_vision_model=row.preferred_vision_model,
    )


@app.put("/settings", response_model=BudgetSettingsSchema)
def update_settings(payload: BudgetSettingsSchema, db: Session = Depends(get_db)):
    row = _get_or_create_settings(db)
    row.current_bank_balance = payload.current_bank_balance
    row.monthly_income = payload.monthly_income
    row.savings_target_percent = payload.savings_target_percent
    row.fixed_bills = payload.fixed_bills
    row.preferred_llm_model = payload.preferred_llm_model.strip() or "gemma2:2b"
    row.preferred_vision_model = payload.preferred_vision_model.strip() or "qwen3.5:9b"
    db.commit()
    db.refresh(row)
    return BudgetSettingsSchema(
        current_bank_balance=row.current_bank_balance,
        monthly_income=row.monthly_income,
        savings_target_percent=row.savings_target_percent,
        fixed_bills=row.fixed_bills,
        preferred_llm_model=row.preferred_llm_model,
        preferred_vision_model=row.preferred_vision_model,
    )


@app.get("/fixed-bills", response_model=List[FixedBillRead])
def list_fixed_bills(db: Session = Depends(get_db)):
    return db.query(models.FixedBill).order_by(models.FixedBill.id.asc()).all()


@app.post("/fixed-bills", response_model=FixedBillRead)
def create_fixed_bill(payload: FixedBillCreate, db: Session = Depends(get_db)):
    bill = models.FixedBill(
        name=payload.name.strip(),
        amount=round(abs(payload.amount), 2),
        category=payload.category,
        is_active=payload.is_active,
    )
    db.add(bill)
    db.commit()
    db.refresh(bill)
    _sync_fixed_bills_total(db)
    return bill


@app.patch("/fixed-bills/{bill_id}", response_model=FixedBillRead)
def update_fixed_bill(
    bill_id: int, payload: FixedBillUpdate, db: Session = Depends(get_db)
):
    bill = db.query(models.FixedBill).filter(models.FixedBill.id == bill_id).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Charge fixe introuvable")
    if payload.name is not None:
        bill.name = payload.name.strip()
    if payload.amount is not None:
        bill.amount = round(abs(payload.amount), 2)
    if payload.category is not None:
        bill.category = payload.category
    if payload.is_active is not None:
        bill.is_active = payload.is_active
    db.commit()
    db.refresh(bill)
    _sync_fixed_bills_total(db)
    return bill


@app.delete("/fixed-bills/{bill_id}")
def delete_fixed_bill(bill_id: int, db: Session = Depends(get_db)):
    bill = db.query(models.FixedBill).filter(models.FixedBill.id == bill_id).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Charge fixe introuvable")
    db.delete(bill)
    db.commit()
    new_total = _sync_fixed_bills_total(db)
    return {"status": "deleted", "id": bill_id, "fixed_bills_total": new_total}


@app.get("/merchant-rules", response_model=List[MerchantRuleRead])
def list_merchant_rules(db: Session = Depends(get_db)):
    return db.query(models.MerchantRule).order_by(models.MerchantRule.merchant_key.asc()).all()


@app.post("/merchant-rules", response_model=MerchantRuleRead)
def upsert_merchant_rule(payload: MerchantRuleCreate, db: Session = Depends(get_db)):
    key = payload.merchant_key.strip().lower()
    rule = (
        db.query(models.MerchantRule)
        .filter(models.MerchantRule.merchant_key == key)
        .first()
    )
    if not rule:
        rule = models.MerchantRule(
            merchant_key=key,
            clean_merchant=payload.clean_merchant.strip(),
            category=payload.category,
            is_recurring=payload.is_recurring,
        )
        db.add(rule)
    else:
        rule.clean_merchant = payload.clean_merchant.strip()
        rule.category = payload.category
        rule.is_recurring = payload.is_recurring
    db.commit()
    db.refresh(rule)
    return rule


@app.delete("/merchant-rules/{rule_id}")
def delete_merchant_rule(rule_id: int, db: Session = Depends(get_db)):
    rule = (
        db.query(models.MerchantRule).filter(models.MerchantRule.id == rule_id).first()
    )
    if not rule:
        raise HTTPException(status_code=404, detail="Règle commerçant introuvable")
    db.delete(rule)
    db.commit()
    return {"status": "deleted", "id": rule_id}


# ============================================================================
# CALCUL DU BUDGET, SYNCHRONISATION CALENDRIER & PRÉDICTION DU SOLDE FUTUR
# ============================================================================

@app.post("/budget/calculate", response_model=BudgetCalculationResponse)
def calculate_budget(payload: BudgetCalculationRequest, db: Session = Depends(get_db)):
    try:
        ref_date = _get_safe_ref_date(payload.current_day)
        payload.already_spent_liquid = BudgetEngine.get_monthly_spent_liquid(db, ref_date)
        return BudgetEngine.calculate_daily_limit(payload)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/budget/predict-balance", response_model=BalancePredictionResponse)
def predict_balance(payload: BalancePredictionRequest, db: Session = Depends(get_db)):
    try:
        today = date.today()
        ref_date = (
            _get_safe_ref_date(payload.current_day, base_date=today)
            if payload.current_day
            else today
        )

        settings_row = _get_or_create_settings(db)
        settings_row.current_bank_balance = payload.current_bank_balance
        settings_row.monthly_income = payload.monthly_income
        settings_row.savings_target_percent = payload.savings_target_percent
        settings_row.fixed_bills = payload.fixed_bills
        db.commit()

        upcoming_events = calendar_service.extract_month_events(ref_date)
        cached_rows = db.query(models.EventCostCache).all()
        cost_map = {row.event_title: row.estimated_cost for row in cached_rows}
        event_reserves = sum(
            float(cost_map.get(ev.title.strip(), 0.0))
            for ev in upcoming_events
            if ev.date <= payload.target_date
        )

        return BudgetEngine.predict_future_balance(
            payload=payload,
            db=db,
            ref_date=ref_date,
            upcoming_event_reserves=round(event_reserves, 2),
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Prediction error: {str(e)}")


@app.post("/budget/sync-calendar", response_model=CalendarBudgetSyncResponse)
async def sync_calendar_budget(
    base_payload: BudgetCalculationRequest,
    db: Session = Depends(get_db),
):
    try:
        ref_date = _get_safe_ref_date(base_payload.current_day)

        settings_row = _get_or_create_settings(db)
        settings_row.monthly_income = base_payload.monthly_income
        settings_row.savings_target_percent = base_payload.savings_target_percent
        settings_row.fixed_bills = base_payload.fixed_bills
        db.commit()

        base_payload.already_spent_liquid = BudgetEngine.get_monthly_spent_liquid(db, ref_date)
        upcoming_events = calendar_service.extract_month_events(ref_date)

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
                    cost = await llm_service.estimate_event_cost(
                        title, model_override=settings_row.preferred_llm_model
                    )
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


# ============================================================================
# INGESTION MULTI-FORMAT DES TRANSACTIONS (TEXTE, CSV, PDF, CAPTURE D'ÉCRAN)
# ============================================================================

@app.post("/transactions/classify", response_model=TransactionClassifiedResponse)
async def classify_transaction(
    payload: TransactionClassifyRequest,
    db: Session = Depends(get_db),
):
    try:
        today = date.today()
        settings_row = _get_or_create_settings(db)
        extracted_date = payload.transaction_date or extract_date_from_text(
            payload.raw_text, ref_date=today
        )
        tx_date = extracted_date or today

        ai_result = await llm_service.classify_transaction(
            payload.raw_text,
            ref_date=today,
            model_override=settings_row.preferred_llm_model,
        )

        rules = db.query(models.MerchantRule).all()
        matched_rule = match_saved_merchant_rule(
            payload.raw_text, ai_result.clean_merchant, rules
        )
        if matched_rule:
            ai_result.clean_merchant = matched_rule.clean_merchant
            ai_result.category = matched_rule.category
            ai_result.is_recurring = matched_rule.is_recurring

        ai_result.transaction_date = tx_date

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


@app.post("/transactions/ingest/file", response_model=BulkIngestionResponse)
async def ingest_transaction_file(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Le fichier envoyé est vide.")

    filename = (file.filename or "").lower()
    content_type = (file.content_type or "").lower()
    settings_row = _get_or_create_settings(db)
    today = date.today()
    notes: List[str] = []

    if filename.endswith(".csv") or "csv" in content_type:
        source_type = "csv"
        raw_items = ingestion_service.parse_csv_bytes(content, ref_date=today)
    elif filename.endswith(".pdf") or "pdf" in content_type:
        source_type = "pdf"
        raw_items = ingestion_service.parse_pdf_bytes(content, ref_date=today)
    elif (
        filename.endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp"))
        or content_type.startswith("image/")
    ):
        source_type = "image"
        raw_items, img_notes = await ingestion_service.parse_image_bytes(
            content,
            ref_date=today,
            vision_model=settings_row.preferred_vision_model,
        )
        notes.extend(img_notes)
    else:
        raise HTTPException(
            status_code=400,
            detail="Format non supporté. Utilisez un fichier CSV, PDF ou une image (PNG/JPG/WEBP).",
        )

    if not raw_items:
        raise HTTPException(
            status_code=400,
            detail=f"Aucune transaction détectée dans ce fichier ({source_type.upper()}). "
            + (" ".join(notes) if notes else ""),
        )

    saved_txs, skipped = await ingestion_service.resolve_and_save_items(
        raw_items=raw_items,
        db=db,
        ref_date=today,
        llm_model=settings_row.preferred_llm_model,
    )

    return BulkIngestionResponse(
        source_type=source_type,
        imported_count=len(saved_txs),
        skipped_count=skipped,
        transactions=saved_txs,
        notes=notes,
    )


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
