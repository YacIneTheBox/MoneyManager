"""Tests des améliorations v0.8.0 : assistant v2, sécurité anti-bruteforce, backup/export, insights, tags, remboursements & pagination."""
from datetime import date

import pytest

import app.main as main_module
from app import models
from app.services.assistant import validate_ai_query
from app.services.calculator import BudgetEngine, round_money


TODAY = date(2026, 11, 19)


@pytest.fixture
def fixed_today(monkeypatch):
    class FixedDate(date):
        @classmethod
        def today(cls):
            return TODAY

    monkeypatch.setattr(main_module, "date", FixedDate)
    return TODAY


def test_round_money_eliminates_float_drift():
    assert round_money(0.1 + 0.2) == 0.3
    assert round_money(2.675) == 2.68
    assert round_money("19.995") == 20.0


def test_vault_bruteforce_lockout_returns_429(client):
    res = client.post("/auth/setup", json={"password": "SuperSecret2026!"})
    assert res.status_code == 200
    token = res.json()["token"]
    client.post("/auth/lock", headers={"Authorization": f"Bearer {token}"})

    for _ in range(4):
        bad = client.post("/auth/unlock", json={"password": "wrong"})
        assert bad.status_code == 401

    fifth = client.post("/auth/unlock", json={"password": "wrong"})
    assert fifth.status_code == 429
    assert "Retry-After" in fifth.headers

    # Même le bon mot de passe est bloqué tant que le délai court
    blocked = client.post("/auth/unlock", json={"password": "SuperSecret2026!"})
    assert blocked.status_code == 429


def test_assistant_v2_new_intents_and_multiturn(client, fixed_today, monkeypatch):
    async def no_ai(*args, **kwargs):
        raise RuntimeError("Ollama offline")

    monkeypatch.setattr(main_module.llm_service, "_generate_json", no_ai)

    client.put(
        "/settings",
        json={
            "monthly_income": 2500,
            "savings_target_percent": 15,
            "fixed_bills": 0,
            "payday_day": 1,
            "rollover_mode": "smooth",
            "round_up_savings_enabled": False,
            "current_bank_balance": 1500,
        },
    )
    # Charges fixes, tirelire, événement calendrier, compte épargne
    client.post("/fixed-bills", json={"name": "Loyer", "amount": 750, "category": "Utilities"})
    client.post("/fixed-bills", json={"name": "Netflix", "amount": 15.99, "category": "Subscriptions"})
    client.post("/savings-goals", json={"name": "Vacances Japon", "target_amount": 2000, "current_saved": 500})
    client.post("/calendar/events", json={"title": "Anniversaire Paul", "date": "2026-11-25", "estimated_cost": 45})
    client.post("/accounts", json={"name": "Livret A", "type": "livret_a", "balance": 4000, "include_in_budget": False})

    # Dépenses sur octobre et novembre
    client.post(
        "/transactions/ingest/confirm",
        json={
            "items": [
                {"date": "2026-11-10", "raw_text": "Resto #sortie", "clean_merchant": "Le Bistrot", "amount": 40.0, "category": "Dining", "is_recurring": False},
                {"date": "2026-11-12", "raw_text": "Carrefour", "clean_merchant": "Carrefour", "amount": 85.0, "category": "Groceries", "is_recurring": False},
                {"date": "2026-10-15", "raw_text": "Resto oct", "clean_merchant": "Pizzeria", "amount": 25.0, "category": "Dining", "is_recurring": False},
            ]
        },
    )

    # 1. Charges fixes
    r = client.post("/assistant/ask", json={"question": "Quelles sont mes charges fixes ?"}).json()
    assert r["intent"] == "fixed_bills"
    assert r["value"] == pytest.approx(765.99, abs=0.01)

    # 2. Tirelires
    r = client.post("/assistant/ask", json={"question": "Où en sont mes tirelires ?"}).json()
    assert r["intent"] == "savings_goals"
    assert r["value"] == 500.0
    assert any("Vacances Japon" in d for d in r["details"])

    # 3. Calendrier
    r = client.post("/assistant/ask", json={"question": "Qu'est-ce qui est prévu au calendrier ?"}).json()
    assert r["intent"] == "upcoming_events"
    assert r["value"] == 45.0

    # 4. Patrimoine & compte précis
    r = client.post("/assistant/ask", json={"question": "Quel est mon patrimoine total ?"}).json()
    assert r["intent"] == "net_worth"
    assert r["value"] > 5000.0
    r_livret = client.post("/assistant/ask", json={"question": "Combien j'ai sur mon Livret A ?"}).json()
    assert r_livret["intent"] == "net_worth"
    assert r_livret["value"] == 4000.0

    # 5. Répartition par catégorie + matched_transactions
    r_bd = client.post("/assistant/ask", json={"question": "Où part mon argent ce mois-ci ?"}).json()
    assert r_bd["intent"] == "breakdown"
    assert r_bd["value"] == 125.0
    assert len(r_bd["matched_transactions"]) == 2

    # 6. Comparaison avec cycle précédent
    r_cmp = client.post("/assistant/ask", json={"question": "Compare mes dépenses avec le mois dernier"}).json()
    assert r_cmp["intent"] == "comparison"
    assert r_cmp["value"] == 125.0

    # 7. Mémoire multi-tour : "combien en restos ce mois ?" puis "et le mois dernier ?"
    first = client.post("/assistant/ask", json={"question": "Combien en restos ce mois ?"}).json()
    assert first["value"] == 40.0
    assert first["query_context"]["previous_category"] == "Dining"

    followup = client.post(
        "/assistant/ask",
        json={"question": "Et le mois dernier ?", "context": first["query_context"]},
    ).json()
    assert followup["intent"] == "spending"
    assert followup["value"] == 25.0

    # 8. Avertissement explicite si l'IA fallback échoue sur une question inconnue
    unk = client.post("/assistant/ask", json={"question": "Raconte-moi un poème"}).json()
    assert unk["intent"] == "unknown"
    assert unk["ai_warning"] is not None


