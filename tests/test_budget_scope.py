"""Opérations exclues du budget ou rattachées à un autre cycle (sans être supprimées)."""
from datetime import date

import pytest

from app.services.calculator import BudgetEngine

NOV_START, NOV_END = date(2026, 11, 1), date(2026, 11, 30)
OCT_START, OCT_END = date(2026, 10, 1), date(2026, 10, 31)
DEC_START, DEC_END = date(2026, 12, 1), date(2026, 12, 31)


@pytest.fixture
def setup(client):
    """Paie le 1er du mois, solde 1000 €, une dépense de 120 € le 3 novembre."""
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
    res = client.post(
        "/transactions/ingest/confirm",
        json={
            "items": [
                {
                    "date": "2026-11-03",
                    "raw_text": "FNAC TELEVISEUR",
                    "clean_merchant": "Fnac",
                    "amount": 120.0,
                    "category": "Shopping",
                    "is_recurring": False,
                }
            ]
        },
    )
    assert res.status_code == 200, res.text
    tx_id = res.json()["transactions"][0]["id"]
    return tx_id


def _spent(db, start, end):
    return BudgetEngine.get_cycle_spent_liquid(db, start, end)


def _balance(client):
    return client.get("/settings").json()["current_bank_balance"]


def _set_scope(client, tx_id, mode):
    return client.put(f"/transactions/{tx_id}/budget-scope", json={"mode": mode})


def test_new_transaction_counts_normally(client, db_session, setup):
    tx = next(t for t in client.get("/transactions").json() if t["id"] == setup)
    assert tx["exclude_from_budget"] is False
    assert tx["budget_date"] is None
    assert _spent(db_session, NOV_START, NOV_END) == 120.0


def test_excluded_transaction_is_kept_but_not_counted(client, db_session, setup):
    balance_before = _balance(client)
    res = _set_scope(client, setup, "excluded")
    assert res.status_code == 200, res.text
    assert res.json()["exclude_from_budget"] is True

    assert _spent(db_session, NOV_START, NOV_END) == 0.0
    assert _spent(db_session, OCT_START, OCT_END) == 0.0
    # Toujours dans l'historique, avec sa vraie date, et le solde ne bouge pas
    tx = next(t for t in client.get("/transactions").json() if t["id"] == setup)
    assert tx["date"] == "2026-11-03"
    assert _balance(client) == balance_before


def test_previous_cycle_moves_spending_to_last_cycle(client, db_session, setup):
    res = _set_scope(client, setup, "previous_cycle")
    assert res.status_code == 200, res.text
    assert res.json()["budget_date"] == "2026-10-31"  # dernier jour du cycle précédent
    assert res.json()["date"] == "2026-11-03"  # la vraie date est conservée

    assert _spent(db_session, NOV_START, NOV_END) == 0.0
    assert _spent(db_session, OCT_START, OCT_END) == 120.0


def test_next_cycle_moves_spending_to_following_cycle(client, db_session, setup):
    res = _set_scope(client, setup, "next_cycle")
    assert res.status_code == 200, res.text
    assert res.json()["budget_date"] == "2026-12-01"

    assert _spent(db_session, NOV_START, NOV_END) == 0.0
    assert _spent(db_session, DEC_START, DEC_END) == 120.0


def test_cycle_follows_payday_day(client, db_session, setup):
    # Paie le 27 : le 3 novembre appartient au cycle 27 oct. → 26 nov.
    settings = client.get("/settings").json()
    client.put("/settings", json={**settings, "payday_day": 27})
    res = _set_scope(client, setup, "previous_cycle")
    assert res.json()["budget_date"] == "2026-10-26"
    assert _spent(db_session, date(2026, 9, 27), date(2026, 10, 26)) == 120.0


def test_normal_mode_restores_default(client, db_session, setup):
    _set_scope(client, setup, "excluded")
    _set_scope(client, setup, "previous_cycle")
    res = _set_scope(client, setup, "normal")
    assert res.json()["exclude_from_budget"] is False
    assert res.json()["budget_date"] is None
    assert _spent(db_session, NOV_START, NOV_END) == 120.0


def test_switching_from_excluded_to_shifted_counts_again(client, db_session, setup):
    _set_scope(client, setup, "excluded")
    res = _set_scope(client, setup, "previous_cycle")
    assert res.json()["exclude_from_budget"] is False
    assert _spent(db_session, OCT_START, OCT_END) == 120.0


def test_invalid_mode_and_unknown_transaction(client, setup):
    assert _set_scope(client, setup, "someday").status_code == 422
    assert _set_scope(client, 999999, "excluded").status_code == 404


def test_excluded_spending_ignored_by_burn_rate(client, db_session, setup):
    _set_scope(client, setup, "excluded")
    stats = BudgetEngine.get_daily_burn_rate_stats(db_session, date(2026, 11, 15), payday_day=1)
    assert stats["raw_mean_daily_spend"] == 0.0
