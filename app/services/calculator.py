from datetime import date
from sqlalchemy import extract, func
from sqlalchemy.orm import Session
from app.models import Transaction
from app.schemas import BudgetCalculationRequest, BudgetCalculationResponse


class BudgetEngine:
    @staticmethod
    def get_monthly_spent_liquid(db: Session, ref_date: date) -> float:
        """
        Calcule la somme de toutes les dépenses variables (non récurrentes)
        enregistrées pour le mois et l'année de ref_date.
        Utilise func.abs() en SQL pour éviter toute annulation entre signes.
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
