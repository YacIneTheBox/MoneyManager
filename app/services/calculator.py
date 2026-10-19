from app.schemas import BudgetCalculationRequest as bcrq
from app.schemas import BudgetCalculationResponse as bcr


class BudgetEngine:
    @staticmethod
    def calculate_daily_limit(data: BudgetCalculationRequest) -> BudgetCalculationResponse:
        """
        TODO (LOGIC PART 2):
        Implement the dynamic allocation algorithm.

        Rules:
        1. Calculate total savings to lock away: (monthly_income * (savings_target_percent / 100))
        2. Determine the initial flexible/liquid pool for the entire month:
           monthly_income - total_savings - fixed_bills
        3. Subtract what was already spent (already_spent_liquid) AND any funds reserved
           for upcoming events (upcoming_event_reserves) to find the remaining pool.
        4. Calculate how many days are left in the month, including the current day:
           (days_in_month - current_day + 1)
        5. The `daily_liquid_limit` is the remaining pool spread evenly across remaining days.
           (Guard against division by zero and negative limits).
        """

        # Write your calculations here:
        total_savings = (bcrq.monthly_income * (bcr.total_savings_amount / 100))
        remaining_pool = (bcrq.monthly_income - total_savings - bcrq.fixed_bills)
        daily_limit = 0.0

        return BudgetCalculationResponse(
            daily_liquid_limit=round(daily_limit, 2),
            total_savings_amount=round(total_savings, 2),
            remaining_liquid_pool=round(remaining_pool, 2)
        )
