from sqlalchemy.orm import Session
from sqlalchemy import func, extract
from datetime import date
from app.models import Transaction
from app.schemas import BudgetCalculationRequest, BudgetCalculationResponse

class BudgetEngine:
    @staticmethod
    def get_monthly_spent_liquid(db: Session, ref_date: date) -> float:
        """
        Calcule la somme de toutes les dépenses variables (non récurrentes)
        enregistrées pour le mois et l'année de ref_date.
        """
        total = (
            db.query(func.sum(Transaction.amount))
            .filter(
                extract('year', Transaction.date) == ref_date.year,
                extract('month', Transaction.date) == ref_date.month,
                Transaction.is_recurring == False  # Exclut les charges fixes déjà budgétées
            )
            .scalar()
        )
        # Retourne 0.0 si aucune transaction n'existe encore ce mois-ci
        return abs(float(total)) if total is not None else 0.0

    @staticmethod
    def calculate_daily_limit(data: BudgetCalculationRequest) -> BudgetCalculationResponse:
        # Ton code de calcul existant reste inchangé ici
        total_savings = data.monthly_income * (data.savings_target_percent / 100)
        base_liquid_pool = data.monthly_income - total_savings - data.fixed_bills
        remaining_pool = base_liquid_pool - data.already_spent_liquid - data.upcoming_event_reserves

        remaining_days = data.days_in_month - data.current_day + 1
        daily_limit = (remaining_pool / remaining_days) if remaining_days > 0 else remaining_pool

        return BudgetCalculationResponse(
            daily_liquid_limit=round(daily_limit, 2),
            total_savings_amount=round(total_savings, 2),
            remaining_liquid_pool=round(remaining_pool, 2),
            database_spent_total=round(data.already_spent_liquid, 2)
        )