def test_validate_ai_query_normalizes_french_category():
    q = validate_ai_query(
        {"intent": "spending", "start": "2026-11-01", "end": "2026-11-19", "category": "Courses"},
        today=TODAY,
        cycle_end=date(2026, 11, 30),
    )
    assert q is not None
    assert q.category == "Groceries"


def test_refunds_tags_pagination_and_bulk_actions(client, fixed_today, monkeypatch):
    async def fake_classify(raw_text, ref_date=None, model_override=None):
        from app.schemas import TransactionClassifiedResponse
        from app.services.llm_client import extract_amount_from_text

        amt = extract_amount_from_text(raw_text) or 10.0
        return TransactionClassifiedResponse(
            clean_merchant="Bistrot",
            amount=amt,
            category="Dining",
            is_recurring=False,
        )

    monkeypatch.setattr(main_module.llm_service, "classify_transaction", fake_classify)

    client.put("/settings", json={"current_bank_balance": 1000.0, "monthly_income": 2000.0, "fixed_bills": 0.0})

    # Dépense avec tag #vacances
    r1 = client.post("/transactions/classify", json={"raw_text": "Bistrot 50.00 EUR #vacances"})
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["amount"] == 50.0
    assert d1["tags"] == ["vacances"]
    assert d1["new_bank_balance"] == 950.0

    # Remboursement (+20 €) : recrédite le compte et réduit la dépense nette du cycle
    r2 = client.post("/transactions/classify", json={"raw_text": "+20.00 EUR remboursement ami", "is_refund": True})
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["is_refund"] is True
    assert d2["amount"] == -20.0
    assert d2["new_bank_balance"] == 970.0

    # Filtrage par tag et pagination
    by_tag = client.get("/transactions?tag=vacances").json()
    assert len(by_tag) == 1
    assert by_tag[0]["id"] == d1["id"]

    paged = client.get("/transactions?limit=1&offset=0").json()
    assert len(paged) == 1

    # Actions par lot : ajout de tag + changement de catégorie + suppression
    bulk_tag = client.post(
        "/transactions/bulk",
        json={"transaction_ids": [d1["id"], d2["id"]], "action": "add_tag", "tag": "ete2026"},
    )
    assert bulk_tag.status_code == 200
    assert bulk_tag.json()["affected_count"] == 2

    bulk_cat = client.post(
        "/transactions/bulk",
        json={"transaction_ids": [d1["id"]], "action": "set_category", "category": "Entertainment"},
    )
    assert bulk_cat.status_code == 200
    assert client.get("/transactions?category=Entertainment").json()[0]["id"] == d1["id"]

    bulk_del = client.post(
        "/transactions/bulk",
        json={"transaction_ids": [d1["id"]], "action": "delete"},
    )
    assert bulk_del.status_code == 200
    assert bulk_del.json()["new_bank_balance"] == 1020.0


