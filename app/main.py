import asyncio
import calendar
from datetime import date, timedelta
import math
from typing import List, Optional
import uuid

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import extract, func
from sqlalchemy.orm import Session

from app import models
from app.database import BASE_DIR, get_db, run_database_migrations
from app.schemas import (
    BalancePredictionRequest,
    BalancePredictionResponse,
    BudgetCalculationRequest,
    BudgetCalculationResponse,
    BudgetSettingsSchema,
    BulkIngestionResponse,
    CalendarBudgetSyncResponse,
    CalendarEventCreate,
    CalendarEventRead,
    CalendarEventUpdate,
    EventCostUpdateRequest,
    FixedBillCreate,
    FixedBillRead,
    FixedBillUpdate,
    IngestionConfirmRequest,
    IngestionPreviewResponse,
    MerchantRuleCreate,
    MerchantRuleRead,
    PurchaseCheckRequest,
    PurchaseCheckResponse,
    SavingsGoalCreate,
    SavingsGoalRead,
    SavingsGoalUpdate,
    StressTestRequest,
    StressTestResponse,
    TransactionClassifiedResponse,
    TransactionClassifyRequest,
    TransactionRead,
    TransactionUpdate,
    VaultChangePasswordRequest,
    VaultDisableRequest,
    VaultSetupRequest,
    VaultStatusResponse,
    VaultUnlockRequest,
    VaultUnlockResponse,
)
from app.services.auth_service import (
    SESSION_TTL_SECONDS,
    hash_vault_password,
    vault_sessions,
    verify_vault_password,
)
from app.services.calculator import BudgetEngine
from app.services.calendar_service import CalendarService
from app.services.ingestion_service import (
    IngestionService,
    _make_tx_signature,
    get_existing_signatures,
    match_saved_merchant_rule,
)
from app.services.llm_client import (
    LLMService,
    clean_merchant_heuristically,
    extract_amount_from_text,
    extract_date_from_text,
)

# Exécution automatique des migrations professionnelles Alembic au démarrage
run_database_migrations()

PUBLIC_VAULT_PATHS = {
    "/",
    "/health",
    "/auth/status",
    "/auth/unlock",
    "/auth/setup",
    "/docs",
    "/openapi.json",
    "/redoc",
}


def _extract_vault_token(request: Request) -> Optional[str]:
    auth_header = request.headers.get("Authorization") or ""
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    custom_header = request.headers.get("X-Vault-Token")
    if custom_header:
        return custom_header.strip()
    return None


def verify_vault_access(request: Request, db: Session = Depends(get_db)) -> None:
    """
    Vérifie l'accès au coffre-fort local Aura Vault.
    Si aucun mot de passe maître n'est configuré, l'application fonctionne sans verrou.
    Dès qu'un mot de passe maître est actif, un jeton de session valide est exigé.
    """
    path = request.url.path
    if path in PUBLIC_VAULT_PATHS or path.startswith("/assets/"):
        return

    row = _get_or_create_settings(db)
    if not row.vault_password_hash:
        return

    token = _extract_vault_token(request)
    if not vault_sessions.validate_token(token):
        raise HTTPException(
            status_code=401,
            detail="Coffre-fort verrouillé. Veuillez saisir votre mot de passe maître.",
        )


ALLOWED_ORIGINS = [
    "http://localhost:8000",
    "http://127.0.0.1:8000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "tauri://localhost",
    "https://tauri.localhost",
]

app = FastAPI(
    title="Local Dynamic Budgeting Engine",
    version="0.7.0",
    dependencies=[Depends(verify_vault_access)],
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Vault-Token"],
)


