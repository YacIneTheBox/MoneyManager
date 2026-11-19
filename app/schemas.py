from datetime import date, datetime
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

RolloverMode = Literal["smooth", "carry_over", "sweep_to_savings"]

CATEGORY_SYNONYMS = {
    "food": "Dining",
    "restaurant": "Dining",
    "bar": "Dining",
    "cafe": "Dining",
    "boulangerie": "Dining",
    "fastfood": "Dining",
    "supermarket": "Groceries",
    "supermarche": "Groceries",
    "market": "Groceries",
    "courses": "Groceries",
    "travel": "Transport",
    "transit": "Transport",
    "fuel": "Transport",
    "train": "Transport",
    "tram": "Transport",
    "bus": "Transport",
    "velo": "Transport",
    "velib": "Transport",
    "bills": "Utilities",
    "housing": "Utilities",
    "rent": "Utilities",
    "loyer": "Utilities",
    "electricite": "Utilities",
    "internet": "Utilities",
    "leisure": "Entertainment",
    "movies": "Entertainment",
    "cinema": "Entertainment",
    "sortie": "Entertainment",
    "retail": "Shopping",
    "clothes": "Shopping",
    "achats": "Shopping",
    "medical": "Health",
    "pharmacy": "Health",
    "sante": "Health",
    "subscription": "Subscriptions",
    "abonnement": "Subscriptions",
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
    payday_day: int = Field(default=1, ge=1, le=31, description="Day of month salary arrives (1-31)")
    rollover_mode: RolloverMode = Field(default="smooth", description="Mode de gestion du surplus journalier")
    round_up_savings_enabled: bool = Field(default=True, description="Arrondi à l'euro supérieur activé")
    already_spent_liquid: float = Field(default=0.0, ge=0, description="Cumulative flexible spending so far")
    upcoming_event_reserves: float = Field(default=0.0, ge=0, description="Sum of funds earmarked for upcoming events")


class BudgetCalculationResponse(BaseModel):
    daily_liquid_limit: float
    total_savings_amount: float
    remaining_liquid_pool: float
    database_spent_total: float = 0.0
    cycle_start: Optional[date] = None
    cycle_end: Optional[date] = None
    remaining_days_in_cycle: Optional[int] = None
    current_bank_balance: Optional[float] = None
    rollover_mode: str = "smooth"
    base_daily_allowance: float = 0.0
    accumulated_rollover_surplus: float = 0.0
    swept_rollover_savings: float = 0.0
    round_up_savings_total: float = 0.0
    median_daily_spend: float = 0.0
    amortized_bulk_daily: float = 0.0
    raw_mean_daily_spend: float = 0.0
    raw_daily_limit: float = 0.0
    daily_deficit: float = 0.0


class PurchaseCheckRequest(BaseModel):
    item_name: str = Field(default="Achat", description="Nom de l'article ou question (ex: 'Veste 90€')")
    amount: Optional[float] = Field(default=None, gt=0, description="Montant en EUR (ou extrait du texte)")
    current_day: Optional[int] = Field(default=None, ge=1, le=31)


class GoalDelayImpact(BaseModel):
    goal_id: int
    goal_name: str
    delay_days: int
    new_completion_date: Optional[date] = None


class PurchaseCheckResponse(BaseModel):
    item_name: str
    purchase_amount: float
    verdict: Literal["comfortable", "tight", "danger"]
    verdict_title: str
    verdict_explanation: str
    current_daily_limit: float
    new_daily_limit: float
    daily_limit_drop: float
    remaining_days_in_cycle: int
    current_bank_balance: float
    bank_balance_after_purchase: float
    remaining_pool_after_purchase: float
    goals_impact: List[GoalDelayImpact] = []


class StressTestRequest(BaseModel):
    scenario_name: str = Field(default="Scénario What-If")
    unexpected_expense: float = Field(default=0.0, ge=0, description="Dépense imprévue ponctuelle (€)")
    fixed_bills_delta: float = Field(default=0.0, description="Variation des charges fixes mensuelles (€)")
    income_delta: float = Field(default=0.0, description="Variation du revenu mensuel (€)")
    horizon_days: int = Field(default=60, ge=7, le=365)
    current_day: Optional[int] = Field(default=None, ge=1, le=31)


class StressTimelinePoint(BaseModel):
    date: date
    day_offset: int
    baseline_balance: float
    stressed_balance: float


class StressTestResponse(BaseModel):
    scenario_name: str
    resilience_status: Literal["safe", "warning", "overdraft"]
    goes_into_overdraft: bool
    overdraft_date: Optional[date] = None
    lowest_stressed_balance: float
    lowest_balance_date: date
    baseline_daily_limit: float
    stressed_daily_limit: float
    daily_limit_delta: float
    recommended_max_daily_spend: float
    recommended_savings_percent_to_absorb: float
    recommendations: List[str]
    timeline: List[StressTimelinePoint]


class BalancePredictionRequest(BaseModel):
    current_bank_balance: float = Field(..., description="Solde actuel du compte bancaire en EUR")
    target_date: date = Field(..., description="Date future cible pour la projection")
    monthly_income: float = Field(..., gt=0)
    savings_target_percent: float = Field(..., ge=0, le=100)
    fixed_bills: float = Field(..., ge=0)
    payday_day: int = Field(default=1, ge=1, le=31)
    current_day: Optional[int] = Field(default=None, ge=1, le=31)


class SavingsTierComparison(BaseModel):
    savings_percent: float
    monthly_savings_amount: float
    daily_allowance: float
    projected_bank_balance: float
    projected_saved_portion: float


class BalancePredictionResponse(BaseModel):
    reference_date: date
    target_date: date
    days_until_target: int
    paydays_crossed: int
    payday_day: int = 1
    current_bank_balance: float
    savings_target_percent: float
    projected_balance_target_plan: float
    cumulative_savings_set_aside: float
    projected_liquid_checking: float
    target_daily_allowance: float
    real_daily_burn_rate: float
    median_daily_spend: float = 0.0
    amortized_bulk_daily: float = 0.0
    raw_mean_daily_spend: float = 0.0
    projected_balance_real_pace: float
    comparison_tiers: List[SavingsTierComparison]


class TransactionClassifyRequest(BaseModel):
    raw_text: str = Field(
        ...,
        min_length=1,
        examples=["CB 06/10 BISTROT DES AMIS -55.00 EUR"],
    )
    transaction_date: Optional[date] = None
    account_id: Optional[int] = Field(default=None, description="Compte débité (défaut : compte principal)")


class TransactionClassifiedResponse(BaseModel):
    id: Optional[int] = None
    clean_merchant: str
    amount: float = Field(..., ge=0)
    category: CategoryType = "Other"
    is_recurring: bool = False
    transaction_date: Optional[date] = None
    is_duplicate: bool = False
    new_bank_balance: Optional[float] = None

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
    account_id: Optional[int] = None
    exclude_from_budget: bool = False
    budget_date: Optional[date] = None


BudgetScopeMode = Literal["normal", "excluded", "previous_cycle", "next_cycle"]


class TransactionBudgetScopeRequest(BaseModel):
    """normal = cycle de sa date ; excluded = hors budget ; previous/next_cycle = cycle voisin."""

    mode: BudgetScopeMode


class TransactionUpdate(BaseModel):
    clean_merchant: Optional[str] = None
    amount: Optional[float] = Field(default=None, ge=0)
    category: Optional[CategoryType] = None
    is_recurring: Optional[bool] = None
    date: Optional[date] = None
    account_id: Optional[int] = None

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


class PreviewTransactionItem(BaseModel):
    date: date
    clean_merchant: str
    amount: float = Field(..., gt=0)
    category: CategoryType = "Other"
    is_recurring: bool = False
    raw_text: str
    is_duplicate: bool = False
    is_suspicious: bool = False
    suspicion_reason: Optional[str] = None

    @field_validator("amount", mode="before")
    @classmethod
    def positive_preview_amount(cls, v: object) -> float:
        return round(abs(float(v)), 2)

    @field_validator("category", mode="before")
    @classmethod
    def coerce_preview_cat(cls, v: object) -> str:
        return normalize_category(v)


class IngestionPreviewResponse(BaseModel):
    source_type: Literal["csv", "pdf", "image"]
    items: List[PreviewTransactionItem]
    duplicate_count: int = 0
    suspicious_count: int = 0
    notes: List[str] = []


class IngestionConfirmRequest(BaseModel):
    source_type: Literal["csv", "pdf", "image"] = "image"
    items: List[PreviewTransactionItem]
    account_id: Optional[int] = None


class BulkIngestionResponse(BaseModel):
    source_type: Literal["csv", "pdf", "image"]
    imported_count: int
    skipped_count: int
    transactions: List[TransactionRead]
    new_bank_balance: Optional[float] = None
    notes: List[str] = []


class UpcomingEvent(BaseModel):
    id: Optional[int] = None
    title: str
    date: date
    estimated_cost: float = 0.0


class CalendarEventCreate(BaseModel):
    title: str = Field(..., min_length=1)
    date: date
    estimated_cost: Optional[float] = Field(default=None, ge=0)


class CalendarEventUpdate(BaseModel):
    title: Optional[str] = None
    date: Optional[date] = None
    estimated_cost: Optional[float] = Field(default=None, ge=0)


class CalendarEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    date: date
    estimated_cost: float


class EventCostUpdateRequest(BaseModel):
    title: str = Field(..., min_length=1)
    estimated_cost: float = Field(..., ge=0)


class BudgetSettingsSchema(BaseModel):
    current_bank_balance: float = Field(default=1500.0)
    monthly_income: float = Field(default=2000.0, gt=0)
    savings_target_percent: float = Field(default=20.0, ge=0, le=100)
    fixed_bills: float = Field(default=800.0, ge=0)
    payday_day: int = Field(default=1, ge=1, le=31)
    rollover_mode: RolloverMode = Field(default="smooth")
    round_up_savings_enabled: bool = Field(default=True)
    preferred_llm_model: str = Field(default="qwen2.5:7b-instruct")
    preferred_vision_model: str = Field(default="gemma4:e2b")


AccountType = Literal["checking", "savings", "livret_a", "ldds", "pel", "investment", "cash", "other"]


class AccountCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=80, examples=["Livret A"])
    type: AccountType = "checking"
    institution: Optional[str] = Field(default=None, max_length=80)
    balance: float = 0.0
    currency: str = Field(default="EUR", min_length=3, max_length=3)
    # None = automatique selon le type (comptes courants et espèces inclus)
    include_in_budget: Optional[bool] = None
    is_primary: bool = False


class AccountUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    type: Optional[AccountType] = None
    institution: Optional[str] = Field(default=None, max_length=80)
    balance: Optional[float] = None
    include_in_budget: Optional[bool] = None
    is_primary: Optional[bool] = None
    is_archived: Optional[bool] = None


class AccountRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    type: AccountType
    institution: Optional[str] = None
    balance: float
    currency: str
    include_in_budget: bool
    is_primary: bool
    is_archived: bool
    transaction_count: int = 0
    bank_connection_id: Optional[int] = None
    last_synced_at: Optional[datetime] = None


class AccountTypeTotal(BaseModel):
    type: AccountType
    total: float
    count: int


class NetWorthSummary(BaseModel):
    net_worth: float
    budget_balance: float
    savings_balance: float
    by_type: List[AccountTypeTotal]
    accounts: List[AccountRead]


class AccountTransferCreate(BaseModel):
    from_account_id: int
    to_account_id: int
    amount: float = Field(..., gt=0)
    date: Optional[date] = None
    label: Optional[str] = Field(default=None, max_length=120)


class AccountTransferRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    date: date
    from_account_id: int
    to_account_id: int
    amount: float
    label: Optional[str] = None


class BankConfigRead(BaseModel):
    provider: str = "enablebanking"
    configured: bool
    app_id: Optional[str] = None
    has_private_key: bool = False
    redirect_url: str
    default_redirect_url: str


