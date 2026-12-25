"""Routeur d'authentification et de protection du coffre-fort local (Aura Vault)."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database import get_db, get_request_profile_id
from app.schemas import (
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
    vault_rate_limiter,
    vault_sessions,
    verify_vault_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _client_key(request: Request) -> str:
    return (request.client.host if request.client and request.client.host else None) or "local"


def _enforce_rate_limit(request: Request) -> str:
    key = _client_key(request)
    retry_after = vault_rate_limiter.check_lockout(key)
    if retry_after is not None:
        raise HTTPException(
            status_code=429,
            detail=f"Trop de tentatives échouées. Coffre-fort temporairement bloqué ({retry_after} s).",
            headers={"Retry-After": str(retry_after)},
        )
    return key


@router.get("/status", response_model=VaultStatusResponse)
def get_vault_status(request: Request, db: Session = Depends(get_db)):
    import app.main as _main

    row = _main._get_or_create_settings(db)
    has_pwd = bool(row.vault_password_hash)
    if not has_pwd:
        return VaultStatusResponse(has_password=False, is_locked=False)
    token = _main._extract_vault_token(request)
    is_unlocked = vault_sessions.validate_token(token, get_request_profile_id(request))
    return VaultStatusResponse(has_password=True, is_locked=not is_unlocked)


@router.post("/setup", response_model=VaultUnlockResponse)
def setup_vault_password(request: Request, payload: VaultSetupRequest, db: Session = Depends(get_db)):
    import app.main as _main

    row = _main._get_or_create_settings(db)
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
    vault_rate_limiter.record_success(_client_key(request))
    token = vault_sessions.create_session(get_request_profile_id(request))
    return VaultUnlockResponse(token=token, expires_in_seconds=SESSION_TTL_SECONDS)


@router.post("/unlock", response_model=VaultUnlockResponse)
def unlock_vault(request: Request, payload: VaultUnlockRequest, db: Session = Depends(get_db)):
    import app.main as _main

    key = _enforce_rate_limit(request)
    pid = get_request_profile_id(request)
    row = _main._get_or_create_settings(db)
    if not row.vault_password_hash or not row.vault_salt:
        vault_rate_limiter.record_success(key)
        token = vault_sessions.create_session(pid)
        return VaultUnlockResponse(token=token, expires_in_seconds=SESSION_TTL_SECONDS)

    if not verify_vault_password(payload.password, row.vault_password_hash, row.vault_salt):
        lockout = vault_rate_limiter.record_failure(key)
        if lockout is not None:
            raise HTTPException(
                status_code=429,
                detail=f"Trop de tentatives échouées. Coffre-fort temporairement bloqué ({lockout} s).",
                headers={"Retry-After": str(lockout)},
            )
        raise HTTPException(
            status_code=401,
            detail="Mot de passe maître ou code PIN incorrect.",
        )

    vault_rate_limiter.record_success(key)
    token = vault_sessions.create_session(pid)
    return VaultUnlockResponse(token=token, expires_in_seconds=SESSION_TTL_SECONDS)


@router.post("/lock")
def lock_vault(request: Request):
    import app.main as _main

    token = _main._extract_vault_token(request)
    if token:
        vault_sessions.revoke_token(token)
    else:
        vault_sessions.revoke_profile(get_request_profile_id(request))
    return {"status": "locked"}


@router.post("/change-password")
def change_vault_password(
    request: Request, payload: VaultChangePasswordRequest, db: Session = Depends(get_db)
):
    import app.main as _main

    key = _enforce_rate_limit(request)
    row = _main._get_or_create_settings(db)
    if not row.vault_password_hash or not row.vault_salt:
        raise HTTPException(status_code=400, detail="Aucun mot de passe maître n'est configuré.")
    if not verify_vault_password(payload.current_password, row.vault_password_hash, row.vault_salt):
        vault_rate_limiter.record_failure(key)
        raise HTTPException(status_code=401, detail="Ancien mot de passe incorrect.")
    vault_rate_limiter.record_success(key)
    new_hash, new_salt = hash_vault_password(payload.new_password)
    row.vault_password_hash = new_hash
    row.vault_salt = new_salt
    db.commit()
    return {"status": "password_updated"}


@router.post("/disable")
def disable_vault_password(
    request: Request, payload: VaultDisableRequest, db: Session = Depends(get_db)
):
    import app.main as _main

    key = _enforce_rate_limit(request)
    row = _main._get_or_create_settings(db)
    if not row.vault_password_hash or not row.vault_salt:
        return {"status": "already_disabled"}
    if not verify_vault_password(payload.current_password, row.vault_password_hash, row.vault_salt):
        vault_rate_limiter.record_failure(key)
        raise HTTPException(status_code=401, detail="Mot de passe actuel incorrect.")
    vault_rate_limiter.record_success(key)
    row.vault_password_hash = None
    row.vault_salt = None
    row.vault_pin_enabled = False
    db.commit()
    vault_sessions.revoke_all()
    return {"status": "disabled"}
