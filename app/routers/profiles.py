"""Routeur de gestion des profils totalement isolés (une base SQLite/SQLCipher par profil)."""
from fastapi import APIRouter, HTTPException

from app import database
from app.schemas import (
    ProfileCreateRequest,
    ProfileDeleteResponse,
    ProfileRead,
    ProfilesListResponse,
    ProfileUpdateRequest,
)
from app.services.auth_service import vault_sessions

router = APIRouter(prefix="/profiles", tags=["profiles"])


def _build_list_response() -> ProfilesListResponse:
    active_id, entries = database.profile_manager.list_profiles()
    profiles = [
        ProfileRead(
            id=e["id"],
            name=e["name"],
            is_default=bool(e.get("is_default", False)),
            is_active=e["id"] == active_id,
            created_at=str(e.get("created_at", "")),
        )
        for e in entries
    ]
    return ProfilesListResponse(active_profile_id=active_id, profiles=profiles)


def _apply_profile_ai_config(profile_id: str) -> None:
    import app.main as _main

    factory = database.profile_manager.get_session_factory(profile_id)
    db = factory()
    try:
        _main._apply_ai_config(_main._get_or_create_settings(db))
    finally:
        db.close()


@router.get("", response_model=ProfilesListResponse)
def list_profiles():
    return _build_list_response()


@router.post("", response_model=ProfilesListResponse)
def create_profile(payload: ProfileCreateRequest):
    try:
        created = database.profile_manager.create_profile(payload.name, activate=payload.activate)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if payload.activate:
        _apply_profile_ai_config(created["id"])
    return _build_list_response()


@router.patch("/{profile_id}", response_model=ProfileRead)
def rename_profile(profile_id: str, payload: ProfileUpdateRequest):
    try:
        updated = database.profile_manager.rename_profile(profile_id, payload.name)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Profil introuvable.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    active_id = database.profile_manager.get_active_profile_id()
    return ProfileRead(
        id=updated["id"],
        name=updated["name"],
        is_default=bool(updated.get("is_default", False)),
        is_active=updated["id"] == active_id,
        created_at=str(updated.get("created_at", "")),
    )


@router.post("/{profile_id}/activate", response_model=ProfilesListResponse)
def activate_profile(profile_id: str):
    try:
        database.profile_manager.activate_profile(profile_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Profil introuvable.") from exc

    _apply_profile_ai_config(profile_id)
    return _build_list_response()


@router.delete("/{profile_id}", response_model=ProfileDeleteResponse)
def delete_profile(profile_id: str):
    try:
        new_active_id = database.profile_manager.delete_profile(profile_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Profil introuvable.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    vault_sessions.revoke_profile(profile_id)
    _apply_profile_ai_config(new_active_id)
    return ProfileDeleteResponse(deleted_id=profile_id, active_profile_id=new_active_id)
