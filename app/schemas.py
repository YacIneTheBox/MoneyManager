from datetime import date
from typing import List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

ALLOWED_CATEGORIES = (
    "Dining",
    "Groceries",
    "Transport",
    "Utilities",
    "Entertainment",
    "Shopping",
    "Health",
    "Subscriptions",
    "Other",
)

CategoryType = Literal[
    "Dining",
    "Groceries",
    "Transport",
    "Utilities",
    "Entertainment",
    "Shopping",
    "Health",
    "Subscriptions",
    "Other",
]

CATEGORY_SYNONYMS = {
    "food": "Dining",
    "restaurant": "Dining",
    "bar": "Dining",
    "cafe": "Dining",
    "supermarket": "Groceries",
    "market": "Groceries",
    "travel": "Transport",
    "transit": "Transport",
    "fuel": "Transport",
    "bills": "Utilities",
    "housing": "Utilities",
    "rent": "Utilities",
    "leisure": "Entertainment",
    "movies": "Entertainment",
    "retail": "Shopping",
    "clothes": "Shopping",
    "medical": "Health",
    "pharmacy": "Health",
    "subscription": "Subscriptions",
}


def normalize_category(value: object) -> str:
    if not isinstance(value, str):
        return "Other"
    cleaned = value.strip()
    for cat in ALLOWED_CATEGORIES:
        if cleaned.lower() == cat.lower():
            return cat
    mapped = CATEGORY_SYNONYMS.get(cleaned.lower())
    return mapped if mapped else "Other"


class BudgetCalculationRequest(BaseModel):
    monthly_income: float = Field(..., gt=0, description="Total income for the cycle")
    savings_target_percent: float = Field(..., ge=0, le=100, description="Percentage to lock away")
    fixed_bills: float = Field(..., ge=0, description="Rent, subscriptions, fixed overhead")
    days_in_month: int = Field(default=30, ge=28, le=31)
    current_day: int = Field(..., ge=1, le=31, description="Day of the month (e.g. 5 for the 5th)")
    already_spent_liquid: float = Field(default=0.0, ge=0, description="Cumulative flexible spending so far")
    upcoming_event_reserves: float = Field(default=0.0, ge=0, description="Sum of funds earmarked for upcoming events")


class BudgetCalculationResponse(BaseModel):
    daily_liquid_limit: float
    total_savings_amount: float
    remaining_liquid_pool: float
    database_spent_total: float = 0.0


class TransactionClassifyRequest(BaseModel):
    raw_text: str = Field(
        ...,
        min_length=1,
        examples=["CB 06/10 BISTROT DES AMIS -55.00 EUR"],
    )
    transaction_date: Optional[date] = None


class TransactionClassifiedResponse(BaseModel):
    id: Optional[int] = None
    clean_merchant: str
    amount: float = Field(..., ge=0)
    category: CategoryType = "Other"
    is_recurring: bool = False
    transaction_date: Optional[date] = None

    @field_validator("amount", mode="before")
    @classmethod
    def ensure_positive_amount(cls, v: object) -> float:
        if v is None or v == "":
            raise ValueError("Transaction amount is required")
        if isinstance(v, str):
            v = v.replace(",", ".").replace("€", "").replace("$", "").strip()
        return round(abs(float(v)), 2)

    @field_validator("category", mode="before")
    @classmethod
    def coerce_category(cls, v: object) -> str:
        return normalize_category(v)


class TransactionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    date: date
    raw_text: str
    clean_merchant: str
    amount: float
    category: str
    is_recurring: bool


class TransactionUpdate(BaseModel):
    clean_merchant: Optional[str] = None
    amount: Optional[float] = Field(default=None, ge=0)
    category: Optional[CategoryType] = None
    is_recurring: Optional[bool] = None
    date: Optional[date] = None

    @field_validator("amount", mode="before")
    @classmethod
    def ensure_positive_optional_amount(cls, v: object) -> Optional[float]:
        if v is None:
            return None
        return round(abs(float(v)), 2)

    @field_validator("category", mode="before")
    @classmethod
    def coerce_optional_category(cls, v: object) -> Optional[str]:
        if v is None:
            return None
        return normalize_category(v)


class UpcomingEvent(BaseModel):
    title: str
    date: date
    estimated_cost: float = 0.0


class EventCostUpdateRequest(BaseModel):
    title: str = Field(..., min_length=1)
    estimated_cost: float = Field(..., ge=0)


class BudgetSettingsSchema(BaseModel):
    monthly_income: float = Field(default=2000.0, gt=0)
    savings_target_percent: float = Field(default=20.0, ge=0, le=100)
    fixed_bills: float = Field(default=800.0, ge=0)


class CalendarBudgetSyncResponse(BaseModel):
    events_found: List[UpcomingEvent]
    total_event_reserves: float
    recalculated_budget: BudgetCalculationResponse
