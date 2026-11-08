from datetime import date
from sqlalchemy import Boolean, Column, Date, Float, Integer, String
from app.database import Base


class Transaction(Base):
    __tablename__ = "transactions"

    id = Column(Integer, primary_key=True, index=True)
    date = Column(Date, default=date.today, nullable=False)
    raw_text = Column(String, nullable=False)
    clean_merchant = Column(String, nullable=False)
    amount = Column(Float, nullable=False)
    category = Column(String, nullable=False)
    is_recurring = Column(Boolean, default=False, nullable=False)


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

