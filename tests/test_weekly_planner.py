from datetime import date, timedelta

from sqlalchemy import create_engine, inspect

from alembic import command
from alembic.config import Config
from app import models
from app.database import BASE_DIR, run_database_migrations


def _current_monday() -> date:
    today = date.today()
    return today - timedelta(days=today.weekday())


def test_weekly_budget_crud_and_live_food_tracking(client, db_session):
    r_food = client.post(
        "/weekly/budgets",
        json={"name": "Nourriture hebdo", "category": "FOOD", "weekly_limit": 35.90},
    )
    assert r_food.status_code == 200
    food_id = r_food.json()["id"]

    r_tr = client.post(
        "/weekly/budgets",
        json={"name": "Transports hebdo", "category": "Transport", "weekly_limit": 15.00},
    )
    assert r_tr.status_code == 200

    monday = _current_monday()
    primary = models.Account(name="Courant", type="checking", balance=500.0, include_in_budget=True, is_primary=True)
    db_session.add(primary)
    db_session.flush()

    savings = models.Account(name="Livret A", type="livret_a", balance=1000.0, include_in_budget=False, is_primary=False)
    db_session.add(savings)
    db_session.flush()

    db_session.add_all([
        models.Transaction(date=monday, raw_text="LIDL 18.40", clean_merchant="Lidl", amount=18.40, category="Groceries", account_id=primary.id),
        models.Transaction(date=monday, raw_text="CROUS 1.00", clean_merchant="CROUS", amount=1.00, category="Dining", account_id=primary.id),
        models.Transaction(date=monday, raw_text="VELIB 7.50", clean_merchant="Velib", amount=7.50, category="Transport", account_id=primary.id),
        models.Transaction(date=monday, raw_text="HORS BUDGET 50", clean_merchant="Cadeau", amount=50.00, category="Groceries", account_id=primary.id, exclude_from_budget=True),
        models.Transaction(date=monday, raw_text="RECURRENT 20", clean_merchant="Abonnement", amount=20.00, category="Groceries", account_id=primary.id, is_recurring=True),
        models.Transaction(date=monday, raw_text="VIREMENT SALAIRE", clean_merchant="Salaire", amount=-1300.00, category="Other", account_id=primary.id),
        models.Transaction(date=monday, raw_text="AVOIR CARREFOUR", clean_merchant="Carrefour", amount=-2.40, category="Groceries", account_id=primary.id),
        models.Transaction(date=monday, raw_text="EPARGNE", clean_merchant="Courses Livret", amount=9.00, category="Groceries", account_id=savings.id),
    ])
    db_session.commit()

    ov = client.get("/weekly/overview").json()
    by_id = {b["id"]: b for b in ov["weekly_budgets"]}
    food_b = by_id[food_id]
    assert food_b["spent_this_week"] == 17.00
    assert food_b["remaining"] == 18.90
    assert food_b["equivalent_monthly_4w"] == 143.60
    assert food_b["daily_target"] == 5.13

    tr_b = next(b for b in ov["weekly_budgets"] if b["category"] == "Transport")
    assert tr_b["spent_this_week"] == 7.50

    patch_r = client.patch(f"/weekly/budgets/{food_id}", json={"weekly_limit": 40.0})
    assert patch_r.status_code == 200
    assert patch_r.json()["weekly_limit"] == 40.0

    del_r = client.delete(f"/weekly/budgets/{tr_b['id']}")
    assert del_r.status_code == 200
    assert len(client.get("/weekly/budgets").json()) == 1


def test_week_start_normalization_and_meal_upsert(client, db_session):
    # Mercredi 2026-12-23 doit être normalisé au lundi 2026-12-21
    r1 = client.put(
        "/weekly/meals",
        json={
            "week_start": "2026-12-23",
            "day_of_week": 0,
            "slot": "noon",
            "meal_name": "CROUS 1€",
            "meal_type": "crous",
            "estimated_cost": 1.0,
        },
    )
    assert r1.status_code == 200
    assert r1.json()["week_start"] == "2026-12-21"

    r2 = client.put(
        "/weekly/meals",
        json={
            "week_start": "2026-12-21",
            "day_of_week": 0,
            "slot": "noon",
            "meal_name": "CROUS 3,30€",
            "meal_type": "crous",
            "estimated_cost": 3.30,
        },
    )
    assert r2.status_code == 200
    assert r2.json()["estimated_cost"] == 3.30

    rows = db_session.query(models.MealPlanEntry).all()
    assert len(rows) == 1
    assert rows[0].week_start == date(2026, 12, 21)
    assert rows[0].estimated_cost == 3.30

    ov = client.get("/weekly/overview?week_start=2026-12-26").json()
    assert ov["week_start"] == "2026-12-21"
    assert len(ov["meals"]) == 1


