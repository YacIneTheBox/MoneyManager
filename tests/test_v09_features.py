"""Tests des améliorations v0.9 (Sections 1 & 2) :
- Onboarding guidé + Mode Démo en 1 clic + Verrouillage automatique (auto_lock_minutes) ;
- Dépenses partagées & Avances de frais (Split Transaction + Settle Advance) ;
- Plafonds d'enveloppes mensuels par catégorie (Category Budgets) ;
- Bilan récapitulatif de cycle (« Aura Replay / Wrapped ») ;
- Assistant Aura Actionnable (propositions d'actions avec confirmation).
"""
from datetime import date

import pytest

import app.main as main_module


TODAY = date(2026, 11, 20)


@pytest.fixture
def fixed_today(monkeypatch):
    class FixedDate(date):
        @classmethod
        def today(cls):
            return TODAY

    monkeypatch.setattr(main_module, "date", FixedDate)
    return TODAY


def test_onboarding_lifecycle_and_autolock_setting(client):
    # Sur une base vierge, needs_onboarding est True
    st = client.get("/onboarding/status")
    assert st.status_code == 200
    assert st.json()["needs_onboarding"] is True

    # Complétion de l'onboarding en 3 étapes + compte épargne Livret A
    done = client.post(
        "/onboarding/complete",
        json={
            "monthly_income": 2800.0,
            "payday_day": 5,
            "current_bank_balance": 1600.0,
            "savings_target_percent": 20.0,
            "fixed_bills_items": [
                {"name": "Loyer", "amount": 820.0, "category": "Utilities"},
                {"name": "Fibre", "amount": 35.0, "category": "Utilities"},
            ],
            "savings_account_balance": 3500.0,
        },
    )
    assert done.status_code == 200
    body = done.json()
    assert body["onboarding_completed"] is True
    assert body["fixed_bills"] == 855.0
    assert body["current_bank_balance"] == 1600.0

    # Le statut n'exige plus l'onboarding
    st_after = client.get("/onboarding/status").json()
    assert st_after["needs_onboarding"] is False

    # Sauvegarde du délai auto_lock_minutes
    upd = client.put(
        "/settings",
        json={**body, "auto_lock_minutes": 5},
    )
    assert upd.status_code == 200
    assert upd.json()["auto_lock_minutes"] == 5


def test_demo_seed_populates_realistic_workspace(client, fixed_today):
    res = client.post("/onboarding/demo")
    assert res.status_code == 200
    d = res.json()
    assert d["transactions_created"] >= 10
    assert d["fixed_bills_created"] >= 3
    assert d["savings_goals_created"] >= 2
    assert d["category_budgets_created"] >= 3
    assert client.get("/onboarding/status").json()["needs_onboarding"] is False


def test_split_transaction_and_settle_advance_preserves_budget_and_balances(client, fixed_today):
    client.put("/settings", json={"current_bank_balance": 1000.0, "monthly_income": 2400.0, "fixed_bills": 0.0})
    # Addition de restaurant payée pour 4 personnes : 120 € débités
    conf = client.post(
        "/transactions/ingest/confirm",
        json={
            "items": [
                {
                    "date": "2026-11-18",
                    "raw_text": "CB BISTROT DES AMIS 120.00",
                    "clean_merchant": "Bistrot des Amis",
                    "amount": 120.0,
                    "category": "Dining",
                    "is_recurring": False,
                }
            ]
        },
    ).json()
    assert conf["new_bank_balance"] == 880.0
    tx_id = conf["transactions"][0]["id"]

    # Découpage : ma part = 30 €, avance aux amis = 90 €
    sp = client.post(
        f"/transactions/{tx_id}/split",
        json={"my_share": 30.0, "person_or_note": "Lucas & Emma"},
    )
    assert sp.status_code == 200
    sp_data = sp.json()
    assert sp_data["advanced_amount"] == 90.0
    assert sp_data["personal_transaction"]["amount"] == 30.0
    assert sp_data["advance_transaction"]["exclude_from_budget"] is True
    adv_id = sp_data["advance_transaction"]["id"]

    # Le solde bancaire reste 880 € (120 € sont bien sortis), mais le budget ne compte que 30 € !
    assert client.get("/settings").json()["current_bank_balance"] == 880.0
    calc = client.post(
        "/budget/sync-calendar",
        json={
            "monthly_income": 2400.0,
            "savings_target_percent": 10.0,
            "fixed_bills": 0.0,
            "days_in_month": 30,
            "current_day": 20,
            "payday_day": 1,
        },
    ).json()
    assert calc["recalculated_budget"]["database_spent_total"] == 30.0

    # Le radar remonte bien l'avance en attente de 90 €
    ins = client.get("/budget/insights").json()
    assert ins["pending_advances_total"] == 90.0
    assert any(a["id"] == adv_id for a in ins["pending_advances"])

    # Les amis remboursent les 90 € : le solde remonte à 970 € (1000 - 30) et l'avance disparaît du radar !
    settled = client.post(f"/transactions/{adv_id}/settle-advance")
    assert settled.status_code == 200
    assert settled.json()["new_bank_balance"] == 970.0
    assert client.get("/budget/insights").json()["pending_advances_total"] == 0.0


