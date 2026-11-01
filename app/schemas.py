from typing import Literal, Optional
from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import date

# 1. Input for the daily budget recalculation
class BudgetCalculationRequest(BaseModel):
    monthly_income: float = Field(..., gt=0, description="Total income for the cycle")
    savings_target_percent: float = Field(..., ge=0, le=100, description="Percentage to lock away")
    fixed_bills: float = Field(..., ge=0, description="Rent, subscriptions, fixed overhead")
    days_in_month: int = Field(default=30, ge=28, le=31)
    current_day: int = Field(..., ge=1, le=31, description="Day of the month (e.g. 5 for the 5th)")
    already_spent_liquid: float = Field(default=0.0, ge=0, description="Cumulative flexible spending so far")
    upcoming_event_reserves: float = Field(default=0.0, ge=0, description="Sum of funds earmarked for upcoming events")

# 2. Output of the daily budget calculation
class BudgetCalculationResponse(BaseModel):
    daily_liquid_limit: float
    total_savings_amount: float
    remaining_liquid_pool: float
    database_spent_total: float = 0.0

# 3. Input to classify a transaction
class TransactionClassifyRequest(BaseModel):
    raw_text: str = Field(..., example="CB 06/10 BISTROT DES AMIS -55.00 EUR")

# 4. Expected AI Output
class TransactionClassifiedResponse(BaseModel):
    clean_merchant: str
    amount: float # Retirer Optional[float] = None
    category: Literal["Dining", "Groceries", "Transport", "Utilities", "Entertainment", "Other"]
    is_recurring: bool

class UpcomingEvent(BaseModel):
    title: str
    date: date
    estimated_cost: float = 0.0

class CalendarBudgetSyncResponse(BaseModel):
    events_found: List[UpcomingEvent]
    total_event_reserves: float
    recalculated_budget: BudgetCalculationResponse
