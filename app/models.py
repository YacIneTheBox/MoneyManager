from datetime import date, datetime
from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from app.database import Base

# Types de comptes ; les comptes "courants" alimentent le moteur budgétaire par défaut
ACCOUNT_TYPES = ("checking", "savings", "livret_a", "ldds", "pel", "investment", "cash", "other")
BUDGET_ACCOUNT_TYPES = ("checking", "cash")


class Account(Base):
    __tablename__ = "accounts"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    type = Column(String, default="checking", nullable=False)
    institution = Column(String, nullable=True, default=None)
    balance = Column(Float, default=0.0, nullable=False)
    currency = Column(String, default="EUR", nullable=False)
    # Inclus dans le calcul du budget quotidien (solde disponible + dépenses du cycle)
    include_in_budget = Column(Boolean, default=True, nullable=False)
    # Compte par défaut des nouvelles opérations (un seul compte principal)
    is_primary = Column(Boolean, default=False, nullable=False)
    is_archived = Column(Boolean, default=False, nullable=False)
    # Identifiant chez l'agrégateur Open Banking (synchronisation bancaire, Phase 2)
    external_id = Column(String, nullable=True, default=None, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    bank_connection_id = Column(Integer, ForeignKey("bank_connections.id"), nullable=True, index=True)
    last_synced_at = Column(DateTime, nullable=True, default=None)


class BankConnection(Base):
    """Consentement DSP2 auprès d'une banque (via l'agrégateur Open Banking)."""

    __tablename__ = "bank_connections"

    id = Column(Integer, primary_key=True, index=True)
    provider = Column(String, default="enablebanking", nullable=False)
    aspsp_name = Column(String, nullable=False)
    aspsp_country = Column(String, default="FR", nullable=False)
    # Jeton anti-CSRF à usage unique du retour d'autorisation
    state = Column(String, unique=True, index=True, nullable=True)
    session_id = Column(String, nullable=True, default=None)
    # pending | active | expired | error | revoked
    status = Column(String, default="pending", nullable=False)
    valid_until = Column(DateTime, nullable=True, default=None)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    last_sync_at = Column(DateTime, nullable=True, default=None)
    last_error = Column(String, nullable=True, default=None)


class AccountTransfer(Base):
    """Virement interne entre deux comptes : n'est pas une dépense, ne fausse pas la médiane."""

    __tablename__ = "account_transfers"

    id = Column(Integer, primary_key=True, index=True)
    date = Column(Date, default=date.today, nullable=False)
    from_account_id = Column(Integer, ForeignKey("accounts.id"), nullable=False, index=True)
    to_account_id = Column(Integer, ForeignKey("accounts.id"), nullable=False, index=True)
    amount = Column(Float, nullable=False)
    label = Column(String, nullable=True, default=None)


class Transaction(Base):
    __tablename__ = "transactions"

    id = Column(Integer, primary_key=True, index=True)
    date = Column(Date, default=date.today, nullable=False)
    raw_text = Column(String, nullable=False)
    clean_merchant = Column(String, nullable=False)
    amount = Column(Float, nullable=False)
    category = Column(String, nullable=False)
    is_recurring = Column(Boolean, default=False, nullable=False)
    # NULL = compte principal (rétrocompatibilité)
    account_id = Column(Integer, ForeignKey("accounts.id"), nullable=True, index=True)
    # Identifiant bancaire (synchronisation Open Banking) : évite les doublons entre synchronisations
    external_id = Column(String, nullable=True, default=None, index=True)
    # Portée budgétaire : l'opération reste dans l'historique et le solde, mais peut être
    # exclue de tout cycle, ou comptée dans un autre cycle que celui de sa date réelle.
    exclude_from_budget = Column(Boolean, default=False, nullable=False, server_default="0")
    budget_date = Column(Date, nullable=True, default=None)


class BalanceSnapshot(Base):
    """Solde budgétaire relevé en fin de journée : construit l'historique réel du compte."""

    __tablename__ = "balance_snapshots"

    date = Column(Date, primary_key=True)
    balance = Column(Float, nullable=False)


class EventCostCache(Base):
    __tablename__ = "event_cost_cache"

    id = Column(Integer, primary_key=True, index=True)
    event_title = Column(String, unique=True, index=True, nullable=False)
    estimated_cost = Column(Float, default=0.0, nullable=False)


class CalendarEvent(Base):
    __tablename__ = "calendar_events"

    id = Column(Integer, primary_key=True, index=True)
    uid = Column(String, unique=True, index=True, nullable=True)
    title = Column(String, nullable=False)
    date = Column(Date, nullable=False, index=True)
    estimated_cost = Column(Float, default=0.0, nullable=False)


class MerchantRule(Base):
    __tablename__ = "merchant_rules"

    id = Column(Integer, primary_key=True, index=True)
    merchant_key = Column(String, unique=True, index=True, nullable=False)
    clean_merchant = Column(String, nullable=False)
    category = Column(String, nullable=False)
    is_recurring = Column(Boolean, default=False, nullable=False)


class FixedBill(Base):
    __tablename__ = "fixed_bills"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    amount = Column(Float, nullable=False)
    category = Column(String, default="Utilities", nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)


class SavingsGoal(Base):
    __tablename__ = "savings_goals"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    target_amount = Column(Float, nullable=False)
    current_saved = Column(Float, default=0.0, nullable=False)


class CategoryBudget(Base):
    """Plafond d'enveloppe mensuel par catégorie de dépense."""

    __tablename__ = "category_budgets"

    id = Column(Integer, primary_key=True, index=True)
    category = Column(String, unique=True, index=True, nullable=False)
    monthly_limit = Column(Float, nullable=False)


class WeeklyBudget(Base):
    """Plafond hebdomadaire (semaine ISO lundi-dimanche) pour ALL, FOOD ou une catégorie."""

    __tablename__ = "weekly_budgets"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    category = Column(String, default="FOOD", nullable=False, index=True)
    weekly_limit = Column(Float, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False, server_default="1")


class MealPlanEntry(Base):
    """Repas planifié sur un créneau (semaine ISO, jour 0=Lundi..6=Dimanche, matin/midi/soir)."""

    __tablename__ = "meal_plan_entries"
    __table_args__ = (
        UniqueConstraint("week_start", "day_of_week", "slot", name="uq_meal_plan_week_day_slot"),
    )

    id = Column(Integer, primary_key=True, index=True)
    week_start = Column(Date, nullable=False, index=True)
    day_of_week = Column(Integer, nullable=False)
    slot = Column(String, nullable=False)
    meal_name = Column(String, nullable=False)
    meal_type = Column(String, default="home", nullable=False, server_default="home")
    estimated_cost = Column(Float, default=0.0, nullable=False, server_default="0")
    ingredients = Column(String, nullable=True, default=None)
    is_prepared = Column(Boolean, default=False, nullable=False, server_default="0")


class WeeklyShoppingItem(Base):
    """Article de la liste de courses hebdomadaire."""

    __tablename__ = "weekly_shopping_items"

    id = Column(Integer, primary_key=True, index=True)
    week_start = Column(Date, nullable=False, index=True)
    name = Column(String, nullable=False)
    quantity = Column(String, nullable=True, default=None)
    estimated_price = Column(Float, default=0.0, nullable=False, server_default="0")
    is_checked = Column(Boolean, default=False, nullable=False, server_default="0")
    source_meal = Column(String, nullable=True, default=None)


class BudgetSettings(Base):
    __tablename__ = "budget_settings"

    id = Column(Integer, primary_key=True, index=True)
    current_bank_balance = Column(Float, default=1500.0, nullable=False)
    monthly_income = Column(Float, default=2000.0, nullable=False)
    savings_target_percent = Column(Float, default=20.0, nullable=False)
    fixed_bills = Column(Float, default=800.0, nullable=False)
    payday_day = Column(Integer, default=1, nullable=False)
    rollover_mode = Column(String, default="smooth", nullable=False)
    round_up_savings_enabled = Column(Boolean, default=True, nullable=False)
    preferred_llm_model = Column(String, default="qwen2.5:7b-instruct", nullable=False)
    preferred_vision_model = Column(String, default="gemma4:e2b", nullable=False)
    vault_password_hash = Column(String, nullable=True, default=None)
    vault_salt = Column(String, nullable=True, default=None)
    vault_pin_enabled = Column(Boolean, default=False, nullable=False)
    # Fournisseur IA : "ollama" (local) ou cloud compatible OpenAI (openai, groq, mistral, custom).
    # La clé API est protégée par le chiffrement SQLCipher de la base et n'est jamais renvoyée par l'API.
    ai_provider = Column(String, default="ollama", nullable=False)
    ai_api_base_url = Column(String, nullable=True, default=None)
    ai_api_key = Column(String, nullable=True, default=None)
    ai_text_model = Column(String, nullable=True, default=None)
    ai_vision_model = Column(String, nullable=True, default=None)
    # Synchronisation bancaire (Enable Banking). Clé privée protégée par SQLCipher, jamais renvoyée.
    bank_app_id = Column(String, nullable=True, default=None)
    bank_private_key = Column(String, nullable=True, default=None)
    bank_redirect_url = Column(String, nullable=True, default=None)
    bank_include_pending = Column(Boolean, default=False, nullable=False, server_default="0")
    onboarding_completed = Column(Boolean, default=False, nullable=False, server_default="0")
    auto_lock_minutes = Column(Integer, default=0, nullable=False, server_default="0")



# ---------------------------------------------------------------------------
# Cohérence de l'historique du solde
# ---------------------------------------------------------------------------
from sqlalchemy import event, inspect as sa_inspect  # noqa: E402
from sqlalchemy.orm import Session as _Session  # noqa: E402

_BALANCE_FIELDS = ("date", "amount", "account_id", "from_account_id", "to_account_id")


@event.listens_for(_Session, "before_flush")
def _invalidate_stale_balance_snapshots(session, flush_context, instances):
    """
    Une opération ou un virement daté du passé (saisi après coup, importé par la banque, modifié
    ou supprimé) rend faux les relevés de solde pris depuis cette date : on les écarte, et
    l'historique est alors reconstitué à partir des opérations. Le relevé du jour est réécrit
    à chaque changement de solde.
    """
    affected = []
    for obj in list(session.new) + list(session.deleted):
        if isinstance(obj, (Transaction, AccountTransfer)) and obj.date:
            affected.append(obj.date)
    for obj in session.dirty:
        if not isinstance(obj, (Transaction, AccountTransfer)):
            continue
        state = sa_inspect(obj)
        changed = [f for f in _BALANCE_FIELDS if f in state.attrs and state.attrs[f].history.has_changes()]
        if changed:
            affected.append(obj.date)
            affected.extend(d for d in state.attrs["date"].history.deleted if d)
    if not affected:
        return
    since = min(affected)
    import sys as _sys
    _main_mod = _sys.modules.get("app.main")
    current_today = _main_mod.date.today() if _main_mod and hasattr(_main_mod, "date") else date.today()
    if since >= current_today:
        return
    session.query(BalanceSnapshot).filter(
        BalanceSnapshot.date >= since, BalanceSnapshot.date < current_today
    ).delete(synchronize_session="fetch")