# CSP stricte : aucun script inline ni eval (le bundle Vite n'en a pas besoin)
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "connect-src 'self' http://localhost:8000 http://127.0.0.1:8000 "
    "http://localhost:5173 http://127.0.0.1:5173 ws://localhost:5173; "
    "img-src 'self' data: blob:; "
    "font-src 'self' https://fonts.gstatic.com data:; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none';"
)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
    return response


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
            payday_day=1,
            rollover_mode="smooth",
            round_up_savings_enabled=True,
            preferred_llm_model="qwen2.5:7b-instruct",
            preferred_vision_model="gemma4:e2b",
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    else:
        changed = False
        if row.preferred_llm_model in ("gemma2:2b", "", None):
            row.preferred_llm_model = "qwen2.5:7b-instruct"
            changed = True
        if row.preferred_vision_model in ("qwen3.5:9b", "", None):
            row.preferred_vision_model = "gemma4:e2b"
            changed = True
        if changed:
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
    dist_index = BASE_DIR / "frontend" / "dist" / "index.html"
    if dist_index.exists():
        return FileResponse(dist_index)
    return {"message": "Frontend non compilé (cd frontend && npm run build). API : /docs"}


@app.get("/assets/{file_path:path}", include_in_schema=False)
def serve_dist_assets(file_path: str):
    assets_dir = (BASE_DIR / "frontend" / "dist" / "assets").resolve()
    asset_file = (assets_dir / file_path).resolve()
    # Empêche la traversée de répertoire (/assets/../../budget.db)
    if asset_file.is_relative_to(assets_dir) and asset_file.is_file():
        return FileResponse(asset_file)
    raise HTTPException(status_code=404, detail="Asset not found")


@app.get("/health")
def health_check():
    return {"status": "ok"}


# ============================================================================
# COFFRE-FORT LOCAL & AUTHENTIFICATION (AURA VAULT)
# ============================================================================

@app.get("/auth/status", response_model=VaultStatusResponse)
def get_vault_status(request: Request, db: Session = Depends(get_db)):
    row = _get_or_create_settings(db)
    has_pwd = bool(row.vault_password_hash)
    if not has_pwd:
        return VaultStatusResponse(has_password=False, is_locked=False)
    token = _extract_vault_token(request)
    is_unlocked = vault_sessions.validate_token(token)
    return VaultStatusResponse(has_password=True, is_locked=not is_unlocked)


@app.post("/auth/setup", response_model=VaultUnlockResponse)
def setup_vault_password(payload: VaultSetupRequest, db: Session = Depends(get_db)):
    row = _get_or_create_settings(db)
    if row.vault_password_hash:
        raise HTTPException(
            status_code=400,
            detail="Un mot de passe maître est déjà configuré. Utilisez /auth/change-password.",
        )
    pwd_hash, salt_hex = hash_vault_password(payload.password)
    row.vault_password_hash = pwd_hash
    row.vault_salt = salt_hex
    row.vault_pin_enabled = True
    db.commit()
    token = vault_sessions.create_session()
    return VaultUnlockResponse(token=token, expires_in_seconds=SESSION_TTL_SECONDS)


@app.post("/auth/unlock", response_model=VaultUnlockResponse)
def unlock_vault(payload: VaultUnlockRequest, db: Session = Depends(get_db)):
    row = _get_or_create_settings(db)
    if not row.vault_password_hash or not row.vault_salt:
        token = vault_sessions.create_session()
        return VaultUnlockResponse(token=token, expires_in_seconds=SESSION_TTL_SECONDS)

    if not verify_vault_password(payload.password, row.vault_password_hash, row.vault_salt):
        raise HTTPException(
            status_code=401,
            detail="Mot de passe maître ou code PIN incorrect.",
        )

    token = vault_sessions.create_session()
    return VaultUnlockResponse(token=token, expires_in_seconds=SESSION_TTL_SECONDS)


@app.post("/auth/lock")
def lock_vault(request: Request):
    token = _extract_vault_token(request)
    if token:
        vault_sessions.revoke_token(token)
    else:
        vault_sessions.revoke_all()
    return {"status": "locked"}


@app.post("/auth/change-password")
def change_vault_password(payload: VaultChangePasswordRequest, db: Session = Depends(get_db)):
    row = _get_or_create_settings(db)
    if not row.vault_password_hash or not row.vault_salt:
        raise HTTPException(status_code=400, detail="Aucun mot de passe maître n'est configuré.")
    if not verify_vault_password(payload.current_password, row.vault_password_hash, row.vault_salt):
        raise HTTPException(status_code=401, detail="Ancien mot de passe incorrect.")
    new_hash, new_salt = hash_vault_password(payload.new_password)
    row.vault_password_hash = new_hash
    row.vault_salt = new_salt
    db.commit()
    return {"status": "password_updated"}


