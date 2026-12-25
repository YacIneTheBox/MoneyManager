from datetime import date, datetime
import re
import unicodedata
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

TAG_RE = re.compile(r"(?:^|\s)#([a-zA-Z0-9_\u00C0-\u017F-]{2,30})\b")


def extract_tags_from_text(*texts: Optional[str]) -> List[str]:
    """Extrait les étiquettes #tag présentes dans le libellé brut ou le commerçant."""
    seen: List[str] = []
    for t in texts:
        if not t:
            continue
        for match in TAG_RE.findall(t):
            tag = match.lower()
            if tag not in seen:
                seen.append(tag)
    return seen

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
    "restaurants": "Dining",
    "resto": "Dining",
    "restos": "Dining",
    "restos et cafes": "Dining",
    "bar": "Dining",
    "bars": "Dining",
    "cafe": "Dining",
    "cafes": "Dining",
    "boulangerie": "Dining",
    "fastfood": "Dining",
    "fast-food": "Dining",
    "supermarket": "Groceries",
    "supermarche": "Groceries",
    "supermarches": "Groceries",
    "market": "Groceries",
    "courses": "Groceries",
    "alimentation": "Groceries",
    "epicerie": "Groceries",
    "travel": "Transport",
    "transit": "Transport",
    "transports": "Transport",
    "fuel": "Transport",
    "essence": "Transport",
    "carburant": "Transport",
    "train": "Transport",
    "tram": "Transport",
    "bus": "Transport",
    "metro": "Transport",
    "velo": "Transport",
    "velib": "Transport",
    "bills": "Utilities",
    "facture": "Utilities",
    "factures": "Utilities",
    "housing": "Utilities",
    "rent": "Utilities",
    "loyer": "Utilities",
    "electricite": "Utilities",
    "gaz": "Utilities",
    "internet": "Utilities",
    "leisure": "Entertainment",
    "loisir": "Entertainment",
    "loisirs": "Entertainment",
    "movies": "Entertainment",
    "cinema": "Entertainment",
    "sortie": "Entertainment",
    "sorties": "Entertainment",
    "retail": "Shopping",
    "clothes": "Shopping",
    "vetements": "Shopping",
    "fringues": "Shopping",
    "achat": "Shopping",
    "achats": "Shopping",
    "medical": "Health",
    "pharmacy": "Health",
    "pharmacie": "Health",
    "medecin": "Health",
    "sante": "Health",
    "subscription": "Subscriptions",
    "abonnement": "Subscriptions",
    "abonnements": "Subscriptions",
    "autre": "Other",
    "autres": "Other",
}


def normalize_category(value: object) -> str:
    if not isinstance(value, str):
        return "Other"
    cleaned = value.strip()
    for cat in ALLOWED_CATEGORIES:
        if cleaned.lower() == cat.lower():
            return cat
    ascii_key = "".join(
        c for c in unicodedata.normalize("NFKD", cleaned.lower()) if not unicodedata.combining(c)
    )
    mapped = CATEGORY_SYNONYMS.get(cleaned.lower()) or CATEGORY_SYNONYMS.get(ascii_key)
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
    excluded_cycle_spent: float = Field(
        default=0.0,
        ge=0,
        description="Net off-budget outflows from budget accounts during the cycle (considered gone from remaining pool)",
    )
    upcoming_event_reserves: float = Field(default=0.0, ge=0, description="Sum of funds earmarked for upcoming events")


class BudgetCalculationResponse(BaseModel):
    daily_liquid_limit: float
    total_savings_amount: float
    remaining_liquid_pool: float
    database_spent_total: float = 0.0
    excluded_cycle_spent: float = 0.0
    monthly_income: float = 0.0
    fixed_bills_total: float = 0.0
    base_savings_amount: float = 0.0
    initial_monthly_pool: float = 0.0
    average_remaining_daily: float = 0.0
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
    is_refund: bool = Field(default=False, description="True s'il s'agit d'un remboursement / crédit entrant")


class TransactionClassifiedResponse(BaseModel):
    id: Optional[int] = None
    clean_merchant: str
    amount: float = Field(...)
    category: CategoryType = "Other"
    is_recurring: bool = False
    is_refund: bool = False
    tags: List[str] = []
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
    tags: List[str] = []

    @model_validator(mode="after")
    def populate_tags(self) -> "TransactionRead":
        if not self.tags:
            self.tags = extract_tags_from_text(self.raw_text, self.clean_merchant)
        return self


