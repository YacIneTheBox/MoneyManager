"""Tests d'isolation multi-profils (une base SQLite/SQLCipher indépendante par profil)."""
from fastapi.testclient import TestClient
import pytest

from app import database
from app.database import ProfileDatabaseManager
from app.main import app
from app.services.auth_service import vault_rate_limiter, vault_sessions


@pytest.fixture
def profile_client(tmp_path, monkeypatch):
    """TestClient branché sur un ProfileDatabaseManager 100 % isolé dans tmp_path."""
    monkeypatch.setenv("AURA_DB_KEY", "a" * 64)
    pm = ProfileDatabaseManager(tmp_path)
    monkeypatch.setattr(database, "profile_manager", pm)

    app.dependency_overrides.clear()
    vault_rate_limiter.reset()
    vault_sessions.revoke_all()

    try:
        with TestClient(app) as tc:
            yield tc, pm, tmp_path
    finally:
        pm.dispose_all()
        vault_rate_limiter.reset()
        vault_sessions.revoke_all()


def test_default_profile_exists_and_uses_budget_db(profile_client):
    client, pm, data_dir = profile_client
    res = client.get("/profiles")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["active_profile_id"] == "default"
    assert len(body["profiles"]) == 1
    p0 = body["profiles"][0]
    assert p0["id"] == "default"
    assert p0["name"] == "Profil 1"
    assert p0["is_default"] is True
    assert p0["is_active"] is True
    assert pm.get_db_path("default") == (data_dir / "budget.db").resolve()
    assert not (data_dir / "profiles.json").exists()


def test_profiles_are_completely_isolated(profile_client):
    client, pm, data_dir = profile_client

    # Données dans Profil 1
    client.put(
        "/settings",
        json={
            "current_bank_balance": 1200.0,
            "monthly_income": 2500.0,
            "fixed_bills": 600.0,
            "payday_day": 1,
        },
    )
    client.post(
        "/transactions/ingest/confirm",
        json={
            "items": [
                {
                    "date": "2026-12-02",
                    "raw_text": "CARREFOUR P1",
                    "clean_merchant": "Carrefour P1",
                    "amount": 55.0,
                    "category": "Groceries",
                    "is_recurring": False,
                }
            ]
        },
    )
    client.post("/fixed-bills", json={"name": "Loyer Perso", "amount": 600.0, "category": "Utilities"})

    # Création d'un second profil totalement indépendant ("Profil Pro")
    created = client.post("/profiles", json={"name": "Profil Pro", "activate": True})
    assert created.status_code == 200, created.text
    c_body = created.json()
    pro_id = c_body["active_profile_id"]
    assert pro_id != "default"
    assert len(c_body["profiles"]) == 2
    assert (data_dir / "profiles" / f"{pro_id}.db").exists()

    # Le nouveau profil est vierge : zéro fuite depuis Profil 1
    assert client.get("/transactions").json() == []
    assert client.get("/fixed-bills").json() == []

    # Ajout de données uniquement dans Profil Pro
    client.put(
        "/settings",
        json={
            "current_bank_balance": 9000.0,
            "monthly_income": 4800.0,
            "fixed_bills": 150.0,
            "payday_day": 5,
        },
    )
    client.post(
        "/transactions/ingest/confirm",
        json={
            "items": [
                {
                    "date": "2026-12-05",
                    "raw_text": "CLOUD HOSTING PRO",
                    "clean_merchant": "Scaleway Pro",
                    "amount": 120.0,
                    "category": "Subscriptions",
                    "is_recurring": False,
                }
            ]
        },
    )
    client.post("/fixed-bills", json={"name": "Assurance RC Pro", "amount": 150.0, "category": "Utilities"})

    # Vérification par en-tête X-Profile-Id sans même changer le profil actif global
    p1_txs = client.get("/transactions", headers={"X-Profile-Id": "default"}).json()
    pro_txs = client.get("/transactions", headers={"X-Profile-Id": pro_id}).json()
    assert [t["clean_merchant"] for t in p1_txs] == ["Carrefour P1"]
    assert [t["clean_merchant"] for t in pro_txs] == ["Scaleway Pro"]

    p1_bills = client.get("/fixed-bills", headers={"X-Profile-Id": "default"}).json()
    pro_bills = client.get("/fixed-bills", headers={"X-Profile-Id": pro_id}).json()
    assert [b["name"] for b in p1_bills] == ["Loyer Perso"]
    assert [b["name"] for b in pro_bills] == ["Assurance RC Pro"]

    # Bascule explicite vers Profil 1
    act = client.post("/profiles/default/activate")
    assert act.status_code == 200
    assert act.json()["active_profile_id"] == "default"
    assert [t["clean_merchant"] for t in client.get("/transactions").json()] == ["Carrefour P1"]
    assert client.get("/settings").json()["monthly_income"] == 2500.0


