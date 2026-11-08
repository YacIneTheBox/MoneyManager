from datetime import date

from app import models
from app.schemas import BudgetCalculationRequest
from app.services.calculator import BudgetEngine


def test_payday_cycle_bounds():
    # 1er novembre 2026 avec jour de paie le 27 du mois
    start, end = BudgetEngine.get_payday_cycle_bounds(date(2026, 11, 1), payday_day=27)
    assert start == date(2026, 10, 27)
    assert end == date(2026, 11, 26)


def test_count_paydays_between():
    # Du 1er au 28 novembre 2026 : 1 paie traversée (le 27)
    crossed = BudgetEngine.count_paydays_between(
        date(2026, 11, 1), date(2026, 11, 28), payday_day=27
    )
    assert crossed == 1

    # Du 1er au 20 novembre 2026 : 0 paie traversée
    crossed_before = BudgetEngine.count_paydays_between(
        date(2026, 11, 1), date(2026, 11, 20), payday_day=27
    )
    assert crossed_before == 0


def test_smart_rollover_and_round_up_savings(db_session):
    today = date(2026, 11, 5)
    db_session.add_all([
        models.Transaction(
            date=today,
            raw_text="CAFE 2.40 EUR",
            clean_merchant="CAFE",
            amount=2.40,
            category="Dining",
            is_recurring=False,
        ),
        models.Transaction(
            date=today,
            raw_text="BOULANGERIE 1.25 EUR",
            clean_merchant="BOULANGERIE",
            amount=1.25,
            category="Dining",
            is_recurring=False,
        ),
    ])
    db_session.commit()

    cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(today, payday_day=1)
    round_up = BudgetEngine.get_cycle_round_up_savings(
        db_session, cycle_start=cycle_start, cycle_end=cycle_end
    )
    # Arrondis : (3.00 - 2.40) + (2.00 - 1.25) = 0.60 + 0.75 = 1.35 €
    assert round(round_up, 2) == 1.35

    # Vérification des modes de report
    for mode in ("smooth", "carry_over", "sweep_to_savings"):
        res = BudgetEngine.calculate_daily_limit(
            BudgetCalculationRequest(
                monthly_income=2000.0,
                fixed_bills=500.0,
                savings_target_percent=20.0,
                payday_day=1,
                days_in_month=30,
                current_day=5,
                already_spent_liquid=3.65,
                rollover_mode=mode,
                round_up_savings_enabled=True,
            ),
            ref_date=today,
            round_up_savings=round_up,
        )
        assert res.rollover_mode == mode
        assert round(res.round_up_savings_total, 2) == 1.35
        assert res.daily_liquid_limit > 0.0
        assert res.daily_deficit == 0.0

    # Scénario de dépassement budgétaire (dépenses supérieures à l'enveloppe du jour)
    overrun_res = BudgetEngine.calculate_daily_limit(
        BudgetCalculationRequest(
            monthly_income=200.0,
            fixed_bills=17.73,
            savings_target_percent=20.0,
            payday_day=3,
            days_in_month=30,
            current_day=8,
            already_spent_liquid=58.14,
            upcoming_event_reserves=60.0,
            rollover_mode="carry_over",
            round_up_savings_enabled=True,
        ),
        ref_date=date(2026, 11, 8),
        round_up_savings=0.86,
    )
    # Vérification que la dotation affichée ne descend jamais sous 0.00 €
    assert overrun_res.daily_liquid_limit == 0.0
    # Vérification que le déficit est mesuré et stocké positivement
    assert overrun_res.daily_deficit > 0.0
    assert overrun_res.raw_daily_limit < 0.0


def test_median_daily_burn_rate_with_bulk_groceries(db_session):
    # Scénario : 3 jours de dépenses courantes (~6€) + 1 gros plein de courses (120€)
    db_session.add_all([
        models.Transaction(
            date=date(2026, 11, 1),
            raw_text="BOULANGERIE 5.90",
            clean_merchant="BOULANGERIE",
            amount=5.90,
            category="Dining",
            is_recurring=False,
        ),
        models.Transaction(
            date=date(2026, 11, 2),
            raw_text="TRAMWAY 6.60",
            clean_merchant="TRAMWAY",
            amount=6.60,
            category="Transport",
            is_recurring=False,
        ),
        models.Transaction(
            date=date(2026, 11, 3),
            raw_text="CAFE REPAS 6.50",
            clean_merchant="CAFE REPAS",
            amount=6.50,
            category="Dining",
            is_recurring=False,
        ),
        models.Transaction(
            date=date(2026, 11, 3),
            raw_text="CARREFOUR PLEIN COURSES 120.00",
            clean_merchant="CARREFOUR",
            amount=120.00,
            category="Groceries",
            is_recurring=False,
        ),
    ])
    db_session.commit()

    stats = BudgetEngine.get_daily_burn_rate_stats(
        db_session, ref_date=date(2026, 11, 4), payday_day=1
    )
    # Médiane des dépenses courantes [5.90, 6.50, 6.60] = 6.50 €/j
    assert round(stats["median_daily_spend"], 2) == 6.50
    # Courses de 120€ amorties sur 30 jours = 4.00 €/j
    assert round(stats["amortized_bulk_daily"], 2) == 4.00
    # Rythme intelligent = 6.50 + 4.00 = 10.50 €/j (bien inférieur à la moyenne brute 139 / 4 = 34.75 €/j)
    assert round(stats["smart_burn_rate"], 2) == 10.50
    assert round(stats["raw_mean_daily_spend"], 2) == 34.75
    assert stats["smart_burn_rate"] < stats["raw_mean_daily_spend"]