BudgetScopeMode = Literal["normal", "excluded", "previous_cycle", "next_cycle"]


class TransactionBudgetScopeRequest(BaseModel):
    """normal = cycle de sa date ; excluded = hors budget ; previous/next_cycle = cycle voisin."""

    mode: BudgetScopeMode


class TransactionUpdate(BaseModel):
    clean_merchant: Optional[str] = None
    amount: Optional[float] = Field(default=None)
    category: Optional[CategoryType] = None
    is_recurring: Optional[bool] = None
    is_refund: Optional[bool] = None
    tags: Optional[List[str]] = None
    date: Optional[date] = None
    account_id: Optional[int] = None

    @field_validator("amount", mode="before")
    @classmethod
    def ensure_positive_optional_amount(cls, v: object) -> Optional[float]:
        if v is None:
            return None
        return round(float(v), 2)

    @field_validator("category", mode="before")
    @classmethod
    def coerce_optional_category(cls, v: object) -> Optional[str]:
        if v is None:
            return None
        return normalize_category(v)


class TransactionBulkActionRequest(BaseModel):
    transaction_ids: List[int] = Field(..., min_length=1)
    action: Literal["delete", "set_category", "set_budget_scope", "add_tag"]
    category: Optional[CategoryType] = None
    budget_scope: Optional[BudgetScopeMode] = None
    tag: Optional[str] = Field(default=None, max_length=30)


class TransactionBulkActionResponse(BaseModel):
    affected_count: int
    action: str
    new_bank_balance: float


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


IngestionSourceType = Literal["csv", "pdf", "image", "text"]


class IngestionPreviewResponse(BaseModel):
    source_type: IngestionSourceType
    items: List[PreviewTransactionItem]
    duplicate_count: int = 0
    suspicious_count: int = 0
    notes: List[str] = []


class TextIngestionPreviewRequest(BaseModel):
    text: str = Field(..., min_length=3, max_length=200_000)


class IngestionConfirmRequest(BaseModel):
    source_type: IngestionSourceType = "image"
    items: List[PreviewTransactionItem]
    account_id: Optional[int] = None


class BulkIngestionResponse(BaseModel):
    source_type: IngestionSourceType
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
    onboarding_completed: bool = Field(default=False)
    auto_lock_minutes: int = Field(default=0, ge=0, le=120)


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
    recommended_https_redirect_url: str = "https://localhost/bank/callback"
    include_pending: bool = False


class BankConfigUpdate(BaseModel):
    app_id: Optional[str] = Field(default=None, max_length=100)
    # None = conserver ; "" = supprimer ; sinon = nouvelle clé PEM
    private_key: Optional[str] = Field(default=None, max_length=10000)
    redirect_url: Optional[str] = Field(default=None, max_length=300)
    include_pending: Optional[bool] = None


class BankConfigTestRequest(BaseModel):
    country: str = Field(default="FR", min_length=2, max_length=2)


class BankConfigTestResponse(BaseModel):
    ok: bool
    message: str
    institutions_count: int = 0
    redirect_url: str
    redirect_is_https: bool
    warnings: List[str] = []


class BankCallbackCompleteRequest(BaseModel):
    callback_url_or_code: str = Field(..., min_length=3, max_length=2000)
    connection_id: Optional[int] = None


class BankCallbackCompleteResponse(BaseModel):
    connection_id: int
    aspsp_name: str
    status: str
    account_count: int
    message: str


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


AssistantIntentType = Literal[
    "spending",
    "balance",
    "allowance_today",
    "daily_target",
    "projection",
    "purchase",
    "fixed_bills",
    "savings_goals",
    "upcoming_events",
    "net_worth",
    "comparison",
    "breakdown",
    "action_proposal",
    "unknown",
]

AssistantActionKind = Literal[
    "add_expense",
    "add_fixed_bill",
    "add_savings_goal",
    "add_calendar_event",
]


class AssistantProposedAction(BaseModel):
    kind: AssistantActionKind
    button_label: str
    summary: str
    payload: Dict[str, Any]


class AssistantConversationContext(BaseModel):
    """Contexte du tour précédent pour résoudre les questions de suivi (« Et le mois dernier ? »)."""

    previous_intent: Optional[AssistantIntentType] = None
    previous_category: Optional[str] = None
    previous_categories: Optional[List[str]] = None
    previous_merchant: Optional[str] = None
    previous_start: Optional[date] = None
    previous_end: Optional[date] = None
    previous_item: Optional[str] = None
    previous_amount: Optional[float] = None