def test_category_budgets_ceilings_and_status(client, fixed_today):
    client.put("/settings", json={"current_bank_balance": 1500.0, "monthly_income": 2500.0, "fixed_bills": 0.0})
    client.post(
        "/transactions/ingest/confirm",
        json={
            "items": [
                {"date": "2026-11-10", "raw_text": "Resto 1", "clean_merchant": "Resto 1", "amount": 130.0, "category": "Dining", "is_recurring": False},
                {"date": "2026-11-12", "raw_text": "Courses 1", "clean_merchant": "Carrefour", "amount": 90.0, "category": "Groceries", "is_recurring": False},
            ]
        },
    )

    # Plafond Restos à 120 € -> overrun (130 / 120)
    r_din = client.put("/category-budgets", json={"category": "Dining", "monthly_limit": 120.0})
    assert r_din.status_code == 200
    assert r_din.json()["status"] == "overrun"
    assert r_din.json()["spent_this_cycle"] == 130.0

    # Plafond Courses à 300 € -> ok (90 / 300 = 30%)
    r_gro = client.put("/category-budgets", json={"category": "Groceries", "monthly_limit": 300.0})
    assert r_gro.status_code == 200
    assert r_gro.json()["status"] == "ok"
    assert r_gro.json()["remaining"] == 210.0

    listed = client.get("/category-budgets").json()
    assert len(listed) == 2

    del_res = client.delete("/category-budgets/Groceries")
    assert del_res.status_code == 200
    assert len(client.get("/category-budgets").json()) == 1


def test_cycle_recap_aura_replay(client, fixed_today):
    client.put(
        "/settings",
        json={
            "current_bank_balance": 1800.0,
            "monthly_income": 2500.0,
            "savings_target_percent": 15.0,
            "fixed_bills": 700.0,
            "payday_day": 1,
        },
    )
    client.post(
        "/transactions/ingest/confirm",
        json={
            "items": [
                {"date": "2026-10-12", "raw_text": "Carrefour oct", "clean_merchant": "Carrefour", "amount": 220.0, "category": "Groceries", "is_recurring": False},
                {"date": "2026-11-05", "raw_text": "Carrefour nov", "clean_merchant": "Carrefour", "amount": 140.40, "category": "Groceries", "is_recurring": False},
                {"date": "2026-11-11", "raw_text": "Fnac", "clean_merchant": "Fnac", "amount": 59.60, "category": "Shopping", "is_recurring": False},
            ]
        },
    )

    recap = client.get("/budget/cycle-recap?offset=0")
    assert recap.status_code == 200
    body = recap.json()
    assert body["total_spent"] == 200.0
    assert body["transaction_count"] == 2
    assert body["net_savings_achieved"] == 1600.0  # 2500 - 700 - 200
    assert body["vs_previous_percent"] < 0
    assert 15 <= body["regularity_score"] <= 100
    assert body["top_merchants"][0]["label"] == "Carrefour"

    prev_recap = client.get("/budget/cycle-recap?offset=-1").json()
    assert prev_recap["is_complete"] is True
    assert prev_recap["total_spent"] == 220.0


def test_actionable_assistant_proposals(client, fixed_today):
    # 1. Créer une tirelire
    a_goal = client.post(
        "/assistant/ask", json={"question": "Crée une tirelire Vacances de 1 200 €"}
    ).json()
    assert a_goal["intent"] == "action_proposal"
    assert a_goal["proposed_action"]["kind"] == "add_savings_goal"
    assert a_goal["proposed_action"]["payload"]["target_amount"] == 1200.0

    # 2. Ajouter une charge fixe
    a_bill = client.post(
        "/assistant/ask", json={"question": "Ajoute Spotify à 12,99 € dans mes charges fixes"}
    ).json()
    assert a_bill["intent"] == "action_proposal"
    assert a_bill["proposed_action"]["kind"] == "add_fixed_bill"
    assert a_bill["proposed_action"]["payload"]["amount"] == 12.99

    # 3. Ajouter une sortie au calendrier
    a_ev = client.post(
        "/assistant/ask", json={"question": "Ajoute un resto samedi à 40 € au calendrier"}
    ).json()
    assert a_ev["intent"] == "action_proposal"
    assert a_ev["proposed_action"]["kind"] == "add_calendar_event"
    assert a_ev["proposed_action"]["payload"]["estimated_cost"] == 40.0

    # 4. Un achat simulé propose aussi un bouton d'enregistrement direct
    a_buy = client.post(
        "/assistant/ask", json={"question": "Est-ce que je peux m'acheter une veste à 90 € ?"}
    ).json()
    assert a_buy["intent"] == "purchase"
    assert a_buy["proposed_action"]["kind"] == "add_expense"