class BankConfigUpdate(BaseModel):
    app_id: Optional[str] = Field(default=None, max_length=100)
    # None = conserver ; "" = supprimer ; sinon = nouvelle clé PEM
    private_key: Optional[str] = Field(default=None, max_length=10000)
    redirect_url: Optional[str] = Field(default=None, max_length=300)


class BankInstitution(BaseModel):
    name: str
    country: str
    logo: Optional[str] = None
    max_consent_days: Optional[int] = None


class BankConnectRequest(BaseModel):
    aspsp_name: str = Field(..., min_length=1, max_length=120)
    country: str = Field(default="FR", min_length=2, max_length=2)
    open_browser: bool = False


class BankConnectResponse(BaseModel):
    connection_id: int
    auth_url: str
    opened_in_browser: bool = False


class BankConnectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    provider: str
    aspsp_name: str
    aspsp_country: str
    status: str
    valid_until: Optional[datetime] = None
    created_at: datetime
    last_sync_at: Optional[datetime] = None
    last_error: Optional[str] = None
    account_ids: List[int] = []


class BankSyncResult(BaseModel):
    connection_id: int
    imported_count: int = 0
    matched_count: int = 0
    skipped_count: int = 0
    accounts_updated: int = 0
    error: Optional[str] = None


class AssistantAskRequest(BaseModel):
    question: str = Field(..., max_length=300)

    @field_validator("question")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("La question est vide.")
        return v.strip()


class AssistantAnswer(BaseModel):
    intent: Literal["spending", "balance", "allowance_today", "daily_target", "projection", "purchase", "unknown"]
    # rules = compris par les règles intégrées ; ai = compris par l'IA ; none = non compris
    source: Literal["rules", "ai", "none"]
    understood: str
    value: Optional[float] = None
    # Unité affichée après le montant (« / jour »), vide sinon
    value_suffix: str = ""
    # comfortable / tight / danger pour un achat envisagé
    verdict: Optional[str] = None
    answer: str
    details: List[str] = []
    transaction_count: int = 0
    transaction_ids: List[int] = []
    period_start: Optional[date] = None
    period_end: Optional[date] = None
    target_date: Optional[date] = None
    daily_pace: Optional[float] = None
    event_reserves: float = 0.0
    suggestions: List[str] = []