@app.post("/auth/disable")
def disable_vault_password(payload: VaultDisableRequest, db: Session = Depends(get_db)):
    row = _get_or_create_settings(db)
    if not row.vault_password_hash or not row.vault_salt:
        return {"status": "already_disabled"}
    if not verify_vault_password(payload.current_password, row.vault_password_hash, row.vault_salt):
        raise HTTPException(status_code=401, detail="Mot de passe actuel incorrect.")
    row.vault_password_hash = None
    row.vault_salt = None
    row.vault_pin_enabled = False
    db.commit()
    vault_sessions.revoke_all()
    return {"status": "disabled"}



# ============================================================================
# PRÉFÉRENCES UTILISATEUR, CHARGES FIXES, RÈGLES COMMERÇANTS & TIRELIRES
# ============================================================================

@app.get("/settings", response_model=BudgetSettingsSchema)
def get_settings(db: Session = Depends(get_db)):
    row = _get_or_create_settings(db)
    return BudgetSettingsSchema(
        current_bank_balance=row.current_bank_balance,
        monthly_income=row.monthly_income,
        savings_target_percent=row.savings_target_percent,
        fixed_bills=row.fixed_bills,
        payday_day=row.payday_day,
        rollover_mode=row.rollover_mode or "smooth",
        round_up_savings_enabled=bool(row.round_up_savings_enabled),
        preferred_llm_model=row.preferred_llm_model,
        preferred_vision_model=row.preferred_vision_model,
    )