def test_rename_and_delete_profiles(profile_client):
    client, _, data_dir = profile_client

    # Renommer Profil 1 fonctionne et persiste
    r1 = client.patch("/profiles/default", json={"name": "Perso"})
    assert r1.status_code == 200
    assert r1.json()["name"] == "Perso"

    # Impossible de supprimer le profil principal
    del_default = client.delete("/profiles/default")
    assert del_default.status_code == 400

    # Créer, renommer puis supprimer un profil secondaire
    created = client.post("/profiles", json={"name": "Colocation", "activate": True}).json()
    coloc_id = created["active_profile_id"]
    db_file = data_dir / "profiles" / f"{coloc_id}.db"
    assert db_file.exists()

    r2 = client.patch(f"/profiles/{coloc_id}", json={"name": "Coloc 2026"})
    assert r2.status_code == 200
    assert r2.json()["name"] == "Coloc 2026"

    deleted = client.delete(f"/profiles/{coloc_id}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted_id"] == coloc_id
    assert deleted.json()["active_profile_id"] == "default"
    assert not db_file.exists()

    listed = client.get("/profiles").json()
    assert listed["active_profile_id"] == "default"
    assert len(listed["profiles"]) == 1
    assert listed["profiles"][0]["name"] == "Perso"


def test_vault_sessions_are_scoped_per_profile(profile_client):
    client, _, _ = profile_client

    # Créer un second profil sans verrou
    created = client.post("/profiles", json={"name": "Second", "activate": False}).json()
    second_id = next(p["id"] for p in created["profiles"] if p["id"] != "default")

    # Verrouiller Profil 1 avec un mot de passe
    setup = client.post("/auth/setup", json={"password": "secret-p1"}, headers={"X-Profile-Id": "default"})
    assert setup.status_code == 200
    client.post("/auth/lock", headers={"X-Profile-Id": "default", "Authorization": f"Bearer {setup.json()['token']}"})

    # Profil 1 est verrouillé, mais la liste des profils et la bascule restent accessibles
    assert client.get("/transactions", headers={"X-Profile-Id": "default"}).status_code == 401
    assert client.get("/profiles", headers={"X-Profile-Id": "default"}).status_code == 200
    act = client.post(f"/profiles/{second_id}/activate", headers={"X-Profile-Id": "default"})
    assert act.status_code == 200
    assert act.json()["active_profile_id"] == second_id

    # Le profil Second est accessible sans mot de passe
    assert client.get("/transactions", headers={"X-Profile-Id": second_id}).status_code == 200

    # Un jeton émis pour Second ne déverrouille PAS Profil 1
    second_tok = client.post(
        "/auth/setup", json={"password": "secret-p2"}, headers={"X-Profile-Id": second_id}
    ).json()["token"]
    assert (
        client.get(
            "/transactions",
            headers={"X-Profile-Id": "default", "Authorization": f"Bearer {second_tok}"},
        ).status_code
        == 401
    )
    assert (
        client.get(
            "/transactions",
            headers={"X-Profile-Id": second_id, "Authorization": f"Bearer {second_tok}"},
        ).status_code
        == 200
    )