class AssistantAskRequest(BaseModel):
    question: str = Field(..., max_length=300)
    context: Optional[AssistantConversationContext] = None

    @field_validator("question")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("La question est vide.")
        return v.strip()


class AssistantMatchedTransaction(BaseModel):
    id: int
    date: date
    clean_merchant: str
    amount: float
    category: str


class AssistantAnswer(BaseModel):
    intent: AssistantIntentType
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
    matched_transactions: List[AssistantMatchedTransaction] = []
    period_start: Optional[date] = None
    period_end: Optional[date] = None
    target_date: Optional[date] = None
    daily_pace: Optional[float] = None
    event_reserves: float = 0.0
    suggestions: List[str] = []
    query_context: Optional[AssistantConversationContext] = None
    ai_warning: Optional[str] = None
    proposed_action: Optional[AssistantProposedAction] = None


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


class DetectedSubscription(BaseModel):
    merchant: str
    category: str
    average_amount: float
    last_amount: float
    occurrence_count: int
    already_in_fixed_bills: bool = False
    price_increase_percent: Optional[float] = None


class CategoryPaceAlert(BaseModel):
    category: str
    category_label: str
    current_cycle_spent: float
    previous_cycle_spent: float
    projected_cycle_spent: float
    delta_percent: float
    status: Literal["ok", "warning", "overrun"]
    message: str


class TagSpendSummary(BaseModel):
    tag: str
    total: float
    count: int


class PendingAdvanceItem(BaseModel):
    id: int
    date: date
    clean_merchant: str
    amount: float
    person_or_note: Optional[str] = None


class BudgetInsightsResponse(BaseModel):
    detected_subscriptions: List[DetectedSubscription] = []
    category_alerts: List[CategoryPaceAlert] = []
    refunds_total_cycle: float = 0.0
    tags_summary: List[TagSpendSummary] = []
    pending_advances: List[PendingAdvanceItem] = []
    pending_advances_total: float = 0.0


class EncryptionKeyInfoResponse(BaseModel):
    encryption_enabled: bool
    sqlcipher_available: bool
    key_source: Literal["env", "file", "disabled"]
    key_file_path: Optional[str] = None
    key_fingerprint: Optional[str] = None


class EncryptedBackupRequest(BaseModel):
    password: str = Field(..., min_length=6, max_length=128)


class EncryptedBackupRestoreRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=128)
    bundle: Dict[str, Any]


class BackupRestoreResponse(BaseModel):
    restored_accounts: int = 0
    restored_transactions: int = 0
    restored_fixed_bills: int = 0
    restored_savings_goals: int = 0
    restored_calendar_events: int = 0
    restored_merchant_rules: int = 0
    new_bank_balance: float = 0.0


class OnboardingStatusResponse(BaseModel):
    needs_onboarding: bool
    has_data: bool
    onboarding_completed: bool


class OnboardingCompleteRequest(BaseModel):
    monthly_income: float = Field(..., gt=0)
    payday_day: int = Field(default=1, ge=1, le=31)
    current_bank_balance: float = Field(default=0.0)
    savings_target_percent: float = Field(default=20.0, ge=0, le=100)
    fixed_bills_items: List[FixedBillCreate] = []
    savings_account_balance: Optional[float] = Field(default=None, ge=0)


class DemoSeedResponse(BaseModel):
    accounts_created: int
    transactions_created: int
    fixed_bills_created: int
    savings_goals_created: int
    events_created: int
    category_budgets_created: int
    new_bank_balance: float


class TransactionSplitRequest(BaseModel):
    my_share: float = Field(..., ge=0)
    person_or_note: Optional[str] = Field(default=None, max_length=80)


class TransactionSplitResponse(BaseModel):
    personal_transaction: TransactionRead
    advance_transaction: TransactionRead
    advanced_amount: float


class AdvanceSettleResponse(BaseModel):
    settled_advance: TransactionRead
    reimbursement_transaction: TransactionRead
    new_bank_balance: float


class CategoryBudgetUpsert(BaseModel):
    category: CategoryType
    monthly_limit: float = Field(..., gt=0)

    @field_validator("category", mode="before")
    @classmethod
    def coerce_budget_cat(cls, v: object) -> str:
        return normalize_category(v)


class CategoryBudgetRead(BaseModel):
    id: int
    category: CategoryType
    category_label: str
    monthly_limit: float
    spent_this_cycle: float = 0.0
    remaining: float = 0.0
    progress_percent: float = 0.0
    status: Literal["ok", "warning", "overrun"] = "ok"