class BalancePoint(BaseModel):
    date: date
    balance: float
    # True = solde réellement relevé ce jour-là ; False = reconstitué à partir des opérations
    recorded: bool = False


class BalanceHistoryResponse(BaseModel):
    cycle_start: date
    cycle_end: date
    today: date
    points: List[BalancePoint]
    projection: List[BalancePoint]
    daily_pace: float


class BankSyncProgress(BaseModel):
    """Avancement d'une synchronisation bancaire lancée en arrière-plan."""

    connection_id: int
    status: Literal["running", "done", "error"] = "running"
    phase: Literal["fetching", "classifying", "saving", "finished"] = "fetching"
    done: int = 0
    total: int = 0
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    result: Optional[BankSyncResult] = None
    error: Optional[str] = None


AIProviderType = Literal["ollama", "openai", "groq", "mistral", "custom"]


class AIProviderPreset(BaseModel):
    id: AIProviderType
    label: str
    base_url: str
    text_model: str
    vision_model: str
    is_local: bool


class AIConfigRead(BaseModel):
    provider: AIProviderType = "ollama"
    api_base_url: Optional[str] = None
    text_model: Optional[str] = None
    vision_model: Optional[str] = None
    has_api_key: bool = False
    api_key_hint: Optional[str] = None
    presets: List[AIProviderPreset] = []


class AIConfigUpdate(BaseModel):
    provider: AIProviderType = "ollama"
    api_base_url: Optional[str] = Field(default=None, max_length=300)
    text_model: Optional[str] = Field(default=None, max_length=200)
    vision_model: Optional[str] = Field(default=None, max_length=200)
    # None = conserver la clé existante ; "" = supprimer la clé ; sinon = nouvelle clé
    api_key: Optional[str] = Field(default=None, max_length=500)


class AITestResponse(BaseModel):
    ok: bool
    provider: str
    model: str
    detail: str


class FixedBillCreate(BaseModel):
    name: str = Field(..., min_length=1, examples=["Loyer Appartement"])
    amount: float = Field(..., ge=0)
    category: CategoryType = "Utilities"
    is_active: bool = True

    @field_validator("amount", mode="before")
    @classmethod
    def positive_bill_amount(cls, v: object) -> float:
        return round(abs(float(v)), 2)

    @field_validator("category", mode="before")
    @classmethod
    def coerce_bill_cat(cls, v: object) -> str:
        return normalize_category(v)


class FixedBillUpdate(BaseModel):
    name: Optional[str] = None
    amount: Optional[float] = Field(default=None, ge=0)
    category: Optional[CategoryType] = None
    is_active: Optional[bool] = None


class FixedBillRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    amount: float
    category: str
    is_active: bool


class SavingsGoalCreate(BaseModel):
    name: str = Field(..., min_length=1, examples=["Vacances d'été"])
    target_amount: float = Field(..., gt=0)
    current_saved: float = Field(default=0.0, ge=0)


class SavingsGoalUpdate(BaseModel):
    name: Optional[str] = None
    target_amount: Optional[float] = Field(default=None, gt=0)
    current_saved: Optional[float] = Field(default=None, ge=0)


class SavingsGoalRead(BaseModel):
    id: int
    name: str
    target_amount: float
    current_saved: float
    remaining_needed: float
    progress_percent: float
    days_to_reach: Optional[int] = None
    estimated_completion_date: Optional[date] = None


class MerchantRuleCreate(BaseModel):
    merchant_key: str = Field(..., min_length=1)
    clean_merchant: str = Field(..., min_length=1)
    category: CategoryType = "Other"
    is_recurring: bool = False

    @field_validator("category", mode="before")
    @classmethod
    def coerce_rule_cat(cls, v: object) -> str:
        return normalize_category(v)


class MerchantRuleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    merchant_key: str
    clean_merchant: str
    category: str
    is_recurring: bool


class CalendarBudgetSyncResponse(BaseModel):
    events_found: List[UpcomingEvent]
    total_event_reserves: float
    recalculated_budget: BudgetCalculationResponse


class VaultStatusResponse(BaseModel):
    has_password: bool = False
    is_locked: bool = False


class VaultSetupRequest(BaseModel):
    password: str = Field(..., min_length=4, max_length=128)


class VaultUnlockRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=128)


class VaultUnlockResponse(BaseModel):
    token: str
    expires_in_seconds: int


class VaultChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=4, max_length=128)


class VaultDisableRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)

