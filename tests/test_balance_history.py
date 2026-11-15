"""Historique du solde du cycle en cours (reconstitué + relevés) et projection jusqu'à la paie."""
from datetime import date, timedelta

import pytest

import app.main as main_module
from app import models

TODAY = date(2026, 11, 15)


@pytest.fixture
def today(monkeypatch):
    class FixedDate(date):
        @classmethod
        def today(cls):
            return TODAY

    monkeypatch.setattr(main_module, "date", FixedDate)
    return TODAY


@pytest.fixture
def setup(client, today):
    client.put(
        "/settings",
        json={
            "monthly_income": 2000,
            "savings_target_percent": 10,
            "fixed_bills": 0,
            "payday_day": 1,
            "rollover_mode": "smooth",
            "round_up_savings_enabled": False,
            "current_bank_balance": 1000,
        },
    )
    items = [
        ("2026-11-03", "Fnac", 100.0),
        ("2026-11-10", "Monoprix", 40.0),
        ("2026-11-15", "Boulangerie", 5.0),
    ]
    client.post(
        "/transactions/ingest/confirm",
        json={
            "items": [
                {"date": d, "raw_text": m, "clean_merchant": m, "amount": a, "category": "Shopping", "is_recurring": False}
                for d, m, a in items
            ]
        },
    )
    # Solde après ces dépenses : 1000 - 145 = 855
    assert client.get("/settings").json()["current_bank_balance"] == 855.0


def _history(client):
    res = client.get("/accounts/balance-history")
    assert res.status_code == 200, res.text
    return res.json()


def test_history_covers_cycle_and_reconstructs_past_balances(client, setup):
    h = _history(client)
    assert h["cycle_start"] == "2026-11-01" and h["cycle_end"] == "2026-11-30"
    by_date = {p["date"]: p for p in h["points"]}
    assert len(h["points"]) == 15  # du 1er au 15 inclus
    # Solde de fin de journée : on remonte le temps en rajoutant les dépenses postérieures
    assert by_date["2026-11-15"]["balance"] == 855.0
    assert by_date["2026-11-14"]["balance"] == 860.0
    assert by_date["2026-11-09"]["balance"] == 900.0
    assert by_date["2026-11-02"]["balance"] == 1000.0
    assert by_date["2026-11-01"]["balance"] == 1000.0


def test_excluded_transactions_still_move_the_balance(client, setup):
    fnac = next(t for t in client.get("/transactions").json() if t["clean_merchant"] == "Fnac")
    client.put(f"/transactions/{fnac['id']}/budget-scope", json={"mode": "excluded"})
    by_date = {p["date"]: p["balance"] for p in _history(client)["points"]}
    # Hors budget ne veut pas dire que l'argent n'est pas sorti du compte
    assert by_date["2026-11-02"] == 1000.0
    assert by_date["2026-11-03"] == 900.0


def test_recorded_snapshot_overrides_reconstruction(client, setup, db_session):
    # Un remboursement de 50 € le 12 (non saisi comme opération) relevé dans l'historique
    db_session.add(models.BalanceSnapshot(date=date(2026, 11, 12), balance=910.0))
    db_session.commit()
    by_date = {p["date"]: p for p in _history(client)["points"]}
    assert by_date["2026-11-12"]["balance"] == 910.0
    assert by_date["2026-11-12"]["recorded"] is True
    assert by_date["2026-11-11"]["balance"] == 910.0  # aucune dépense le 12
    assert by_date["2026-11-09"]["balance"] == 950.0  # + Monoprix du 10
    assert by_date["2026-11-09"]["recorded"] is False


def test_projection_runs_from_today_to_cycle_end(client, setup):
    h = _history(client)
    proj = h["projection"]
    assert proj[0]["date"] == "2026-11-15" and proj[0]["balance"] == 855.0  # raccord au dernier point réel
    assert proj[-1]["date"] == "2026-11-30"
    assert len(proj) == 16
    pace = h["daily_pace"]
    assert pace >= 0
    assert proj[-1]["balance"] == pytest.approx(855.0 - pace * 15, abs=0.05)


def test_history_records_todays_snapshot(client, setup, db_session):
    _history(client)
    snap = db_session.query(models.BalanceSnapshot).filter_by(date=TODAY).one()
    assert snap.balance == 855.0


def test_backdated_entry_invalidates_later_snapshots(client, setup, db_session):
    # Relevé du 12 pris avant qu'on saisisse une dépense oubliée du 10
    db_session.add(models.BalanceSnapshot(date=date(2026, 11, 12), balance=860.0))
    db_session.commit()
    client.post(
        "/transactions/ingest/confirm",
        json={"items": [{"date": "2026-11-10", "raw_text": "Carrefour", "clean_merchant": "Carrefour",
                         "amount": 35.0, "category": "Groceries", "is_recurring": False}]},
    )
    by_date = {p["date"]: p for p in _history(client)["points"]}
    # Le relevé du 12 ne tenait pas compte de cette dépense : il est écarté, la courbe reste continue
    assert by_date["2026-11-12"]["recorded"] is False
    assert by_date["2026-11-12"]["balance"] == 825.0  # 820 aujourd'hui + 5 (boulangerie du 15)
    assert by_date["2026-11-09"]["balance"] == 900.0