class ProfileRead(BaseModel):
    id: str
    name: str
    is_default: bool
    is_active: bool
    created_at: str


class ProfilesListResponse(BaseModel):
    active_profile_id: str
    profiles: List[ProfileRead]


class ProfileCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    activate: bool = True


class ProfileUpdateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)


class ProfileDeleteResponse(BaseModel):
    deleted_id: str
    active_profile_id: str


class CycleRecapTopItem(BaseModel):
    label: str
    amount: float
    share_percent: float


class CycleRecapFixedBillItem(BaseModel):
    id: int
    name: str
    category: str
    category_label: str
    amount: float


class CycleRecapCategoryItem(BaseModel):
    category: str
    category_label: str
    amount: float
    gross_amount: float
    refunded_amount: float
    transaction_count: int
    share_percent: float
    monthly_limit: Optional[float] = None
    limit_progress_percent: Optional[float] = None
    previous_cycle_amount: float = 0.0
    vs_previous_percent: Optional[float] = None


class CycleRecapMerchantItem(BaseModel):
    merchant: str
    category: str
    category_label: str
    amount: float
    transaction_count: int
    share_percent: float


class CycleRecapDayItem(BaseModel):
    date: date
    amount: float
    transaction_count: int


class CycleRecapResponse(BaseModel):
    cycle_start: date
    cycle_end: date
    offset: int = 0
    is_complete: bool = False
    reference_date: Optional[date] = None
    days_elapsed: int = 1
    days_total: int = 30
    days_remaining: int = 0
    zero_spend_days: int = 0
    monthly_income: float = 0.0
    fixed_bills_total: float = 0.0
    fixed_bills_items: List[CycleRecapFixedBillItem] = []
    recurring_transactions_total: float = 0.0
    target_savings_percent: float = 0.0
    target_savings_amount: float = 0.0
    initial_variable_pool: float = 0.0
    gross_spent: float = 0.0
    remaining_variable_pool: float = 0.0
    average_daily_spent: float = 0.0
    projected_total_spent: float = 0.0
    projected_net_savings: float = 0.0
    biggest_day_date: Optional[date] = None
    biggest_day_spent: float = 0.0
    total_spent: float = 0.0
    transaction_count: int = 0
    median_daily_spend: float = 0.0
    net_savings_achieved: float = 0.0
    savings_rate_achieved: float = 0.0
    round_up_savings: float = 0.0
    refunds_received: float = 0.0
    previous_cycle_spent: float = 0.0
    vs_previous_percent: Optional[float] = None
    regularity_score: int = 100
    top_merchants: List[CycleRecapTopItem] = []
    top_categories: List[CycleRecapTopItem] = []
    categories_breakdown: List[CycleRecapCategoryItem] = []
    merchants_breakdown: List[CycleRecapMerchantItem] = []
    daily_spending: List[CycleRecapDayItem] = []
    transactions: List[TransactionRead] = []
    highlight: str = ""


# ============================================================================
# BUDGETS HEBDOMADAIRES, MENUS DE LA SEMAINE & LISTE DE COURSES
# ============================================================================