@app.put("/settings", response_model=BudgetSettingsSchema)
def update_settings(payload: BudgetSettingsSchema, db: Session = Depends(get_db)):
    row = _get_or_create_settings(db)
    row.current_bank_balance = round(float(payload.current_bank_balance), 2)
    row.monthly_income = payload.monthly_income
    row.savings_target_percent = payload.savings_target_percent
    row.fixed_bills = payload.fixed_bills
    row.payday_day = max(1, min(31, int(payload.payday_day)))
    row.rollover_mode = payload.rollover_mode
    row.round_up_savings_enabled = bool(payload.round_up_savings_enabled)
    row.preferred_llm_model = payload.preferred_llm_model.strip() or "qwen2.5:7b-instruct"
    row.preferred_vision_model = payload.preferred_vision_model.strip() or "gemma4:e2b"
    db.commit()
    db.refresh(row)
    return BudgetSettingsSchema(
        current_bank_balance=row.current_bank_balance,
        monthly_income=row.monthly_income,
        savings_target_percent=row.savings_target_percent,
        fixed_bills=row.fixed_bills,
        payday_day=row.payday_day,
        rollover_mode=row.rollover_mode,
        round_up_savings_enabled=bool(row.round_up_savings_enabled),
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


# ============================================================================
# OBJECTIFS D'ÉPARGNE NOMMÉS / TIRELIRES
# ============================================================================

def _compute_goal_read(
    goal: models.SavingsGoal, settings_row: models.BudgetSettings
) -> SavingsGoalRead:
    remaining = max(0.0, round(goal.target_amount - goal.current_saved, 2))
    progress = min(100.0, round((goal.current_saved / goal.target_amount) * 100.0, 1)) if goal.target_amount > 0 else 100.0

    monthly_savings = settings_row.monthly_income * (settings_row.savings_target_percent / 100.0)
    daily_savings_rate = monthly_savings / 30.0

    if remaining <= 0:
        days_needed: Optional[int] = 0
        completion_date: Optional[date] = date.today()
    elif daily_savings_rate > 0:
        days_needed = int(math.ceil(remaining / daily_savings_rate))
        completion_date = date.today() + timedelta(days=days_needed)
    else:
        days_needed = None
        completion_date = None

    return SavingsGoalRead(
        id=goal.id,
        name=goal.name,
        target_amount=round(goal.target_amount, 2),
        current_saved=round(goal.current_saved, 2),
        remaining_needed=remaining,
        progress_percent=progress,
        days_to_reach=days_needed,
        estimated_completion_date=completion_date,
    )


@app.get("/savings-goals", response_model=List[SavingsGoalRead])
def list_savings_goals(db: Session = Depends(get_db)):
    settings_row = _get_or_create_settings(db)
    goals = db.query(models.SavingsGoal).order_by(models.SavingsGoal.id.asc()).all()
    return [_compute_goal_read(g, settings_row) for g in goals]


@app.post("/savings-goals", response_model=SavingsGoalRead)
def create_savings_goal(payload: SavingsGoalCreate, db: Session = Depends(get_db)):
    settings_row = _get_or_create_settings(db)
    goal = models.SavingsGoal(
        name=payload.name.strip(),
        target_amount=round(abs(payload.target_amount), 2),
        current_saved=round(abs(payload.current_saved), 2),
    )
    db.add(goal)
    db.commit()
    db.refresh(goal)
    return _compute_goal_read(goal, settings_row)


@app.patch("/savings-goals/{goal_id}", response_model=SavingsGoalRead)
def update_savings_goal(
    goal_id: int, payload: SavingsGoalUpdate, db: Session = Depends(get_db)
):
    settings_row = _get_or_create_settings(db)
    goal = db.query(models.SavingsGoal).filter(models.SavingsGoal.id == goal_id).first()
    if not goal:
        raise HTTPException(status_code=404, detail="Objectif d'épargne introuvable")
    if payload.name is not None:
        goal.name = payload.name.strip()
    if payload.target_amount is not None:
        goal.target_amount = round(abs(payload.target_amount), 2)
    if payload.current_saved is not None:
        goal.current_saved = round(abs(payload.current_saved), 2)
    db.commit()
    db.refresh(goal)
    return _compute_goal_read(goal, settings_row)


@app.delete("/savings-goals/{goal_id}")
def delete_savings_goal(goal_id: int, db: Session = Depends(get_db)):
    goal = db.query(models.SavingsGoal).filter(models.SavingsGoal.id == goal_id).first()
    if not goal:
        raise HTTPException(status_code=404, detail="Objectif d'épargne introuvable")
    db.delete(goal)
    db.commit()
    return {"status": "deleted", "id": goal_id}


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
# CALENDRIER INTERACTIF (BIDIRECTIONNEL SQLITE <-> MY_CALENDAR.ICS)
# ============================================================================

@app.get("/calendar/events", response_model=List[CalendarEventRead])
def list_calendar_events(
    year: Optional[int] = Query(default=None),
    month: Optional[int] = Query(default=None, ge=1, le=12),
    db: Session = Depends(get_db),
):
    calendar_service.sync_ics_to_db(db)
    query = db.query(models.CalendarEvent)
    if year is not None:
        query = query.filter(extract("year", models.CalendarEvent.date) == year)
    if month is not None:
        query = query.filter(extract("month", models.CalendarEvent.date) == month)
    return query.order_by(models.CalendarEvent.date.asc(), models.CalendarEvent.id.asc()).all()


@app.post("/calendar/events", response_model=CalendarEventRead)
async def create_calendar_event(
    payload: CalendarEventCreate, db: Session = Depends(get_db)
):
    calendar_service.sync_ics_to_db(db)
    settings_row = _get_or_create_settings(db)
    title_clean = payload.title.strip()

    cost: float
    if payload.estimated_cost is not None:
        cost = round(abs(float(payload.estimated_cost)), 2)
    else:
        cached = (
            db.query(models.EventCostCache)
            .filter(models.EventCostCache.event_title == title_clean)
            .first()
        )
        if cached:
            cost = cached.estimated_cost
        else:
            try:
                cost = await llm_service.estimate_event_cost(
                    title_clean, model_override=settings_row.preferred_llm_model
                )
            except Exception:
                cost = 0.0

    cached_row = (
        db.query(models.EventCostCache)
        .filter(models.EventCostCache.event_title == title_clean)
        .first()
    )
    if not cached_row:
        db.add(models.EventCostCache(event_title=title_clean, estimated_cost=cost))
    else:
        cached_row.estimated_cost = cost

    ev = models.CalendarEvent(
        uid=f"mm-{uuid.uuid4().hex[:12]}@moneymanager.local",
        title=title_clean,
        date=payload.date,
        estimated_cost=cost,
    )
    db.add(ev)
    db.commit()
    db.refresh(ev)

    calendar_service.export_db_to_ics(db)
    return ev


@app.patch("/calendar/events/{event_id}", response_model=CalendarEventRead)
def update_calendar_event(
    event_id: int, payload: CalendarEventUpdate, db: Session = Depends(get_db)
):
    ev = (
        db.query(models.CalendarEvent)
        .filter(models.CalendarEvent.id == event_id)
        .first()
    )
    if not ev:
        raise HTTPException(status_code=404, detail="Événement introuvable")

    if payload.title is not None and payload.title.strip():
        ev.title = payload.title.strip()
    if payload.date is not None:
        ev.date = payload.date
    if payload.estimated_cost is not None:
        ev.estimated_cost = round(abs(float(payload.estimated_cost)), 2)
        cached = (
            db.query(models.EventCostCache)
            .filter(models.EventCostCache.event_title == ev.title)
            .first()
        )
        if not cached:
            db.add(
                models.EventCostCache(
                    event_title=ev.title, estimated_cost=ev.estimated_cost
                )
            )
        else:
            cached.estimated_cost = ev.estimated_cost

    db.commit()
    db.refresh(ev)
    calendar_service.export_db_to_ics(db)
    return ev


@app.delete("/calendar/events/{event_id}")
def delete_calendar_event(event_id: int, db: Session = Depends(get_db)):
    ev = (
        db.query(models.CalendarEvent)
        .filter(models.CalendarEvent.id == event_id)
        .first()
    )
    if not ev:
        raise HTTPException(status_code=404, detail="Événement introuvable")
    db.delete(ev)
    db.commit()
    calendar_service.export_db_to_ics(db)
    return {"status": "deleted", "id": event_id}


# ============================================================================
# CALCUL DU BUDGET, SIMULATEUR D'ACHAT (#1), ROLLOVER (#3) & STRESS-TEST (#4)
# ============================================================================

def _build_current_budget_request(
    settings_row: models.BudgetSettings,
    ref_date: date,
    db: Session,
) -> tuple[BudgetCalculationRequest, float, dict[date, float]]:
    cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(
        ref_date, settings_row.payday_day
    )
    spent_liquid = BudgetEngine.get_cycle_spent_liquid(db, cycle_start, cycle_end)
    round_up_sav = BudgetEngine.get_cycle_round_up_savings(db, cycle_start, cycle_end)

    upcoming_events = calendar_service.extract_cycle_events(ref_date, cycle_end, db)
    total_reserves = sum(float(ev.estimated_cost) for ev in upcoming_events)
    event_costs_by_date: dict[date, float] = {}
    for ev in upcoming_events:
        event_costs_by_date[ev.date] = event_costs_by_date.get(ev.date, 0.0) + float(
            ev.estimated_cost
        )

    days_in_month = calendar.monthrange(ref_date.year, ref_date.month)[1]
    req = BudgetCalculationRequest(
        monthly_income=settings_row.monthly_income,
        savings_target_percent=settings_row.savings_target_percent,
        fixed_bills=settings_row.fixed_bills,
        days_in_month=days_in_month,
        current_day=ref_date.day,
        payday_day=settings_row.payday_day,
        rollover_mode=settings_row.rollover_mode or "smooth",
        round_up_savings_enabled=bool(settings_row.round_up_savings_enabled),
        already_spent_liquid=spent_liquid,
        upcoming_event_reserves=round(total_reserves, 2),
    )
    return req, round_up_sav, event_costs_by_date


@app.post("/budget/calculate", response_model=BudgetCalculationResponse)
def calculate_budget(payload: BudgetCalculationRequest, db: Session = Depends(get_db)):
    try:
        ref_date = _get_safe_ref_date(payload.current_day)
        cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(
            ref_date, payload.payday_day
        )
        payload.already_spent_liquid = BudgetEngine.get_cycle_spent_liquid(
            db, cycle_start, cycle_end
        )
        round_up_sav = BudgetEngine.get_cycle_round_up_savings(db, cycle_start, cycle_end)
        burn_stats = BudgetEngine.get_daily_burn_rate_stats(
            db, ref_date, payload.payday_day
        )
        return BudgetEngine.calculate_daily_limit(
            payload,
            ref_date=ref_date,
            round_up_savings=round_up_sav,
            burn_stats=burn_stats,
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/budget/purchase-check", response_model=PurchaseCheckResponse)
def check_purchase_affordability(
    payload: PurchaseCheckRequest, db: Session = Depends(get_db)
):
    """
    Idée #1 : "Puis-je me le permettre ?" - Simulateur d'impact avant achat.
    Accepte soit un montant explicite, soit une phrase libre (ex: 'Veste en cuir 90€').
    """
    today = date.today()
    ref_date = (
        _get_safe_ref_date(payload.current_day, base_date=today)
        if payload.current_day
        else today
    )
    settings_row = _get_or_create_settings(db)

    amount_val = payload.amount
    item_label = payload.item_name.strip() or "Achat"
    if amount_val is None:
        extracted = extract_amount_from_text(item_label)
        if extracted is None or extracted <= 0:
            raise HTTPException(
                status_code=400,
                detail="Veuillez indiquer un montant valide (ex: 90 ou 'Veste 90€').",
            )
        amount_val = extracted
        cleaned_label = clean_merchant_heuristically(item_label)
        if cleaned_label:
            item_label = cleaned_label

    budget_req, round_up_sav, _ = _build_current_budget_request(settings_row, ref_date, db)
    goals = db.query(models.SavingsGoal).order_by(models.SavingsGoal.id.asc()).all()

    return BudgetEngine.evaluate_purchase_impact(
        item_name=item_label,
        purchase_amount=round(abs(float(amount_val)), 2),
        base_budget_req=budget_req,
        current_bank_balance=settings_row.current_bank_balance,
        goals=goals,
        ref_date=ref_date,
        round_up_savings=round_up_sav,
    )


@app.post("/budget/stress-test", response_model=StressTestResponse)
def run_financial_stress_test(
    payload: StressTestRequest, db: Session = Depends(get_db)
):
    """
    Idée #4 : Stress-Testing Financier & Scénarios "What-If"
    """
    today = date.today()
    ref_date = (
        _get_safe_ref_date(payload.current_day, base_date=today)
        if payload.current_day
        else today
    )
    settings_row = _get_or_create_settings(db)
    budget_req, round_up_sav, event_costs_by_date = _build_current_budget_request(
        settings_row, ref_date, db
    )

    return BudgetEngine.run_stress_test(
        req=payload,
        base_budget_req=budget_req,
        current_bank_balance=settings_row.current_bank_balance,
        ref_date=ref_date,
        event_costs_by_date=event_costs_by_date,
        round_up_savings=round_up_sav,
    )


@app.post("/budget/predict-balance", response_model=BalancePredictionResponse)
def predict_balance(payload: BalancePredictionRequest, db: Session = Depends(get_db)):
    try:
        today = date.today()
        ref_date = (
            _get_safe_ref_date(payload.current_day, base_date=today)
            if payload.current_day
            else today
        )

        # Simulation pure : les réglages sont enregistrés via PUT /settings,
        # pour qu'un curseur "Et si j'épargnais X % ?" ne modifie pas les préférences.
        upcoming_events = calendar_service.extract_cycle_events(
            ref_date, payload.target_date, db
        )
        event_reserves = sum(float(ev.estimated_cost) for ev in upcoming_events)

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
        # La base de données (settings_row) fait foi pour les paramètres persistés
        base_payload.monthly_income = settings_row.monthly_income
        base_payload.savings_target_percent = settings_row.savings_target_percent
        base_payload.fixed_bills = settings_row.fixed_bills
        base_payload.payday_day = settings_row.payday_day
        base_payload.rollover_mode = settings_row.rollover_mode
        base_payload.round_up_savings_enabled = bool(settings_row.round_up_savings_enabled)

        cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(
            ref_date, base_payload.payday_day
        )
        base_payload.already_spent_liquid = BudgetEngine.get_cycle_spent_liquid(
            db, cycle_start, cycle_end
        )
        round_up_sav = BudgetEngine.get_cycle_round_up_savings(db, cycle_start, cycle_end)

        upcoming_events = calendar_service.extract_cycle_events(
            ref_date, cycle_end, db
        )

        cached_rows = db.query(models.EventCostCache).all()
        cost_map = {row.event_title: row.estimated_cost for row in cached_rows}

        missing_titles = list(
            {
                ev.title.strip()
                for ev in upcoming_events
                if ev.title.strip() and ev.title.strip() not in cost_map and ev.estimated_cost == 0.0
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
                for db_ev in (
                    db.query(models.CalendarEvent)
                    .filter(models.CalendarEvent.title == title)
                    .all()
                ):
                    db_ev.estimated_cost = cost
            db.commit()

        total_reserves = 0.0
        for event in upcoming_events:
            cost = round(
                float(event.estimated_cost or cost_map.get(event.title.strip(), 0.0)), 2
            )
            event.estimated_cost = cost
            total_reserves += cost

        base_payload.upcoming_event_reserves = round(total_reserves, 2)
        burn_stats = BudgetEngine.get_daily_burn_rate_stats(
            db, ref_date, base_payload.payday_day
        )
        new_budget = BudgetEngine.calculate_daily_limit(
            base_payload,
            ref_date=ref_date,
            round_up_savings=round_up_sav,
            burn_stats=burn_stats,
        )
        new_budget.current_bank_balance = round(settings_row.current_bank_balance, 2)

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
    cost_val = round(abs(payload.estimated_cost), 2)
    cached = (
        db.query(models.EventCostCache)
        .filter(models.EventCostCache.event_title == title_key)
        .first()
    )
    if not cached:
        cached = models.EventCostCache(
            event_title=title_key,
            estimated_cost=cost_val,
        )
        db.add(cached)
    else:
        cached.estimated_cost = cost_val

    for ev in (
        db.query(models.CalendarEvent)
        .filter(models.CalendarEvent.title == title_key)
        .all()
    ):
        ev.estimated_cost = cost_val

    db.commit()
    return {"title": title_key, "estimated_cost": cost_val}


# ============================================================================
# INGESTION, DÉDUPLICATION, SOLDE AUTO & PRÉVISUALISATION
# ============================================================================

async def _extract_raw_items_from_upload(
    file: UploadFile, settings_row: models.BudgetSettings, today: date
) -> tuple[str, list[dict], list[str]]:
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Le fichier envoyé est vide.")

    filename = (file.filename or "").lower()
    content_type = (file.content_type or "").lower()
    notes: List[str] = []

    if filename.endswith(".csv") or "csv" in content_type:
        source_type = "csv"
        raw_items = ingestion_service.parse_csv_bytes(content, ref_date=today)
        notes.append("Extrait via parser CSV structuré + Filtre anti-récapitulatif")
    elif filename.endswith(".pdf") or "pdf" in content_type:
        source_type = "pdf"
        raw_items, pdf_notes = await ingestion_service.parse_pdf_bytes_smart(
            content,
            ref_date=today,
            llm_model=settings_row.preferred_llm_model,
            vision_model=settings_row.preferred_vision_model,
        )
        notes.extend(pdf_notes)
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
    return source_type, raw_items, notes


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
        amount_val = round(abs(float(ai_result.amount)), 2)

        existing_sigs = get_existing_signatures(db)
        sig = _make_tx_signature(tx_date, amount_val, ai_result.clean_merchant)
        ai_result.is_duplicate = sig in existing_sigs

        new_db_transaction = models.Transaction(
            date=tx_date,
            raw_text=payload.raw_text,
            clean_merchant=ai_result.clean_merchant,
            amount=amount_val,
            category=ai_result.category,
            is_recurring=ai_result.is_recurring,
        )

        db.add(new_db_transaction)
        settings_row.current_bank_balance = round(
            settings_row.current_bank_balance - amount_val, 2
        )
        db.commit()
        db.refresh(new_db_transaction)

        ai_result.id = new_db_transaction.id
        ai_result.new_bank_balance = settings_row.current_bank_balance
        return ai_result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"LLM or DB error: {str(e)}")


@app.post("/transactions/ingest/preview", response_model=IngestionPreviewResponse)
async def preview_transaction_file(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    settings_row = _get_or_create_settings(db)
    today = date.today()
    source_type, raw_items, notes = await _extract_raw_items_from_upload(
        file, settings_row, today
    )

    preview_items = await ingestion_service.prepare_preview_items(
        raw_items=raw_items,
        db=db,
        ref_date=today,
        llm_model=settings_row.preferred_llm_model,
    )
    if not preview_items:
        raise HTTPException(
            status_code=400,
            detail="Aucune transaction valide retenue après filtrage des lignes récapitulatives (soldes / totaux).",
        )
    dup_count = sum(1 for item in preview_items if item.is_duplicate)
    susp_count = sum(1 for item in preview_items if item.is_suspicious)

    return IngestionPreviewResponse(
        source_type=source_type,
        items=preview_items,
        duplicate_count=dup_count,
        suspicious_count=susp_count,
        notes=notes,
    )


@app.post("/transactions/ingest/confirm", response_model=BulkIngestionResponse)
def confirm_preview_transactions(
    payload: IngestionConfirmRequest,
    db: Session = Depends(get_db),
):
    settings_row = _get_or_create_settings(db)
    saved_txs: List[models.Transaction] = []
    total_deducted = 0.0

    for item in payload.items:
        amt = round(abs(float(item.amount)), 2)
        db_tx = models.Transaction(
            date=item.date,
            raw_text=item.raw_text,
            clean_merchant=item.clean_merchant.strip() or "Inconnu",
            amount=amt,
            category=item.category,
            is_recurring=item.is_recurring,
        )
        db.add(db_tx)
        saved_txs.append(db_tx)
        total_deducted += amt

    if saved_txs:
        settings_row.current_bank_balance = round(
            settings_row.current_bank_balance - total_deducted, 2
        )
        db.commit()
        for tx in saved_txs:
            db.refresh(tx)

    return BulkIngestionResponse(
        source_type=payload.source_type,
        imported_count=len(saved_txs),
        skipped_count=0,
        transactions=saved_txs,
        new_bank_balance=settings_row.current_bank_balance,
        notes=["Import validé et solde bancaire mis à jour"],
    )


@app.post("/transactions/ingest/file", response_model=BulkIngestionResponse)
async def ingest_transaction_file(
    file: UploadFile = File(...),
    skip_duplicates: bool = Query(default=True),
    db: Session = Depends(get_db),
):
    settings_row = _get_or_create_settings(db)
    today = date.today()
    source_type, raw_items, notes = await _extract_raw_items_from_upload(
        file, settings_row, today
    )

    saved_txs, skipped = await ingestion_service.resolve_and_save_items(
        raw_items=raw_items,
        db=db,
        ref_date=today,
        llm_model=settings_row.preferred_llm_model,
        skip_duplicates=skip_duplicates,
    )

    if saved_txs:
        total_deducted = sum(float(tx.amount) for tx in saved_txs)
        settings_row.current_bank_balance = round(
            settings_row.current_bank_balance - total_deducted, 2
        )
        db.commit()

    return BulkIngestionResponse(
        source_type=source_type,
        imported_count=len(saved_txs),
        skipped_count=skipped,
        transactions=saved_txs,
        new_bank_balance=settings_row.current_bank_balance,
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

    settings_row = _get_or_create_settings(db)

    if payload.clean_merchant is not None:
        tx.clean_merchant = payload.clean_merchant.strip()
    if payload.amount is not None:
        old_amt = float(tx.amount)
        new_amt = round(abs(float(payload.amount)), 2)
        tx.amount = new_amt
        settings_row.current_bank_balance = round(
            settings_row.current_bank_balance + (old_amt - new_amt), 2
        )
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

    settings_row = _get_or_create_settings(db)
    settings_row.current_bank_balance = round(
        settings_row.current_bank_balance + float(tx.amount), 2
    )
    db.delete(tx)
    db.commit()
    return {
        "status": "deleted",
        "id": tx_id,
        "new_bank_balance": settings_row.current_bank_balance,
    }
