"""Tests des bilans complets consultables à tout moment et de l'exclusion stricte Hors budget."""
from datetime import date

import pytest

import app.main as main_module

TODAY = date(2026, 11, 15)


@pytest.fixture
def fixed_today(monkeypatch):
    class FixedDate(date):
        @classmethod
        def today(cls):
            return TODAY

    monkeypatch.setattr(main_module, "date", FixedDate)
    return TODAY


def test_live_mid_month_bilan_contains_full_details(client, db_session, fixed_today):
    from app import models

    client.put(
        "/settings",
        json={
            "current_bank_balance": 1900.0,
            "monthly_income": 2600.0,
            "savings_target_percent": 20.0,
            "fixed_bills": 0.0,
            "payday_day": 1,
        },
    )
    client.post("/fixed-bills", json={"name": "Loyer", "amount": 750.0, "category": "Utilities"})
    client.post("/fixed-bills", json={"name": "Fibre", "amount": 35.0, "category": "Utilities"})
    client.put("/category-budgets", json={"category": "Groceries", "monthly_limit": 300.0})

    client.post(
        "/transactions/ingest/confirm",
        json={
            "items": [
                # Cycle précédent (octobre)
                {"date": "2026-10-10", "raw_text": "CARREFOUR", "clean_merchant": "Carrefour", "amount": 200.0, "category": "Groceries", "is_recurring": False},
                # Cycle en cours (novembre)
                {"date": "2026-11-02", "raw_text": "CARREFOUR #courses", "clean_merchant": "Carrefour", "amount": 110.0, "category": "Groceries", "is_recurring": False},
                {"date": "2026-11-05", "raw_text": "BISTROT", "clean_merchant": "Le Bistrot", "amount": 40.0, "category": "Dining", "is_recurring": False},
                {"date": "2026-11-10", "raw_text": "PHARMACIE", "clean_merchant": "Pharmacie", "amount": 25.0, "category": "Health", "is_recurring": False},
                {"date": "2026-11-12", "raw_text": "LIBRAIRIE", "clean_merchant": "Librairie", "amount": 15.0, "category": "Entertainment", "is_recurring": False},
            ]
        },
    )
    # Remboursement d'achat (crédit négatif distinct d'un salaire)
    db_session.add(
        models.Transaction(
            date=date(2026, 11, 12),
            raw_text="REMBOURSEMENT LIBRAIRIE",
            clean_merchant="Librairie",
            amount=-10.0,
            category="Entertainment",
            is_recurring=False,
        )
    )
    db_session.commit()

    res = client.get("/budget/cycle-recap?offset=0")
    assert res.status_code == 200, res.text
    b = res.json()

    assert b["is_complete"] is False
    assert b["reference_date"] == "2026-11-15"
    assert b["days_elapsed"] == 15
    assert b["days_total"] == 30
    assert b["days_remaining"] == 15
    assert b["monthly_income"] == 2600.0
    assert b["fixed_bills_total"] == 785.0
    assert [fb["name"] for fb in b["fixed_bills_items"]] == ["Loyer", "Fibre"]
    assert b["target_savings_amount"] == 520.0
    assert b["gross_spent"] == 190.0
    assert b["refunds_received"] == 10.0
    assert b["total_spent"] == 180.0
    assert b["net_savings_achieved"] == 1635.0  # 2600 - 785 - 180
    assert b["average_daily_spent"] == 12.0  # 180 / 15
    assert b["projected_total_spent"] == 360.0  # 180 + 12 * 15
    assert b["projected_net_savings"] == 1455.0  # 2600 - 785 - 360
    assert len(b["daily_spending"]) == 15
    assert b["zero_spend_days"] == 11  # 4 jours avec dépenses (2, 5, 10, 12)
    assert b["biggest_day_date"] == "2026-11-02"
    assert b["biggest_day_spent"] == 110.0

    # Toutes les catégories apparaissent (pas seulement un Top 3)
    cats = {c["category"]: c for c in b["categories_breakdown"]}
    assert {"Groceries", "Dining", "Health", "Entertainment"}.issubset(cats.keys())
    assert cats["Groceries"]["amount"] == 110.0
    assert cats["Groceries"]["monthly_limit"] == 300.0
    assert cats["Groceries"]["previous_cycle_amount"] == 200.0
    assert cats["Groceries"]["vs_previous_percent"] == -45.0
    assert cats["Entertainment"]["gross_amount"] == 15.0
    assert cats["Entertainment"]["refunded_amount"] == 10.0
    assert cats["Entertainment"]["amount"] == 5.0
    assert len(b["transactions"]) == 5