WeeklyBudgetScope = Literal[
    "ALL",
    "FOOD",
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
MealSlotType = Literal["morning", "noon", "evening"]
MealOriginType = Literal["home", "crous", "out", "skip"]


def normalize_weekly_budget_category(value: object) -> str:
    raw = str(value or "").strip().upper()
    if raw in ("ALL", "GLOBAL", "TOUT"):
        return "ALL"
    if raw in ("FOOD", "NOURRITURE", "ALIMENTATION"):
        return "FOOD"
    return normalize_category(value)


class WeeklyBudgetCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    category: WeeklyBudgetScope = "FOOD"
    weekly_limit: float = Field(..., gt=0)
    is_active: bool = True

    @field_validator("category", mode="before")
    @classmethod
    def coerce_weekly_cat(cls, v: object) -> str:
        return normalize_weekly_budget_category(v)


class WeeklyBudgetUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    category: Optional[WeeklyBudgetScope] = None
    weekly_limit: Optional[float] = Field(default=None, gt=0)
    is_active: Optional[bool] = None

    @field_validator("category", mode="before")
    @classmethod
    def coerce_weekly_cat(cls, v: object) -> Optional[str]:
        if v is None:
            return None
        return normalize_weekly_budget_category(v)


class WeeklyBudgetRead(BaseModel):
    id: int
    name: str
    category: WeeklyBudgetScope
    category_label: str
    weekly_limit: float
    is_active: bool
    spent_this_week: float = 0.0
    previous_week_spent: float = 0.0
    vs_previous_percent: Optional[float] = None
    remaining: float = 0.0
    daily_target: float = 0.0
    daily_allowance_remaining: float = 0.0
    equivalent_monthly_4w: float = 0.0
    equivalent_monthly_real: float = 0.0
    progress_percent: float = 0.0
    status: Literal["ok", "warning", "overrun"] = "ok"


class MealPlanUpsert(BaseModel):
    week_start: date
    day_of_week: int = Field(..., ge=0, le=6)
    slot: MealSlotType
    meal_name: str = Field(..., min_length=1, max_length=120)
    meal_type: MealOriginType = "home"
    estimated_cost: float = Field(default=0.0, ge=0)
    ingredients: Optional[str] = Field(default=None, max_length=300)
    is_prepared: bool = False


class MealPlanEntryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    week_start: date
    day_of_week: int
    slot: MealSlotType
    meal_name: str
    meal_type: MealOriginType
    estimated_cost: float
    ingredients: Optional[str] = None
    is_prepared: bool = False


class MealCopyPreviousRequest(BaseModel):
    week_start: date
    overwrite: bool = False


class MealWeekActionRequest(BaseModel):
    week_start: date


class WeeklyShoppingItemCreate(BaseModel):
    week_start: date
    name: str = Field(..., min_length=1, max_length=120)
    quantity: Optional[str] = Field(default=None, max_length=60)
    estimated_price: float = Field(default=0.0, ge=0)
    is_checked: bool = False
    source_meal: Optional[str] = Field(default=None, max_length=120)


class WeeklyShoppingItemUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    quantity: Optional[str] = Field(default=None, max_length=60)
    estimated_price: Optional[float] = Field(default=None, ge=0)
    is_checked: Optional[bool] = None


class WeeklyShoppingItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    week_start: date
    name: str
    quantity: Optional[str] = None
    estimated_price: float
    is_checked: bool = False
    source_meal: Optional[str] = None


class WeeklyShoppingFromMealsResponse(BaseModel):
    added_count: int
    items: List[WeeklyShoppingItemRead]


class WeeklyShoppingCheckoutRequest(BaseModel):
    week_start: date
    merchant: str = Field(default="Courses semaine", min_length=1, max_length=100)
    amount: Optional[float] = Field(default=None, gt=0)
    only_checked: bool = False
    account_id: Optional[int] = None
    tx_date: Optional[date] = None


class WeeklyShoppingCheckoutResponse(BaseModel):
    transaction: TransactionRead
    checked_items_count: int
    new_bank_balance: float


class WeeklyDayBreakdownItem(BaseModel):
    date: date
    day_of_week: int
    day_label: str
    total_spent: float
    food_spent: float
    planned_meals_cost: float
    planned_meals_count: int


class WeeklyFoodKPI(BaseModel):
    food_weekly_limit: Optional[float] = None
    actual_food_spent: float = 0.0
    planned_meals_count: int = 0
    covered_slots_count: int = 0
    total_slots: int = 21
    unplanned_slots_count: int = 21
    prepared_meals_count: int = 0
    crous_meals_count: int = 0
    home_meals_count: int = 0
    out_meals_count: int = 0
    skip_meals_count: int = 0
    planned_home_meals_cost: float = 0.0
    planned_out_and_crous_cost: float = 0.0
    planned_meals_total_cost: float = 0.0
    shopping_list_total: float = 0.0
    shopping_checked_total: float = 0.0
    shopping_items_count: int = 0
    shopping_checked_count: int = 0
    projected_week_food_cost: float = 0.0
    average_planned_meal_cost: float = 0.0
    remaining_vs_actual: Optional[float] = None
    remaining_vs_projected: Optional[float] = None
    max_cost_per_unplanned_meal: Optional[float] = None


class WeeklyOverviewResponse(BaseModel):
    week_start: date
    week_end: date
    is_current_week: bool
    days_remaining_in_week: int
    weekly_budgets: List[WeeklyBudgetRead]
    daily_breakdown: List[WeeklyDayBreakdownItem]
    meals: List[MealPlanEntryRead]
    shopping_items: List[WeeklyShoppingItemRead]
    food_kpi: WeeklyFoodKPI