def test_food_kpi_no_double_counting_and_remaining_per_meal(client):
    seed_r = client.post("/weekly/meals/seed-excel-template", json={"week_start": "2026-12-23"})
    assert seed_r.status_code == 200
    data = seed_r.json()
    assert data["seeded_meals"] == 5
    assert data["seeded_budget"] is True
    assert data["week_start"] == "2026-12-21"

    # Re-seed ne duplique pas
    seed_r2 = client.post("/weekly/meals/seed-excel-template", json={"week_start": "2026-12-21"})
    assert seed_r2.json()["seeded_meals"] == 0
    assert seed_r2.json()["seeded_budget"] is False

    gen1 = client.post("/weekly/shopping/from-meals", json={"week_start": "2026-12-25"}).json()
    assert gen1["added_count"] == 7
    names = {i["name"].lower() for i in gen1["items"]}
    assert names == {"thé", "biscuits", "riz", "poulet", "pâtes", "pesto", "pommes de terre"}

    # Re-génération idempotente
    gen2 = client.post("/weekly/shopping/from-meals", json={"week_start": "2026-12-21"}).json()
    assert gen2["added_count"] == 0

    # Ajouter 2 articles chiffrés totalisant 12.00 € (> 5.50 € repas maison)
    i1 = client.post(
        "/weekly/shopping",
        json={"week_start": "2026-12-21", "name": "Poulet 1kg", "estimated_price": 8.00},
    )
    i2 = client.post(
        "/weekly/shopping",
        json={"week_start": "2026-12-21", "name": "Riz 2kg", "estimated_price": 4.00},
    )
    assert i1.status_code == 200 and i2.status_code == 200

    ov = client.get("/weekly/overview?week_start=2026-12-21").json()
    kpi = ov["food_kpi"]
    assert kpi["food_weekly_limit"] == 35.90
    assert kpi["planned_meals_count"] == 5
    assert kpi["unplanned_slots_count"] == 16
    assert kpi["planned_home_meals_cost"] == 5.50
    assert kpi["planned_out_and_crous_cost"] == 1.00
    assert kpi["shopping_list_total"] == 12.00
    # max(5.50, 12.00) + 1.00 = 13.00 € (zéro double comptage)
    assert kpi["projected_week_food_cost"] == 13.00
    assert kpi["max_cost_per_unplanned_meal"] == 1.43


def test_copy_previous_week_and_shopping_checkout(client, db_session):
    client.post("/weekly/meals/seed-excel-template", json={"week_start": "2026-12-21"})
    # Marquer un repas préparé pour vérifier que la copie le remet à False
    meals_w1 = client.get("/weekly/overview?week_start=2026-12-21").json()["meals"]
    first = meals_w1[0]
    client.put(
        "/weekly/meals",
        json={
            "week_start": "2026-12-21",
            "day_of_week": first["day_of_week"],
            "slot": first["slot"],
            "meal_name": first["meal_name"],
            "meal_type": first["meal_type"],
            "estimated_cost": first["estimated_cost"],
            "ingredients": first["ingredients"],
            "is_prepared": True,
        },
    )

    copy_r = client.post("/weekly/meals/copy-previous", json={"week_start": "2026-12-28"})
    assert copy_r.status_code == 200
    assert copy_r.json()["copied_count"] == 5
    assert copy_r.json()["week_start"] == "2026-12-28"

    ov_w2 = client.get("/weekly/overview?week_start=2026-12-28").json()
    assert len(ov_w2["meals"]) == 5
    assert all(m["is_prepared"] is False for m in ov_w2["meals"])

    # Panier sans prix et sans override -> 400
    monday = _current_monday()
    client.post("/weekly/shopping", json={"week_start": monday.isoformat(), "name": "Lait"})
    bad = client.post(
        "/weekly/shopping/checkout",
        json={"week_start": monday.isoformat(), "merchant": "Lidl Saclay"},
    )
    assert bad.status_code == 400

    # Compte principal + checkout réel
    client.post("/weekly/budgets", json={"name": "Nourriture", "category": "FOOD", "weekly_limit": 35.90})
    acc = models.Account(name="Principal", type="checking", balance=200.0, include_in_budget=True, is_primary=True)
    db_session.add(acc)
    db_session.commit()

    ok = client.post(
        "/weekly/shopping/checkout",
        json={
            "week_start": monday.isoformat(),
            "merchant": "Lidl Saclay",
            "amount": 24.80,
            "account_id": acc.id,
        },
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["transaction"]["amount"] == 24.80
    assert body["transaction"]["category"] == "Groceries"
    assert "courses-semaine" in body["transaction"]["tags"]
    assert body["checked_items_count"] == 1
    assert body["new_bank_balance"] == 175.20

    ov_now = client.get("/weekly/overview").json()
    assert ov_now["food_kpi"]["actual_food_spent"] == 24.80


def test_alembic_migration_0010_upgrade_downgrade(tmp_path):
    db_file = tmp_path / "migration_test.db"
    eng = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    try:
        run_database_migrations(eng)
        tables = set(inspect(eng).get_table_names())
        assert {"weekly_budgets", "meal_plan_entries", "weekly_shopping_items"}.issubset(tables)

        cfg = Config(str(BASE_DIR / "alembic.ini"))
        cfg.set_main_option("script_location", str(BASE_DIR / "alembic"))
        cfg.attributes["configure_logger"] = False
        with eng.connect() as conn:
            cfg.attributes["connection"] = conn
            with conn.begin():
                command.downgrade(cfg, "0009")
        tables_after = set(inspect(eng).get_table_names())
        assert "weekly_budgets" not in tables_after
        assert "meal_plan_entries" not in tables_after
        assert "weekly_shopping_items" not in tables_after
    finally:
        eng.dispose()