def test_budget_insights_subscriptions_and_alerts(client, fixed_today):
    client.put("/settings", json={"current_bank_balance": 2000.0, "monthly_income": 2500.0, "fixed_bills": 0.0})
    client.post(
        "/transactions/ingest/confirm",
        json={
            "items": [
                {"date": "2026-09-05", "raw_text": "Spotify 10.99", "clean_merchant": "Spotify", "amount": 10.99, "category": "Subscriptions", "is_recurring": True},
                {"date": "2026-10-05", "raw_text": "Spotify 10.99", "clean_merchant": "Spotify", "amount": 10.99, "category": "Subscriptions", "is_recurring": True},
                {"date": "2026-11-05", "raw_text": "Spotify 12.99", "clean_merchant": "Spotify", "amount": 12.99, "category": "Subscriptions", "is_recurring": True},
                {"date": "2026-10-10", "raw_text": "Resto oct", "clean_merchant": "Resto", "amount": 40.0, "category": "Dining", "is_recurring": False},
                {"date": "2026-11-10", "raw_text": "Resto nov #amis", "clean_merchant": "Resto", "amount": 90.0, "category": "Dining", "is_recurring": False},
            ]
        },
    )

    res = client.get("/budget/insights")
    assert res.status_code == 200
    data = res.json()

    spotify = next((s for s in data["detected_subscriptions"] if s["merchant"] == "Spotify"), None)
    assert spotify is not None
    assert spotify["already_in_fixed_bills"] is False
    assert spotify["price_increase_percent"] is not None and spotify["price_increase_percent"] > 15

    dining_alert = next((a for a in data["category_alerts"] if a["category"] == "Dining"), None)
    assert dining_alert is not None
    assert dining_alert["status"] == "overrun"

    assert any(t["tag"] == "amis" and t["total"] == 90.0 for t in data["tags_summary"])


def test_backup_export_csv_json_and_encrypted_roundtrip(client):
    client.put("/settings", json={"current_bank_balance": 1200.0, "monthly_income": 2400.0, "fixed_bills": 0.0})
    client.post("/fixed-bills", json={"name": "Internet", "amount": 35.0, "category": "Utilities"})
    client.post(
        "/transactions/ingest/confirm",
        json={
            "items": [
                {"date": "2026-11-12", "raw_text": "Carrefour #courses", "clean_merchant": "Carrefour", "amount": 55.5, "category": "Groceries", "is_recurring": False},
            ]
        },
    )

    # Info clé SQLCipher
    key_info = client.get("/backup/key-info")
    assert key_info.status_code == 200
    assert "encryption_enabled" in key_info.json()

    # Export CSV
    csv_res = client.get("/backup/export/csv")
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    assert "Carrefour" in csv_res.text and "courses" in csv_res.text

    # Export JSON
    json_res = client.get("/backup/export/json")
    assert json_res.status_code == 200
    assert len(json_res.json()["transactions"]) == 1

    # Export chiffré AES-256-GCM
    enc_res = client.post("/backup/export/encrypted", json={"password": "BackupSecret2026!"})
    assert enc_res.status_code == 200
    bundle = enc_res.json()
    assert bundle["format"] == "aura-encrypted-backup-v1"
    assert "Carrefour" not in bundle["ciphertext"]

    # Mauvais mot de passe -> 401
    bad_restore = client.post(
        "/backup/restore/encrypted",
        json={"password": "WrongPassword", "bundle": bundle},
    )
    assert bad_restore.status_code == 401

    # Suppression de la transaction puis restauration idempotente
    tx_id = client.get("/transactions").json()[0]["id"]
    client.delete(f"/transactions/{tx_id}")
    assert len(client.get("/transactions").json()) == 0

    ok_restore = client.post(
        "/backup/restore/encrypted",
        json={"password": "BackupSecret2026!", "bundle": bundle},
    )
    assert ok_restore.status_code == 200
    assert ok_restore.json()["restored_transactions"] == 1
    assert len(client.get("/transactions").json()) == 1

    # Deuxième restauration : 0 doublon créé
    second_restore = client.post(
        "/backup/restore/encrypted",
        json={"password": "BackupSecret2026!", "bundle": bundle},
    )
    assert second_restore.status_code == 200
    assert second_restore.json()["restored_transactions"] == 0
