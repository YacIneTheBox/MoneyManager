import calendar
from datetime import date, timedelta
from sqlalchemy import extract, func
from sqlalchemy.orm import Session
from app.models import Transaction
from app.schemas import (
    BalancePredictionRequest,
    BalancePredictionResponse,
    BudgetCalculationRequest,
    BudgetCalculationResponse,
    SavingsTierComparison,
)


class BudgetEngine:
    @staticmethod
    def get_monthly_spent_liquid(db: Session, ref_date: date) -> float:
        """
        Calcule la somme de toutes les dépenses variables (non récurrentes)
        enregistrées pour le mois et l'année de ref_date.
        """
        total = (
            db.query(func.sum(func.abs(Transaction.amount)))
            .filter(
                extract("year", Transaction.date) == ref_date.year,
                extract("month", Transaction.date) == ref_date.month,
                Transaction.is_recurring.is_(False),
                Transaction.amount.isnot(None),
            )
            .scalar()
        )
        return round(float(total), 2) if total is not None else 0.0

    @staticmethod
    def get_recent_daily_burn_rate(db: Session, ref_date: date) -> float:
        """
        Calcule le rythme réel de dépense journalière (burn rate) sur le mois en cours,
        ou à défaut sur les 30 derniers jours glissants.
        """
        month_spent = BudgetEngine.get_monthly_spent_liquid(db, ref_date)
        if month_spent > 0:
            return round(month_spent / max(1, ref_date.day), 2)

        window_start = ref_date - timedelta(days=30)
        rolling_total = (
            db.query(func.sum(func.abs(Transaction.amount)))
            .filter(
                Transaction.date >= window_start,
                Transaction.date <= ref_date,
                Transaction.is_recurring.is_(False),
                Transaction.amount.isnot(None),
            )
            .scalar()
        )
        if rolling_total:
            return round(float(rolling_total) / 30.0, 2)
        return 0.0

    @staticmethod
    def calculate_daily_limit(data: BudgetCalculationRequest) -> BudgetCalculationResponse:
        total_savings = data.monthly_income * (data.savings_target_percent / 100.0)
        base_liquid_pool = data.monthly_income - total_savings - data.fixed_bills
        remaining_pool = base_liquid_pool - data.already_spent_liquid - data.upcoming_event_reserves

        remaining_days = max(1, data.days_in_month - data.current_day + 1)
        daily_limit = remaining_pool / remaining_days

        return BudgetCalculationResponse(
            daily_liquid_limit=round(daily_limit, 2),
            total_savings_amount=round(total_savings, 2),
            remaining_liquid_pool=round(remaining_pool, 2),
            database_spent_total=round(data.already_spent_liquid, 2),
        )

    @staticmethod
    def predict_future_balance(
        payload: BalancePredictionRequest,
        db: Session,
        ref_date: date,
        upcoming_event_reserves: float = 0.0,
    ) -> BalancePredictionResponse:
        target = payload.target_date
        days_until = max(0, (target - ref_date).days)
        days_in_cur_month = calendar.monthrange(ref_date.year, ref_date.month)[1]

        # Nombre de débuts de mois (salaires + charges fixes) traversés d'ici target_date
        if target > ref_date:
            paydays_crossed = max(
                0, (target.year - ref_date.year) * 12 + (target.month - ref_date.month)
            )
        else:
            paydays_crossed = 0

        net_fixed_inflow = paydays_crossed * (payload.monthly_income - payload.fixed_bills)

        def _simulate_for_percent(pct: float) -> SavingsTierComparison:
            monthly_sav = payload.monthly_income * (pct / 100.0)
            monthly_liquid_pool = max(
                0.0, payload.monthly_income - monthly_sav - payload.fixed_bills
            )
            daily_allow = monthly_liquid_pool / float(days_in_cur_month)
            planned_variable_spend = (daily_allow * days_until) + upcoming_event_reserves
            proj_balance = (
                payload.current_bank_balance + net_fixed_inflow - planned_variable_spend
            )
            saved_portion = (monthly_sav / float(days_in_cur_month)) * days_until
            return SavingsTierComparison(
                savings_percent=round(pct, 1),
                monthly_savings_amount=round(monthly_sav, 2),
                daily_allowance=round(daily_allow, 2),
                projected_bank_balance=round(proj_balance, 2),
                projected_saved_portion=round(saved_portion, 2),
            )

        chosen_sim = _simulate_for_percent(payload.savings_target_percent)
        real_burn = BudgetEngine.get_recent_daily_burn_rate(db, ref_date)
        real_proj_balance = (
            payload.current_bank_balance
            + net_fixed_inflow
            - (real_burn * days_until)
            - upcoming_event_reserves
        )

        tier_percents = sorted(
            {0.0, 10.0, 20.0, 30.0, 40.0, round(payload.savings_target_percent, 1)}
        )
        tiers = [_simulate_for_percent(p) for p in tier_percents]

        return BalancePredictionResponse(
            reference_date=ref_date,
            target_date=target,
            days_until_target=days_until,
            paydays_crossed=paydays_crossed,
            current_bank_balance=round(payload.current_bank_balance, 2),
            savings_target_percent=round(payload.savings_target_percent, 1),
            projected_balance_target_plan=chosen_sim.projected_bank_balance,
            cumulative_savings_set_aside=chosen_sim.projected_saved_portion,
            projected_liquid_checking=round(
                chosen_sim.projected_bank_balance - chosen_sim.projected_saved_portion, 2
            ),
            target_daily_allowance=chosen_sim.daily_allowance,
            real_daily_burn_rate=real_burn,
            projected_balance_real_pace=round(real_proj_balance, 2),
            comparison_tiers=tiers,
        )
