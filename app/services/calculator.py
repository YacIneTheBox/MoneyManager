import calendar
from datetime import date, timedelta
from typing import Tuple
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.models import Transaction
from app.schemas import (
    BalancePredictionRequest,
    BalancePredictionResponse,
    BudgetCalculationRequest,
    BudgetCalculationResponse,
    SavingsTierComparison,
)


def _clamped_date(year: int, month: int, day: int) -> date:
    max_d = calendar.monthrange(year, month)[1]
    return date(year, month, max(1, min(day, max_d)))


def _add_months(year: int, month: int, delta: int) -> Tuple[int, int]:
    total = (year * 12 + (month - 1)) + delta
    return total // 12, (total % 12) + 1


class BudgetEngine:
    @staticmethod
    def get_payday_cycle_bounds(ref_date: date, payday_day: int = 1) -> Tuple[date, date]:
        """
        Calcule les dates exactes (cycle_start, cycle_end) du cycle budgétaire en cours
        en fonction du jour de réception du salaire (payday_day, de 1 à 31).
        Exemple : si payday_day = 27 et qu'on est le 1er novembre, le cycle va du 27 oct. au 26 nov.
        """
        payday_this_month = _clamped_date(ref_date.year, ref_date.month, payday_day)
        if ref_date >= payday_this_month:
            cycle_start = payday_this_month
            ny, nm = _add_months(ref_date.year, ref_date.month, 1)
            next_payday = _clamped_date(ny, nm, payday_day)
            cycle_end = next_payday - timedelta(days=1)
        else:
            py, pm = _add_months(ref_date.year, ref_date.month, -1)
            cycle_start = _clamped_date(py, pm, payday_day)
            cycle_end = payday_this_month - timedelta(days=1)
        return cycle_start, cycle_end

    @staticmethod
    def count_paydays_between(start_date: date, end_date: date, payday_day: int = 1) -> int:
        """
        Compte le nombre exact de jours de paie dans l'intervalle ]start_date, end_date].
        """
        if end_date <= start_date:
            return 0
        count = 0
        y, m = start_date.year, start_date.month
        while (y, m) <= (end_date.year, end_date.month):
            p_date = _clamped_date(y, m, payday_day)
            if start_date < p_date <= end_date:
                count += 1
            y, m = _add_months(y, m, 1)
        return count

    @staticmethod
    def get_cycle_spent_liquid(db: Session, cycle_start: date, cycle_end: date) -> float:
        total = (
            db.query(func.sum(func.abs(Transaction.amount)))
            .filter(
                Transaction.date >= cycle_start,
                Transaction.date <= cycle_end,
                Transaction.is_recurring.is_(False),
                Transaction.amount.isnot(None),
            )
            .scalar()
        )
        return round(float(total), 2) if total is not None else 0.0

    @staticmethod
    def get_monthly_spent_liquid(db: Session, ref_date: date, payday_day: int = 1) -> float:
        """
        Calcule la somme des dépenses variables sur le cycle salarial actif (ou mois civil si payday_day=1).
        """
        cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(ref_date, payday_day)
        return BudgetEngine.get_cycle_spent_liquid(db, cycle_start, cycle_end)

    @staticmethod
    def get_recent_daily_burn_rate(db: Session, ref_date: date, payday_day: int = 1) -> float:
        cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(ref_date, payday_day)
        cycle_spent = BudgetEngine.get_cycle_spent_liquid(db, cycle_start, cycle_end)
        days_elapsed = max(1, (ref_date - cycle_start).days + 1)
        if cycle_spent > 0:
            return round(cycle_spent / float(days_elapsed), 2)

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
    def calculate_daily_limit(
        data: BudgetCalculationRequest,
        ref_date: date | None = None,
    ) -> BudgetCalculationResponse:
        total_savings = data.monthly_income * (data.savings_target_percent / 100.0)
        base_liquid_pool = data.monthly_income - total_savings - data.fixed_bills
        remaining_pool = base_liquid_pool - data.already_spent_liquid - data.upcoming_event_reserves

        cycle_start = None
        cycle_end = None
        if ref_date is not None and data.payday_day != 1:
            cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(ref_date, data.payday_day)
            remaining_days = max(1, (cycle_end - ref_date).days + 1)
        else:
            if ref_date is not None:
                cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(ref_date, 1)
            remaining_days = max(1, data.days_in_month - data.current_day + 1)

        daily_limit = remaining_pool / remaining_days

        return BudgetCalculationResponse(
            daily_liquid_limit=round(daily_limit, 2),
            total_savings_amount=round(total_savings, 2),
            remaining_liquid_pool=round(remaining_pool, 2),
            database_spent_total=round(data.already_spent_liquid, 2),
            cycle_start=cycle_start,
            cycle_end=cycle_end,
            remaining_days_in_cycle=remaining_days,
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
        cycle_start, cycle_end = BudgetEngine.get_payday_cycle_bounds(ref_date, payload.payday_day)
        days_in_cycle = max(28, (cycle_end - cycle_start).days + 1)

        paydays_crossed = BudgetEngine.count_paydays_between(
            ref_date, target, payload.payday_day
        )
        net_fixed_inflow = paydays_crossed * (payload.monthly_income - payload.fixed_bills)

        def _simulate_for_percent(pct: float) -> SavingsTierComparison:
            monthly_sav = payload.monthly_income * (pct / 100.0)
            monthly_liquid_pool = max(
                0.0, payload.monthly_income - monthly_sav - payload.fixed_bills
            )
            daily_allow = monthly_liquid_pool / float(days_in_cycle)
            planned_variable_spend = (daily_allow * days_until) + upcoming_event_reserves
            proj_balance = (
                payload.current_bank_balance + net_fixed_inflow - planned_variable_spend
            )
            saved_portion = (monthly_sav / float(days_in_cycle)) * days_until
            return SavingsTierComparison(
                savings_percent=round(pct, 1),
                monthly_savings_amount=round(monthly_sav, 2),
                daily_allowance=round(daily_allow, 2),
                projected_bank_balance=round(proj_balance, 2),
                projected_saved_portion=round(saved_portion, 2),
            )

        chosen_sim = _simulate_for_percent(payload.savings_target_percent)
        real_burn = BudgetEngine.get_recent_daily_burn_rate(db, ref_date, payload.payday_day)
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
            payday_day=payload.payday_day,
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
