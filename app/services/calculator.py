from app.schemas import BudgetCalculationRequest, BudgetCalculationResponse

class BudgetEngine:
    @staticmethod
    def calculate_daily_limit(data: BudgetCalculationRequest) -> BudgetCalculationResponse:
        # 1. Total savings to lock away
        total_savings = data.monthly_income * (data.savings_target_percent / 100)

        # 2. Initial liquid pool
        base_liquid_pool = data.monthly_income - total_savings - data.fixed_bills

        # 3. Actual remaining pool
        remaining_pool = base_liquid_pool - data.already_spent_liquid - data.upcoming_event_reserves

        # 4. Remaining days
        remaining_days = data.days_in_month - data.current_day + 1

        # 5. Daily liquid limit (Guard against division by zero)
        if remaining_days > 0:
            daily_limit = remaining_pool / remaining_days
        else:
            daily_limit = remaining_pool

        return BudgetCalculationResponse(
            daily_liquid_limit=round(daily_limit, 2),
            total_savings_amount=round(total_savings, 2),
            remaining_liquid_pool=round(remaining_pool, 2)
        )