def test_hors_budget_disappears_from_bilan_and_insights(client, fixed_today):
    client.put(
        "/settings",
        json={
            "current_bank_balance": 1500.0,
            "monthly_income": 2000.0,
            "fixed_bills": 0.0,
            "payday_day": 1,
        },
    )
    conf = client.post(
        "/transactions/ingest/confirm",
        json={
            "items": [
                {"date": "2026-10-08", "raw_text": "BASICFIT #sport", "clean_merchant": "BasicFit", "amount": 29.99, "category": "Health", "is_recurring": False},
                {"date": "2026-11-08", "raw_text": "BASICFIT #sport", "clean_merchant": "BasicFit", "amount": 29.99, "category": "Health", "is_recurring": False},
                {"date": "2026-11-09", "raw_text": "ACHAT SPECIAL #voyage", "clean_merchant": "AirFrance", "amount": 400.0, "category": "Transport", "is_recurring": False},
                {"date": "2026-11-10", "raw_text": "COURSES #quotidien", "clean_merchant": "Monoprix", "amount": 50.0, "category": "Groceries", "is_recurring": False},
            ]
        },
    ).json()
    tx_by_name = {t["clean_merchant"]: t["id"] for t in conf["transactions"]}
    airfrance_id = tx_by_name["AirFrance"]
    basicfit_nov_id = [t["id"] for t in conf["transactions"] if t["clean_merchant"] == "BasicFit" and t["date"] == "2026-11-08"][0]

    # Passage en Hors budget : AirFrance et BasicFit nov disparaissent du bilan et des insights
    assert client.put(f"/transactions/{airfrance_id}/budget-scope", json={"mode": "excluded"}).status_code == 200
    assert client.put(f"/transactions/{basicfit_nov_id}/budget-scope", json={"mode": "excluded"}).status_code == 200

    bilan = client.get("/budget/cycle-recap?offset=0").json()
    assert bilan["total_spent"] == 50.0
    assert bilan["transaction_count"] == 1
    assert [t["clean_merchant"] for t in bilan["transactions"]] == ["Monoprix"]
    assert [m["merchant"] for m in bilan["merchants_breakdown"]] == ["Monoprix"]
    assert {c["category"] for c in bilan["categories_breakdown"] if c["amount"] > 0} == {"Groceries"}

    insights = client.get("/budget/insights").json()
    tags = {t["tag"] for t in insights["tags_summary"]}
    assert "voyage" not in tags
    assert "quotidien" in tags
    # BasicFit n'est plus compté sur 2 mois, donc plus détecté comme abonnement mensuel implicite
    subs = {s["merchant"] for s in insights["detected_subscriptions"]}
    assert "BasicFit" not in subs

    # Rétablir AirFrance en mode normal le réintègre immédiatement
    assert client.put(f"/transactions/{airfrance_id}/budget-scope", json={"mode": "normal"}).status_code == 200
    bilan_after = client.get("/budget/cycle-recap?offset=0").json()
    assert bilan_after["total_spent"] == 450.0
    assert any(t["clean_merchant"] == "AirFrance" for t in bilan_after["transactions"])
    assert "voyage" in {t["tag"] for t in client.get("/budget/insights").json()["tags_summary"]}


def test_multi_month_bilan_offsets(client, fixed_today):
    client.put(
        "/settings",
        json={"current_bank_balance": 1000.0, "monthly_income": 2000.0, "fixed_bills": 0.0, "payday_day": 1},
    )
    client.post(
        "/transactions/ingest/confirm",
        json={
            "items": [
                {"date": "2026-05-12", "raw_text": "TRAIN MAI", "clean_merchant": "SNCF Mai", "amount": 85.0, "category": "Transport", "is_recurring": False},
                {"date": "2026-09-20", "raw_text": "RESTO SEPT", "clean_merchant": "Resto Sept", "amount": 60.0, "category": "Dining", "is_recurring": False},
            ]
        },
    )
    # 2026-11 - 6 mois = 2026-05
    b_may = client.get("/budget/cycle-recap?offset=-6")
    assert b_may.status_code == 200
    assert b_may.json()["is_complete"] is True
    assert b_may.json()["cycle_start"] == "2026-05-01"
    assert b_may.json()["total_spent"] == 85.0

    # 2026-11 - 2 mois = 2026-09
    b_sep = client.get("/budget/cycle-recap?offset=-2").json()
    assert b_sep["is_complete"] is True
    assert b_sep["cycle_start"] == "2026-09-01"
    assert b_sep["total_spent"] == 60.0
