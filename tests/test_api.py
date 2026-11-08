def test_api_settings_and_health(client):
    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"

    r_set = client.get("/settings")
    assert r_set.status_code == 200
    assert "current_bank_balance" in r_set.json()

    # Vérification de la livraison du frontend SPA
    r_root = client.get("/")
    assert r_root.status_code == 200
    assert "<div id=\"root\"></div>" in r_root.text or "Aura" in r_root.text


def test_api_savings_goals_and_interactive_calendar(client):
    # 1. Création d'une tirelire
    r_goal = client.post(
        "/savings-goals",
        json={"name": "Vacances Été", "target_amount": 800.0, "current_saved": 200.0},
    )
    assert r_goal.status_code == 200
    goal_data = r_goal.json()
    assert goal_data["remaining_needed"] == 600.0
    assert goal_data["progress_percent"] == 25.0
    assert goal_data["estimated_completion_date"] is not None
    goal_id = goal_data["id"]

    # 2. Ajout d'un événement au calendrier
    r_ev = client.post(
        "/calendar/events",
        json={"title": "Soirée Karting", "date": "2026-11-15", "estimated_cost": 35.0},
    )
    assert r_ev.status_code == 200
    ev_id = r_ev.json()["id"]
    assert r_ev.json()["estimated_cost"] == 35.0

    # 3. Récupération des événements du mois
    r_list = client.get("/calendar/events?year=2026&month=11")
    assert r_list.status_code == 200
    assert any(e["id"] == ev_id for e in r_list.json())

    # Nettoyage
    client.delete(f"/calendar/events/{ev_id}")
    client.delete(f"/savings-goals/{goal_id}")


def test_api_purchase_simulator_and_stress_test(client):
    # 1. Simulateur d'achat ("Puis-je me le permettre ?")
    r_sim = client.post(
        "/budget/purchase-check",
        json={"item_name": "Casque Audio", "amount": 120.0},
    )
    assert r_sim.status_code == 200
    sim_data = r_sim.json()
    assert sim_data["verdict"] in ["comfortable", "tight", "danger"]
    assert sim_data["new_daily_limit"] < sim_data["current_daily_limit"]
    assert round(sim_data["bank_balance_after_purchase"], 2) == round(
        sim_data["current_bank_balance"] - 120.0, 2
    )

    # 2. Stress-Testing Financier (60 jours)
    r_stress = client.post(
        "/budget/stress-test",
        json={
            "scenario_name": "Panne Voiture + Inflation",
            "unexpected_expense": 500.0,
            "fixed_bills_delta": 50.0,
            "income_delta": -100.0,
            "horizon_days": 60,
        },
    )
    assert r_stress.status_code == 200
    stress_data = r_stress.json()
    assert stress_data["stressed_daily_limit"] < stress_data["baseline_daily_limit"]
    assert len(stress_data["timeline"]) > 0
    assert len(stress_data["recommendations"]) > 0


def test_api_confirm_ingest_and_balance_update(client):
    bal_before = client.get("/settings").json()["current_bank_balance"]
    r_conf = client.post(
        "/transactions/ingest/confirm",
        json={
            "source_type": "image",
            "items": [
                {
                    "date": "2026-10-30",
                    "clean_merchant": "Test Boulangerie",
                    "amount": 10.0,
                    "category": "Dining",
                    "is_recurring": False,
                    "raw_text": "Test Boulangerie 10.00 EUR",
                    "is_duplicate": False,
                }
            ],
        },
    )
    assert r_conf.status_code == 200
    conf_data = r_conf.json()
    assert round(conf_data["new_bank_balance"], 2) == round(bal_before - 10.0, 2)

    # Suppression de la transaction restaure le solde
    tx_id = conf_data["transactions"][0]["id"]
    r_del = client.delete(f"/transactions/{tx_id}")
    assert r_del.status_code == 200
    assert round(r_del.json()["new_bank_balance"], 2) == round(bal_before, 2)
