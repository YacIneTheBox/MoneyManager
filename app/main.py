import asyncio
import calendar
from datetime import date, datetime, timedelta, timezone
import secrets
import webbrowser

import httpx
import math
from contextlib import asynccontextmanager
from typing import List, Optional
from urllib.parse import urlparse
import uuid

from fastapi import BackgroundTasks, Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from sqlalchemy import extract, func
from sqlalchemy.orm import Session

from app import models
from app.database import BASE_DIR, SessionLocal, get_db, run_database_migrations
from app.schemas import (
    AssistantAnswer,
    AssistantAskRequest,
    BalanceHistoryResponse,
    BalancePoint,
    TransactionBudgetScopeRequest,
    BankSyncProgress,
    AccountCreate,
    AccountRead,
    AccountTransferCreate,
    AccountTransferRead,
    AccountTypeTotal,
    AccountUpdate,
    BankConfigRead,
    BankConfigUpdate,
    BankConnectionRead,
    BankConnectRequest,
    BankConnectResponse,
    BankInstitution,
    BankSyncResult,
    NetWorthSummary,
    AIConfigRead,
    AIConfigUpdate,
    AIProviderPreset,
    AITestResponse,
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
from app.services import assistant, bank_sync
from app.services.bank_sync import BankProviderError
from app.services.calculator import BudgetEngine
from app.services.calendar_service import CalendarService
from app.services.ingestion_service import (
    IngestionService,
    _make_tx_signature,
    get_existing_signatures,
    match_saved_merchant_rule,
)
from app.services.llm_client import (
    CLOUD_PROVIDER_PRESETS,
    LLMProviderError,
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
    # Retour de la banque dans le navigateur système (sans jeton de session) : protégé par le
    # paramètre "state" aléatoire à usage unique
    "/bank/callback",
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

@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Applique au démarrage le fournisseur IA enregistré (Ollama local ou cloud)
    db = SessionLocal()
    try:
        _apply_ai_config(_get_or_create_settings(db))
    finally:
        db.close()
    yield


app = FastAPI(
    title="Local Dynamic Budgeting Engine",
    version="0.8.0",
    dependencies=[Depends(verify_vault_access)],
    lifespan=lifespan,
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
    "img-src 'self' data: blob: https://enablebanking.com https://*.enablebanking.com; "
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
    # Le solde saisi est le solde budgétaire total : l'écart est appliqué au compte principal
    requested_balance = round(float(payload.current_bank_balance), 2)
    budget_balance = _sync_budget_balance(db)
    if abs(requested_balance - budget_balance) >= 0.005:
        _apply_balance_delta(db, _ensure_primary_account(db), requested_balance - budget_balance)
    row.monthly_income = payload.monthly_income
    row.savings_target_percent = payload.savings_target_percent
    # Si des charges sont détaillées, leur somme fait foi (le champ des paramètres peut être obsolète)
    if db.query(func.count(models.FixedBill.id)).scalar():
        _sync_fixed_bills_total(db)
    else:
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


# ============================================================================
# COMPTES MULTIPLES & PATRIMOINE
# ============================================================================
# Les comptes sont la source de vérité des soldes. BudgetSettings.current_bank_balance
# reste un miroir (somme des comptes inclus dans le budget) lu par le moteur budgétaire.


def _ensure_primary_account(db: Session) -> models.Account:
    """Garantit l'existence d'un compte principal actif et le retourne."""
    primary = (
        db.query(models.Account)
        .filter(models.Account.is_primary.is_(True), models.Account.is_archived.is_(False))
        .first()
    )
    if primary:
        return primary
    candidate = (
        db.query(models.Account)
        .filter(models.Account.is_archived.is_(False))
        .order_by(models.Account.include_in_budget.desc(), models.Account.id.asc())
        .first()
    )
    if candidate is None:
        settings_row = _get_or_create_settings(db)
        candidate = models.Account(
            name="Compte courant",
            type="checking",
            balance=round(float(settings_row.current_bank_balance or 0.0), 2),
            include_in_budget=True,
            is_primary=True,
        )
        db.add(candidate)
    db.query(models.Account).update({models.Account.is_primary: False})
    candidate.is_primary = True
    db.commit()
    db.refresh(candidate)
    return candidate


def _sync_budget_balance(db: Session) -> float:
    """Recalcule le miroir du solde budgétaire (somme des comptes inclus au budget)."""
    total = (
        db.query(func.sum(models.Account.balance))
        .filter(models.Account.include_in_budget.is_(True), models.Account.is_archived.is_(False))
        .scalar()
    )
    settings_row = _get_or_create_settings(db)
    settings_row.current_bank_balance = round(float(total or 0.0), 2)
    _record_balance_snapshot(db, settings_row.current_bank_balance)
    return settings_row.current_bank_balance


def _record_balance_snapshot(db: Session, balance: float) -> None:
    """Mémorise le solde du jour (un relevé par jour, le dernier l'emporte). L'appelant valide."""
    today = date.today()
    snap = db.get(models.BalanceSnapshot, today)
    if snap is None:
        db.add(models.BalanceSnapshot(date=today, balance=round(balance, 2)))
    else:
        snap.balance = round(balance, 2)


def _budget_outflows_by_day(db: Session, start: date, end: date) -> dict:
    """Argent sorti des comptes du budget chaque jour : dépenses (y compris hors budget, l'argent
    est bien parti) et virements vers des comptes hors budget, moins les virements entrants."""
    budget_ids = {
        a.id for a in db.query(models.Account.id).filter(models.Account.include_in_budget.is_(True)).all()
    }
    out: dict = {}
    rows = (
        db.query(models.Transaction.date, models.Transaction.amount, models.Transaction.account_id)
        .filter(models.Transaction.date >= start, models.Transaction.date <= end)
        .all()
    )
    for d, amount, account_id in rows:
        if account_id is None or account_id in budget_ids:
            out[d] = out.get(d, 0.0) + abs(float(amount))
    transfers = (
        db.query(models.AccountTransfer)
        .filter(models.AccountTransfer.date >= start, models.AccountTransfer.date <= end)
        .all()
    )
    for t in transfers:
        from_budget, to_budget = t.from_account_id in budget_ids, t.to_account_id in budget_ids
        if from_budget and not to_budget:
            out[t.date] = out.get(t.date, 0.0) + float(t.amount)
        elif to_budget and not from_budget:
            out[t.date] = out.get(t.date, 0.0) - float(t.amount)
    return out


def _resolve_account(db: Session, account_id: Optional[int], for_write: bool = True) -> models.Account:
    """Compte ciblé par une opération ; None => compte principal."""
    if account_id is None:
        return _ensure_primary_account(db)
    account = db.query(models.Account).filter(models.Account.id == account_id).first()
    if not account:
        raise HTTPException(status_code=404, detail=f"Compte {account_id} introuvable")
    if for_write and account.is_archived:
        raise HTTPException(status_code=400, detail=f"Le compte « {account.name} » est archivé.")
    return account


def _apply_balance_delta(db: Session, account: models.Account, delta: float) -> float:
    """Applique un mouvement sur un compte et met à jour le miroir budgétaire (sans commit)."""
    account.balance = round(float(account.balance) + float(delta), 2)
    db.flush()
    return _sync_budget_balance(db)


def _account_read(db: Session, account: models.Account) -> AccountRead:
    count = (
        db.query(func.count(models.Transaction.id))
        .filter(models.Transaction.account_id == account.id)
        .scalar()
        or 0
    )
    data = AccountRead.model_validate(account)
    data.transaction_count = int(count)
    return data


def _set_primary(db: Session, account: models.Account) -> None:
    db.query(models.Account).filter(models.Account.id != account.id).update(
        {models.Account.is_primary: False}
    )
    account.is_primary = True


@app.get("/accounts", response_model=List[AccountRead])
def list_accounts(include_archived: bool = Query(default=False), db: Session = Depends(get_db)):
    _ensure_primary_account(db)
    query = db.query(models.Account)
    if not include_archived:
        query = query.filter(models.Account.is_archived.is_(False))
    rows = query.order_by(models.Account.is_primary.desc(), models.Account.id.asc()).all()
    return [_account_read(db, a) for a in rows]


@app.post("/accounts", response_model=AccountRead)
def create_account(payload: AccountCreate, db: Session = Depends(get_db)):
    _ensure_primary_account(db)
    include = (
        payload.include_in_budget
        if payload.include_in_budget is not None
        else payload.type in models.BUDGET_ACCOUNT_TYPES
    )
    account = models.Account(
        name=payload.name.strip(),
        type=payload.type,
        institution=(payload.institution or "").strip() or None,
        balance=round(float(payload.balance), 2),
        currency=payload.currency.upper(),
        include_in_budget=include,
        is_primary=False,
    )
    db.add(account)
    db.flush()
    if payload.is_primary:
        _set_primary(db, account)
    _sync_budget_balance(db)
    db.commit()
    db.refresh(account)
    return _account_read(db, account)


@app.patch("/accounts/{account_id}", response_model=AccountRead)
def update_account(account_id: int, payload: AccountUpdate, db: Session = Depends(get_db)):
    account = _resolve_account(db, account_id, for_write=False)
    if payload.name is not None:
        account.name = payload.name.strip()
    if payload.type is not None:
        account.type = payload.type
    if payload.institution is not None:
        account.institution = payload.institution.strip() or None
    if payload.balance is not None:
        account.balance = round(float(payload.balance), 2)
    if payload.include_in_budget is not None:
        account.include_in_budget = payload.include_in_budget
    if payload.is_archived is not None:
        if payload.is_archived and account.is_primary:
            raise HTTPException(
                status_code=400,
                detail="Impossible d'archiver le compte principal : désignez d'abord un autre compte principal.",
            )
        account.is_archived = payload.is_archived
    if payload.is_primary:
        if account.is_archived:
            raise HTTPException(status_code=400, detail="Un compte archivé ne peut pas être principal.")
        _set_primary(db, account)
    elif payload.is_primary is False and account.is_primary:
        raise HTTPException(
            status_code=400, detail="Désignez un autre compte comme principal plutôt que de retirer ce statut."
        )
    db.flush()
    _sync_budget_balance(db)
    db.commit()
    db.refresh(account)
    return _account_read(db, account)


@app.delete("/accounts/{account_id}")
def delete_account(account_id: int, db: Session = Depends(get_db)):
    account = _resolve_account(db, account_id, for_write=False)
    if account.is_primary:
        raise HTTPException(status_code=400, detail="Impossible de supprimer le compte principal.")
    has_tx = db.query(models.Transaction.id).filter(models.Transaction.account_id == account.id).first()
    has_transfer = (
        db.query(models.AccountTransfer.id)
        .filter(
            (models.AccountTransfer.from_account_id == account.id)
            | (models.AccountTransfer.to_account_id == account.id)
        )
        .first()
    )
    if has_tx or has_transfer:
        # Historique conservé : archivage plutôt que suppression
        account.is_archived = True
        status = "archived"
    else:
        db.delete(account)
        status = "deleted"
    db.flush()
    _sync_budget_balance(db)
    db.commit()
    return {"status": status, "id": account_id}


@app.get("/accounts/summary", response_model=NetWorthSummary)
def get_net_worth_summary(db: Session = Depends(get_db)):
    _ensure_primary_account(db)
    accounts = (
        db.query(models.Account)
        .filter(models.Account.is_archived.is_(False))
        .order_by(models.Account.is_primary.desc(), models.Account.id.asc())
        .all()
    )
    by_type: dict = {}
    for a in accounts:
        entry = by_type.setdefault(a.type, {"total": 0.0, "count": 0})
        entry["total"] += float(a.balance)
        entry["count"] += 1
    budget_balance = sum(float(a.balance) for a in accounts if a.include_in_budget)
    net_worth = sum(float(a.balance) for a in accounts)
    return NetWorthSummary(
        net_worth=round(net_worth, 2),
        budget_balance=round(budget_balance, 2),
        savings_balance=round(net_worth - budget_balance, 2),
        by_type=[
            AccountTypeTotal(type=t, total=round(v["total"], 2), count=v["count"])
            for t, v in sorted(by_type.items(), key=lambda kv: -kv[1]["total"])
        ],
        accounts=[_account_read(db, a) for a in accounts],
    )


@app.post("/assistant/ask", response_model=AssistantAnswer)
async def assistant_ask(payload: AssistantAskRequest, db: Session = Depends(get_db)):
    """
    « Demander à Aura » : la question est comprise par des règles (ou, à défaut, par l'IA, qui ne
    reçoit QUE la question), puis la réponse est calculée par le moteur budgétaire.
    """
    today = date.today()
    settings_row = _get_or_create_settings(db)
    cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(today, settings_row.payday_day)

    query = assistant.parse_question_rules(payload.question, today, cycle_start, cycle_end)
    source = "rules"
    if query.intent == "unknown":
        source = "none"
        try:
            model = await llm_service._resolve_text_model(settings_row.preferred_llm_model)
            raw = await llm_service._generate_json(
                assistant.build_ai_prompt(payload.question, today, cycle_start, cycle_end), model=model, timeout=30.0
            )
            ai_query = assistant.validate_ai_query(raw, today, cycle_end)
            if ai_query and ai_query.intent != "unknown":
                query, source = ai_query, "ai"
        except Exception:
            pass  # IA indisponible ou réponse inexploitable : on reste sur « non compris »

    if query.intent == "unknown":
        return AssistantAnswer(
            intent="unknown",
            source="none",
            understood=assistant.understood_label(query, today),
            answer="Je n'ai pas compris cette question. Je peux te donner ton solde, ce que tu peux "
            "dépenser, tes dépenses sur une période, ton solde futur, ou te dire si un achat passe. Par exemple :",
            suggestions=assistant.SUGGESTIONS,
        )

    understood = assistant.understood_label(query, today)
    common = dict(intent=query.intent, source=source, understood=understood)

    if query.intent == "spending":
        result = assistant.compute_spending(db, query)
        text, details = assistant.spending_answer(result, query, today)
        return AssistantAnswer(
            **common, value=assistant.spending_value(result, query) if result.count else 0.0,
            value_suffix=" / jour" if query.mode == "average" else "", answer=text, details=details,
            transaction_count=result.count, transaction_ids=result.ids,
            period_start=query.start, period_end=query.end,
        )

    balance = _sync_budget_balance(db)

    if query.intent == "balance":
        accounts = (
            db.query(models.Account)
            .filter(models.Account.include_in_budget.is_(True), models.Account.is_archived.is_(False))
            .order_by(models.Account.id.asc())
            .all()
        )
        details = [f"{a.name} : {assistant.eur(a.balance)}" for a in accounts] if len(accounts) > 1 else []
        details.append(assistant._sentence(f"Prochaine paie : {assistant.day_label(cycle_end + timedelta(days=1), today)}"))
        return AssistantAnswer(
            **common, value=round(balance, 2), answer=f"Tu as {assistant.eur(balance)} sur tes comptes du budget.",
            details=details,
        )

    def dashboard_daily_limit() -> float:
        # Même calcul que « Dotation du jour » sur le tableau de bord
        budget_req, round_up_sav, _ = _build_current_budget_request(settings_row, today, db)
        return BudgetEngine.calculate_daily_limit(
            budget_req, ref_date=today, round_up_savings=round_up_sav,
            burn_stats=BudgetEngine.get_daily_burn_rate_stats(db, today, settings_row.payday_day),
        ).daily_liquid_limit

    if query.intent == "allowance_today":
        limit = dashboard_daily_limit()
        spent_today = sum(
            float(t.amount)
            for t in db.query(models.Transaction).filter(models.Transaction.exclude_from_budget.is_(False)).all()
            if (t.budget_date or t.date) == today
        )
        left = round(max(0.0, limit - spent_today), 2)
        text = (
            f"Il te reste {assistant.eur(left)} à dépenser aujourd'hui."
            if limit - spent_today >= 0
            else f"Tu as dépassé ton budget du jour de {assistant.eur(spent_today - limit)}."
        )
        return AssistantAnswer(
            **common, value=left, answer=text,
            details=[
                f"Budget du jour : {assistant.eur(limit)} (protège ton épargne et tes factures).",
                f"Déjà dépensé aujourd'hui : {assistant.eur(spent_today)}.",
            ],
        )

    if query.intent == "purchase":
        if not query.amount:
            return AssistantAnswer(
                **common, answer="Indique le prix pour que je vérifie, par exemple : « est-ce que je peux m'acheter une veste à 90 € ? »",
            )
        check = check_purchase_affordability(
            PurchaseCheckRequest(item_name=query.item or "Achat", amount=query.amount), db
        )
        text, details = assistant.purchase_answer(check, query.item)
        return AssistantAnswer(
            **common, value=round(check.new_daily_limit, 2), value_suffix=" / jour après l'achat",
            verdict=check.verdict, answer=text, details=details,
        )

    ctx = assistant.BudgetContext(
        balance=balance,
        monthly_income=settings_row.monthly_income,
        savings_target_percent=settings_row.savings_target_percent,
        fixed_bills=settings_row.fixed_bills,
        payday_day=settings_row.payday_day,
    )
    events = calendar_service.extract_cycle_events(today, query.target_date, db)
    reserves = round(sum(float(ev.estimated_cost) for ev in events if ev.date >= today), 2)
    pred = assistant.compute_projection(db, ctx, query.target_date, today, reserves)

    if query.intent == "projection":
        value, text, details = assistant.projection_answer(pred, query.target_date, today, reserves, ctx)
        suffix = ""
    else:
        # Sans objectif chiffré jusqu'à la paie : la réponse est la dotation du tableau de bord
        default_goal = not query.target_amount and query.target_date == cycle_end
        value, text, details = assistant.daily_target_answer(
            ctx, query, today, reserves, pred.paydays_crossed, pred.real_daily_burn_rate,
            dotation=dashboard_daily_limit() if default_goal else None,
        )
        suffix = " / jour" if query.scope == "day" else ""
    return AssistantAnswer(
        **common, value=value, value_suffix=suffix, answer=text, details=details,
        target_date=query.target_date, daily_pace=pred.real_daily_burn_rate, event_reserves=reserves,
    )


@app.get("/accounts/balance-history", response_model=BalanceHistoryResponse)
def get_balance_history(db: Session = Depends(get_db)):
    """
    Solde des comptes du budget sur le cycle de paie en cours, jour par jour, puis projection
    jusqu'à la prochaine paie au rythme de dépense réel.
    Les jours sans relevé sont reconstitués à rebours : solde de fin de journée = solde du
    lendemain + l'argent sorti le lendemain. Un relevé réel (remboursement, correction) fait foi.
    """
    today = date.today()
    settings_row = _get_or_create_settings(db)
    current = _sync_budget_balance(db)  # enregistre aussi le relevé du jour
    db.commit()

    cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(today, settings_row.payday_day)
    outflows = _budget_outflows_by_day(db, cycle_start, today)
    snapshots = {
        s.date: s.balance
        for s in db.query(models.BalanceSnapshot)
        .filter(models.BalanceSnapshot.date >= cycle_start, models.BalanceSnapshot.date <= today)
        .all()
    }

    points: List[BalancePoint] = []
    balance = current
    day = today
    while day >= cycle_start:
        recorded = day in snapshots
        if recorded:
            balance = snapshots[day]
        points.append(BalancePoint(date=day, balance=round(balance, 2), recorded=recorded))
        balance += outflows.get(day, 0.0)  # solde de la veille au soir
        day -= timedelta(days=1)
    points.reverse()

    pace = BudgetEngine.get_daily_burn_rate_stats(db, today, settings_row.payday_day)["smart_burn_rate"]
    pace = round(max(0.0, float(pace)), 2)
    projection = [
        BalancePoint(date=today + timedelta(days=k), balance=round(current - pace * k, 2))
        for k in range((cycle_end - today).days + 1)
    ]
    return BalanceHistoryResponse(
        cycle_start=cycle_start,
        cycle_end=cycle_end,
        today=today,
        points=points,
        projection=projection,
        daily_pace=pace,
    )


@app.get("/accounts/transfers", response_model=List[AccountTransferRead])
def list_account_transfers(
    account_id: Optional[int] = Query(default=None), db: Session = Depends(get_db)
):
    query = db.query(models.AccountTransfer)
    if account_id is not None:
        query = query.filter(
            (models.AccountTransfer.from_account_id == account_id)
            | (models.AccountTransfer.to_account_id == account_id)
        )
    return query.order_by(models.AccountTransfer.date.desc(), models.AccountTransfer.id.desc()).all()


@app.post("/accounts/transfers", response_model=AccountTransferRead)
def create_account_transfer(payload: AccountTransferCreate, db: Session = Depends(get_db)):
    if payload.from_account_id == payload.to_account_id:
        raise HTTPException(status_code=400, detail="Les comptes source et destination doivent être différents.")
    source = _resolve_account(db, payload.from_account_id)
    target = _resolve_account(db, payload.to_account_id)
    amount = round(float(payload.amount), 2)
    transfer = models.AccountTransfer(
        date=payload.date or date.today(),
        from_account_id=source.id,
        to_account_id=target.id,
        amount=amount,
        label=(payload.label or "").strip() or None,
    )
    db.add(transfer)
    _apply_balance_delta(db, source, -amount)
    _apply_balance_delta(db, target, amount)
    db.commit()
    db.refresh(transfer)
    return transfer


@app.delete("/accounts/transfers/{transfer_id}")
def delete_account_transfer(transfer_id: int, db: Session = Depends(get_db)):
    transfer = db.query(models.AccountTransfer).filter(models.AccountTransfer.id == transfer_id).first()
    if not transfer:
        raise HTTPException(status_code=404, detail="Virement introuvable")
    source = _resolve_account(db, transfer.from_account_id, for_write=False)
    target = _resolve_account(db, transfer.to_account_id, for_write=False)
    _apply_balance_delta(db, source, float(transfer.amount))
    _apply_balance_delta(db, target, -float(transfer.amount))
    db.delete(transfer)
    db.commit()
    return {"status": "deleted", "id": transfer_id}


# ============================================================================
# SYNCHRONISATION BANCAIRE OPEN BANKING (DSP2 — ENABLE BANKING)
# ============================================================================

DEFAULT_BANK_REDIRECT_URL = "http://127.0.0.1:8000/bank/callback"


def _make_bank_client(row: models.BudgetSettings) -> bank_sync.EnableBankingClient:
    """Fabrique du client bancaire (remplaçable dans les tests)."""
    return bank_sync.EnableBankingClient(row.bank_app_id or "", row.bank_private_key or "")


def _bank_config_response(row: models.BudgetSettings) -> BankConfigRead:
    return BankConfigRead(
        configured=bool(row.bank_app_id and row.bank_private_key),
        app_id=row.bank_app_id,
        has_private_key=bool(row.bank_private_key),
        redirect_url=row.bank_redirect_url or DEFAULT_BANK_REDIRECT_URL,
        default_redirect_url=DEFAULT_BANK_REDIRECT_URL,
    )


def _connection_read(db: Session, conn: models.BankConnection) -> BankConnectionRead:
    data = BankConnectionRead.model_validate(conn)
    data.account_ids = [
        a.id
        for a in db.query(models.Account.id)
        .filter(models.Account.bank_connection_id == conn.id, models.Account.is_archived.is_(False))
        .all()
    ]
    return data


def _as_utc(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _get_connection(db: Session, connection_id: int) -> models.BankConnection:
    conn = db.query(models.BankConnection).filter(models.BankConnection.id == connection_id).first()
    if not conn:
        raise HTTPException(status_code=404, detail="Connexion bancaire introuvable")
    return conn


@app.get("/bank/config", response_model=BankConfigRead)
def get_bank_config(db: Session = Depends(get_db)):
    return _bank_config_response(_get_or_create_settings(db))


@app.put("/bank/config", response_model=BankConfigRead)
def update_bank_config(payload: BankConfigUpdate, db: Session = Depends(get_db)):
    row = _get_or_create_settings(db)
    if payload.app_id is not None:
        row.bank_app_id = payload.app_id.strip() or None
    if payload.private_key is not None:
        key = payload.private_key.strip()
        if key and "PRIVATE KEY" not in key:
            raise HTTPException(status_code=422, detail="La clé privée doit être au format PEM (-----BEGIN PRIVATE KEY-----).")
        row.bank_private_key = key or None
    if payload.redirect_url is not None:
        url = payload.redirect_url.strip()
        row.bank_redirect_url = _validate_api_base_url(url) if url else None
    db.commit()
    db.refresh(row)
    return _bank_config_response(row)


@app.get("/bank/institutions", response_model=List[BankInstitution])
async def list_bank_institutions(country: str = Query(default="FR", min_length=2, max_length=2), db: Session = Depends(get_db)):
    try:
        client = _make_bank_client(_get_or_create_settings(db))
        return await client.list_institutions(country)
    except BankProviderError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Enable Banking injoignable : {type(e).__name__}")


@app.get("/bank/connections", response_model=List[BankConnectionRead])
def list_bank_connections(db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    rows = (
        db.query(models.BankConnection)
        .filter(models.BankConnection.status != "revoked")
        .order_by(models.BankConnection.id.desc())
        .all()
    )
    changed = False
    for conn in rows:
        if conn.status == "active" and conn.valid_until and _as_utc(conn.valid_until) < now:
            conn.status = "expired"
            changed = True
    if changed:
        db.commit()
    return [_connection_read(db, c) for c in rows]


@app.post("/bank/connections", response_model=BankConnectResponse)
async def start_bank_connection(payload: BankConnectRequest, db: Session = Depends(get_db)):
    row = _get_or_create_settings(db)
    state = secrets.token_urlsafe(32)
    conn = models.BankConnection(
        provider="enablebanking",
        aspsp_name=payload.aspsp_name.strip(),
        aspsp_country=payload.country.upper(),
        state=state,
        status="pending",
    )
    try:
        client = _make_bank_client(row)
        auth = await client.start_authorization(
            aspsp_name=conn.aspsp_name,
            country=conn.aspsp_country,
            redirect_url=row.bank_redirect_url or DEFAULT_BANK_REDIRECT_URL,
            state=state,
            valid_until=bank_sync.consent_expiry(),
        )
    except BankProviderError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Enable Banking injoignable : {type(e).__name__}")
    auth_url = auth.get("url")
    if not auth_url or not str(auth_url).startswith("https://"):
        raise HTTPException(status_code=502, detail="URL d'autorisation bancaire invalide.")
    db.add(conn)
    db.commit()
    db.refresh(conn)

    opened = False
    if payload.open_browser:
        # Ouvre la page de la banque dans le navigateur système (fonctionne aussi depuis l'app Tauri)
        try:
            opened = bool(webbrowser.open(auth_url, new=2))
        except Exception:
            opened = False
    return BankConnectResponse(connection_id=conn.id, auth_url=auth_url, opened_in_browser=opened)


def _callback_page(title: str, message: str, ok: bool) -> HTMLResponse:
    from html import escape

    color = "#34d399" if ok else "#fb7185"
    body = f"""<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Aura Money</title>
<style>body{{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
background:#0b0d12;color:#e2e8f0;font-family:system-ui,sans-serif}}main{{max-width:28rem;padding:2rem;
border:1px solid #1e2430;border-radius:1rem;background:#11151d;text-align:center}}
h1{{color:{color};font-size:1.25rem}}p{{color:#94a3b8;line-height:1.5}}</style></head>
<body><main><h1>{escape(title)}</h1><p>{escape(message)}</p></main></body></html>"""
    return HTMLResponse(content=body, status_code=200 if ok else 400)


@app.get("/bank/callback", include_in_schema=False)
async def bank_callback(
    background_tasks: BackgroundTasks,
    state: Optional[str] = Query(default=None),
    code: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
    error_description: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    if not state:
        return _callback_page("Lien invalide", "Paramètre de sécurité manquant.", ok=False)
    conn = (
        db.query(models.BankConnection)
        .filter(models.BankConnection.state == state, models.BankConnection.status == "pending")
        .first()
    )
    if not conn:
        return _callback_page("Lien expiré", "Cette autorisation a déjà été utilisée ou n'existe pas.", ok=False)
    conn.state = None  # usage unique
    if error or not code:
        conn.status = "error"
        conn.last_error = (error_description or error or "Autorisation refusée")[:300]
        db.commit()
        return _callback_page("Connexion annulée", "La banque n'a pas autorisé l'accès. Vous pouvez réessayer depuis Aura Money.", ok=False)

    try:
        session = await _make_bank_client(_get_or_create_settings(db)).create_session(code)
    except (BankProviderError, httpx.HTTPError) as e:
        conn.status = "error"
        conn.last_error = str(e)[:300]
        db.commit()
        return _callback_page("Échec de la connexion", str(e), ok=False)

    conn.session_id = session.get("session_id")
    valid_until = (session.get("access") or {}).get("valid_until")
    try:
        conn.valid_until = datetime.fromisoformat(str(valid_until).replace("Z", "+00:00")) if valid_until else None
    except ValueError:
        conn.valid_until = None
    conn.status = "active"
    conn.last_error = None
    _ensure_primary_account(db)  # le compte manuel existant reste le compte principal

    for raw_acc in session.get("accounts", []):
        info = bank_sync.describe_bank_account(raw_acc)
        if not info["uid"]:
            continue
        account = db.query(models.Account).filter(models.Account.external_id == info["uid"]).first()
        if account is None:
            account = models.Account(
                name=info["name"],
                type=info["type"],
                institution=conn.aspsp_name,
                balance=0.0,
                currency=info["currency"],
                include_in_budget=info["type"] in models.BUDGET_ACCOUNT_TYPES,
                external_id=info["uid"],
            )
            db.add(account)
        account.bank_connection_id = conn.id
        account.is_archived = False
    db.commit()

    background_tasks.add_task(_background_bank_sync, conn.id)
    return _callback_page(
        "Banque connectée",
        f"{conn.aspsp_name} est reliée à Aura Money. La synchronisation démarre : vous pouvez fermer cet onglet et revenir dans l'application.",
        ok=True,
    )


# Avancement des synchronisations en arrière-plan (en mémoire : il ne survit pas à un redémarrage)
_bank_sync_progress: dict[int, BankSyncProgress] = {}


def _merchant_memo_key(item: dict) -> str:
    """Clé de regroupement d'un commerçant : sans chiffres ni ponctuation (dates, n° de carte)."""
    base = (item.get("counterparty") or item.get("raw_text") or "").lower()
    key = " ".join("".join(ch if ch.isalpha() else " " for ch in base).split())
    # Un libellé trop court (« cb », « prlv ») regrouperait des commerçants différents
    return key if len(key.replace(" ", "")) >= 5 else ""


async def _sync_bank_connection(
    db: Session, conn: models.BankConnection, progress: Optional[BankSyncProgress] = None
) -> BankSyncResult:
    result = BankSyncResult(connection_id=conn.id)
    now = datetime.now(timezone.utc)
    if conn.status == "active" and conn.valid_until and _as_utc(conn.valid_until) < now:
        conn.status = "expired"
        db.commit()
    if conn.status != "active":
        raise BankProviderError(
            "Consentement bancaire expiré : reconnectez la banque." if conn.status == "expired"
            else "Cette connexion bancaire n'est pas active."
        )

    settings_row = _get_or_create_settings(db)
    client = _make_bank_client(settings_row)
    accounts = (
        db.query(models.Account)
        .filter(models.Account.bank_connection_id == conn.id, models.Account.is_archived.is_(False))
        .all()
    )
    today = date.today()

    # Phase 1 — appels réseau uniquement : une erreur bancaire n'écrit rien en base
    fetched = []
    for account in accounts:
        if not account.external_id:
            continue
        since = (
            _as_utc(account.last_synced_at).date() - timedelta(days=7)
            if account.last_synced_at
            else today - timedelta(days=bank_sync.INITIAL_HISTORY_DAYS)
        )
        raw_txs = await client.get_transactions(account.external_id, since)
        balance = bank_sync.pick_balance(await client.get_balances(account.external_id))
        fetched.append((account, raw_txs, balance))

    # Phase 2 — application des changements
    known = {
        r[0]
        for r in db.query(models.Transaction.external_id)
        .filter(models.Transaction.external_id.isnot(None))
        .all()
    }
    to_classify = []
    for account, raw_txs, balance in fetched:
        for raw in raw_txs:
            item = bank_sync.normalize_transaction(raw)
            if not item or item["external_id"] in known:
                continue
            known.add(item["external_id"])
            if item["amount"] <= 0:
                result.skipped_count += 1  # entrée d'argent : le solde bancaire en tient compte
                continue
            to_classify.append((account, item))

    if progress:
        progress.phase = "classifying"
        progress.total = len(to_classify)

    # Une même enseigne revient souvent (20 passages chez le même commerçant) : on réutilise
    # sa classification au lieu de réinterroger l'IA pour chaque opération.
    memo: dict[str, dict] = {}
    # Chargés une seule fois pour toute la synchronisation (et non à chaque opération)
    existing_sigs = get_existing_signatures(db)
    merchant_rules = db.query(models.MerchantRule).all()
    for account, item in to_classify:
        if progress:
            progress.done += 1
        key = _merchant_memo_key(item)
        known_class = memo.get(key) if key else None
        raw_item = {
            "raw_text": item["raw_text"],
            "clean_merchant": item["counterparty"],
            "amount": item["amount"],
            "date": item["date"],
        }
        if known_class:
            raw_item.update(known_class)
        previews = await ingestion_service.prepare_preview_items(
            raw_items=[raw_item],
            db=db,
            ref_date=today,
            llm_model=settings_row.preferred_llm_model,
            existing_sigs=existing_sigs,
            rules=merchant_rules,
        )
        if not previews:
            result.skipped_count += 1
            continue
        preview = previews[0]
        if key and not known_class and preview.category != "Other":
            memo[key] = {
                "clean_merchant": preview.clean_merchant,
                "category": preview.category,
                "is_recurring": preview.is_recurring,
            }

        if preview.is_duplicate:
            # Déjà saisie manuellement (même date, montant, commerçant) : on la relie à la banque
            existing = (
                db.query(models.Transaction)
                .filter(
                    models.Transaction.date == preview.date,
                    models.Transaction.amount == preview.amount,
                    models.Transaction.external_id.is_(None),
                )
                .all()
            )
            match = next(
                (t for t in existing if (t.clean_merchant or "").strip().lower() == preview.clean_merchant.strip().lower()),
                existing[0] if existing else None,
            )
            if match:
                match.external_id = item["external_id"]
                match.account_id = account.id
                result.matched_count += 1
            else:
                result.skipped_count += 1
            continue

        db.add(models.Transaction(
            date=preview.date,
            raw_text=preview.raw_text,
            clean_merchant=preview.clean_merchant,
            amount=preview.amount,
            category=preview.category,
            is_recurring=preview.is_recurring,
            account_id=account.id,
            external_id=item["external_id"],
        ))
        result.imported_count += 1

    if progress:
        progress.phase = "saving"
    for account, raw_txs, balance in fetched:
        # Le solde communiqué par la banque fait foi
        if balance is not None:
            account.balance = balance
        account.last_synced_at = now
        result.accounts_updated += 1

    conn.last_sync_at = now
    conn.last_error = None
    db.flush()
    _sync_budget_balance(db)
    db.commit()
    return result


async def _background_bank_sync(connection_id: int, progress: Optional[BankSyncProgress] = None) -> None:
    if progress is None:
        progress = BankSyncProgress(connection_id=connection_id, started_at=datetime.now(timezone.utc))
        _bank_sync_progress[connection_id] = progress
    db = SessionLocal()
    try:
        conn = db.query(models.BankConnection).filter(models.BankConnection.id == connection_id).first()
        if not conn:
            progress.status = "error"
            progress.error = "Connexion bancaire introuvable."
            return
        try:
            progress.result = await _sync_bank_connection(db, conn, progress)
            progress.status = "done"
        except Exception as e:
            db.rollback()
            conn.last_error = str(e)[:300]
            db.commit()
            progress.status = "error"
            progress.error = str(e)[:300] if isinstance(e, (BankProviderError, httpx.HTTPError)) else (
                "Erreur inattendue pendant la synchronisation."
            )
    finally:
        progress.phase = "finished"
        progress.finished_at = datetime.now(timezone.utc)
        db.close()


@app.post("/bank/connections/{connection_id}/sync/start", response_model=BankSyncProgress)
async def start_bank_sync(
    connection_id: int, background_tasks: BackgroundTasks, db: Session = Depends(get_db)
):
    """Lance la synchronisation en arrière-plan ; l'avancement se lit sur /bank/sync/progress."""
    conn = _get_connection(db, connection_id)
    current = _bank_sync_progress.get(conn.id)
    if current and current.status == "running":
        return current
    if conn.status != "active":
        raise HTTPException(
            status_code=400,
            detail="Consentement bancaire expiré : reconnectez la banque."
            if conn.status == "expired"
            else "Cette connexion bancaire n'est pas active.",
        )
    progress = BankSyncProgress(connection_id=conn.id, started_at=datetime.now(timezone.utc))
    _bank_sync_progress[conn.id] = progress
    background_tasks.add_task(_background_bank_sync, conn.id, progress)
    return progress


@app.get("/bank/sync/progress", response_model=List[BankSyncProgress])
def get_bank_sync_progress():
    return list(_bank_sync_progress.values())


@app.post("/bank/connections/{connection_id}/sync", response_model=BankSyncResult)
async def sync_bank_connection(connection_id: int, db: Session = Depends(get_db)):
    conn = _get_connection(db, connection_id)
    try:
        return await _sync_bank_connection(db, conn)
    except (BankProviderError, httpx.HTTPError) as e:
        conn.last_error = str(e)[:300]
        db.commit()
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/bank/sync-all", response_model=List[BankSyncResult])
async def sync_all_bank_connections(db: Session = Depends(get_db)):
    results: List[BankSyncResult] = []
    for conn in db.query(models.BankConnection).filter(models.BankConnection.status == "active").all():
        try:
            results.append(await _sync_bank_connection(db, conn))
        except (BankProviderError, httpx.HTTPError) as e:
            conn.last_error = str(e)[:300]
            db.commit()
            results.append(BankSyncResult(connection_id=conn.id, error=str(e)))
    return results


@app.delete("/bank/connections/{connection_id}")
async def delete_bank_connection(connection_id: int, db: Session = Depends(get_db)):
    conn = _get_connection(db, connection_id)
    if conn.session_id and conn.status == "active":
        try:
            await _make_bank_client(_get_or_create_settings(db)).delete_session(conn.session_id)
        except Exception:
            pass  # révocation côté banque best-effort : le consentement expirera de toute façon
    # Les comptes et leur historique sont conservés, simplement déliés de la banque
    db.query(models.Account).filter(models.Account.bank_connection_id == conn.id).update(
        {models.Account.bank_connection_id: None}
    )
    conn.status = "revoked"
    conn.session_id = None
    conn.state = None
    db.commit()
    return {"status": "revoked", "id": connection_id}


@app.post("/accounts/{source_id}/merge-into/{target_id}", response_model=AccountRead)
def merge_accounts(source_id: int, target_id: int, db: Session = Depends(get_db)):
    """
    Fusionne un compte (typiquement créé par la synchronisation bancaire) dans un compte existant :
    transactions, virements et lien bancaire sont transférés, puis le compte source est supprimé.
    """
    if source_id == target_id:
        raise HTTPException(status_code=400, detail="Choisissez deux comptes différents.")
    source = _resolve_account(db, source_id, for_write=False)
    target = _resolve_account(db, target_id)
    if source.is_primary:
        raise HTTPException(status_code=400, detail="Le compte principal ne peut pas être fusionné dans un autre.")
    if source.external_id and target.external_id:
        raise HTTPException(status_code=400, detail="Les deux comptes sont déjà reliés à une banque.")

    db.query(models.Transaction).filter(models.Transaction.account_id == source.id).update(
        {models.Transaction.account_id: target.id}
    )
    db.query(models.AccountTransfer).filter(models.AccountTransfer.from_account_id == source.id).update(
        {models.AccountTransfer.from_account_id: target.id}
    )
    db.query(models.AccountTransfer).filter(models.AccountTransfer.to_account_id == source.id).update(
        {models.AccountTransfer.to_account_id: target.id}
    )
    # Virements devenus internes à un même compte : sans effet, on les supprime
    db.query(models.AccountTransfer).filter(
        models.AccountTransfer.from_account_id == models.AccountTransfer.to_account_id
    ).delete(synchronize_session=False)
    if source.external_id:
        target.external_id, source.external_id = source.external_id, None
        target.bank_connection_id = source.bank_connection_id
        target.last_synced_at = source.last_synced_at
        target.balance = source.balance  # le solde bancaire fait foi
        if not target.institution:
            target.institution = source.institution
    db.flush()
    db.delete(source)
    db.flush()
    _sync_budget_balance(db)
    db.commit()
    db.refresh(target)
    return _account_read(db, target)


# ============================================================================
# FOURNISSEUR IA (OLLAMA LOCAL OU CLOUD COMPATIBLE OPENAI)
# ============================================================================

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _apply_ai_config(row: models.BudgetSettings) -> None:
    llm_service.configure(
        provider=row.ai_provider or "ollama",
        api_base_url=row.ai_api_base_url,
        api_key=row.ai_api_key,
        text_model=row.ai_text_model,
        vision_model=row.ai_vision_model,
    )


def _validate_api_base_url(url: str) -> str:
    url = url.strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise HTTPException(status_code=422, detail="URL d'API invalide (ex. https://api.exemple.com/v1).")
    # La clé API ne doit jamais transiter en clair vers un serveur distant
    if parsed.scheme == "http" and parsed.hostname not in LOCAL_HOSTS:
        raise HTTPException(status_code=422, detail="HTTPS obligatoire pour un fournisseur IA distant.")
    return url


def _ai_config_response(row: models.BudgetSettings) -> AIConfigRead:
    key = row.ai_api_key or ""
    presets = [
        AIProviderPreset(
            id="ollama",
            label="Ollama (local, 100 % privé)",
            base_url="http://localhost:11434",
            text_model=row.preferred_llm_model,
            vision_model=row.preferred_vision_model,
            is_local=True,
        )
    ] + [
        AIProviderPreset(
            id=pid,
            label=p["label"],
            base_url=p["base_url"],
            text_model=p["text_model"],
            vision_model=p["vision_model"],
            is_local=False,
        )
        for pid, p in CLOUD_PROVIDER_PRESETS.items()
    ]
    return AIConfigRead(
        provider=row.ai_provider or "ollama",
        api_base_url=row.ai_api_base_url,
        text_model=row.ai_text_model,
        vision_model=row.ai_vision_model,
        has_api_key=bool(key),
        api_key_hint=f"…{key[-4:]}" if len(key) >= 8 else None,
        presets=presets,
    )


@app.get("/ai/config", response_model=AIConfigRead)
def get_ai_config(db: Session = Depends(get_db)):
    return _ai_config_response(_get_or_create_settings(db))


@app.put("/ai/config", response_model=AIConfigRead)
def update_ai_config(payload: AIConfigUpdate, db: Session = Depends(get_db)):
    row = _get_or_create_settings(db)
    row.ai_provider = payload.provider
    if payload.provider == "custom":
        if not (payload.api_base_url or "").strip():
            raise HTTPException(status_code=422, detail="URL d'API requise pour un fournisseur personnalisé.")
        row.ai_api_base_url = _validate_api_base_url(payload.api_base_url)
    else:
        row.ai_api_base_url = None  # URL officielle du preset
    row.ai_text_model = (payload.text_model or "").strip() or None
    row.ai_vision_model = (payload.vision_model or "").strip() or None
    if payload.api_key is not None:
        row.ai_api_key = payload.api_key.strip() or None
    db.commit()
    db.refresh(row)
    _apply_ai_config(row)
    return _ai_config_response(row)


@app.get("/ai/models", response_model=List[str])
async def list_ai_models():
    try:
        return await llm_service.list_available_models()
    except LLMProviderError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Fournisseur IA injoignable : {type(e).__name__}")


@app.post("/ai/test", response_model=AITestResponse)
async def test_ai_provider():
    try:
        result = await llm_service.test_connection()
        return AITestResponse(
            ok=True,
            provider=result["provider"],
            model=result["model"],
            detail=f"Connexion réussie avec le modèle {result['model']}.",
        )
    except LLMProviderError as e:
        detail = str(e)
    except Exception as e:
        detail = f"Fournisseur IA injoignable ou réponse invalide ({type(e).__name__})."
    return AITestResponse(
        ok=False,
        provider=llm_service.provider,
        model=llm_service.cloud_text_model if llm_service.is_cloud else llm_service.model,
        detail=detail,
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
    if new_total is None:
        # Plus aucune charge : le budget ne doit plus rien déduire (et non garder l'ancien total)
        settings_row = _get_or_create_settings(db)
        settings_row.fixed_bills = 0.0
        db.commit()
        new_total = 0.0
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
    target_account = _resolve_account(db, payload.account_id)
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
            account_id=target_account.id,
        )

        db.add(new_db_transaction)
        _apply_balance_delta(db, target_account, -amount_val)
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
    target_account = _resolve_account(db, payload.account_id)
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
            account_id=target_account.id,
        )
        db.add(db_tx)
        saved_txs.append(db_tx)
        total_deducted += amt

    if saved_txs:
        _apply_balance_delta(db, target_account, -total_deducted)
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
    account_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
):
    settings_row = _get_or_create_settings(db)
    target_account = _resolve_account(db, account_id)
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
        account_id=target_account.id,
    )

    if saved_txs:
        total_deducted = sum(float(tx.amount) for tx in saved_txs)
        _apply_balance_delta(db, target_account, -total_deducted)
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
    account_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
):
    query = db.query(models.Transaction)
    if account_id is not None:
        primary = _ensure_primary_account(db)
        if account_id == primary.id:
            query = query.filter(
                (models.Transaction.account_id == account_id) | models.Transaction.account_id.is_(None)
            )
        else:
            query = query.filter(models.Transaction.account_id == account_id)
    if year is not None:
        query = query.filter(extract("year", models.Transaction.date) == year)
    if month is not None:
        query = query.filter(extract("month", models.Transaction.date) == month)
    return query.order_by(models.Transaction.date.desc(), models.Transaction.id.desc()).all()


@app.put("/transactions/{tx_id}/budget-scope", response_model=TransactionRead)
def set_transaction_budget_scope(
    tx_id: int,
    payload: TransactionBudgetScopeRequest,
    db: Session = Depends(get_db),
):
    """
    Change le cycle budgétaire auquel une opération est rattachée, sans la supprimer ni
    modifier sa date réelle ou le solde du compte :
    - normal : compte dans le cycle de sa date ;
    - excluded : hors budget (compte dans aucun cycle) ;
    - previous_cycle / next_cycle : compte dans le cycle de paie précédent / suivant.
    """
    tx = db.query(models.Transaction).filter(models.Transaction.id == tx_id).first()
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction introuvable")

    tx.exclude_from_budget = payload.mode == "excluded"
    if payload.mode in ("previous_cycle", "next_cycle"):
        payday = _get_or_create_settings(db).payday_day
        cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(tx.date, payday)
        # Un jour du cycle voisin : le dernier du précédent, ou le premier du suivant
        tx.budget_date = (
            cycle_start - timedelta(days=1) if payload.mode == "previous_cycle" else cycle_end + timedelta(days=1)
        )
    else:
        tx.budget_date = None
    db.commit()
    db.refresh(tx)
    return tx


@app.patch("/transactions/{tx_id}", response_model=TransactionRead)
def update_transaction(
    tx_id: int,
    payload: TransactionUpdate,
    db: Session = Depends(get_db),
):
    tx = db.query(models.Transaction).filter(models.Transaction.id == tx_id).first()
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction introuvable")

    current_account = _resolve_account(db, tx.account_id, for_write=False)

    if payload.clean_merchant is not None:
        tx.clean_merchant = payload.clean_merchant.strip()
    if payload.amount is not None:
        old_amt = float(tx.amount)
        new_amt = round(abs(float(payload.amount)), 2)
        tx.amount = new_amt
        _apply_balance_delta(db, current_account, old_amt - new_amt)
    if payload.account_id is not None and payload.account_id != current_account.id:
        # Déplacement de l'opération : rembourse l'ancien compte, débite le nouveau
        new_account = _resolve_account(db, payload.account_id)
        _apply_balance_delta(db, current_account, float(tx.amount))
        _apply_balance_delta(db, new_account, -float(tx.amount))
        tx.account_id = new_account.id
    elif tx.account_id is None:
        tx.account_id = current_account.id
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
    account = _resolve_account(db, tx.account_id, for_write=False)
    _apply_balance_delta(db, account, float(tx.amount))
    db.delete(tx)
    db.commit()
    return {
        "status": "deleted",
        "id": tx_id,
        "new_bank_balance": settings_row.current_bank_balance,
    }
