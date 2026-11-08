"""Initial schema representing Aura Money v0.6.0 tables

Revision ID: 0001
Revises: 
Create Date: 2026-11-08 18:37:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "transactions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("raw_text", sa.String(), nullable=False),
        sa.Column("clean_merchant", sa.String(), nullable=False),
        sa.Column("amount", sa.Float(), nullable=False),
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("is_recurring", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_transactions_id"), "transactions", ["id"], unique=False)

    op.create_table(
        "event_cost_cache",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("event_title", sa.String(), nullable=False),
        sa.Column("estimated_cost", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_event_cost_cache_event_title"), "event_cost_cache", ["event_title"], unique=True)
    op.create_index(op.f("ix_event_cost_cache_id"), "event_cost_cache", ["id"], unique=False)

    op.create_table(
        "calendar_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("uid", sa.String(), nullable=True),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("estimated_cost", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_calendar_events_date"), "calendar_events", ["date"], unique=False)
    op.create_index(op.f("ix_calendar_events_id"), "calendar_events", ["id"], unique=False)
    op.create_index(op.f("ix_calendar_events_uid"), "calendar_events", ["uid"], unique=True)

    op.create_table(
        "merchant_rules",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("merchant_key", sa.String(), nullable=False),
        sa.Column("clean_merchant", sa.String(), nullable=False),
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("is_recurring", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_merchant_rules_id"), "merchant_rules", ["id"], unique=False)
    op.create_index(op.f("ix_merchant_rules_merchant_key"), "merchant_rules", ["merchant_key"], unique=True)

    op.create_table(
        "fixed_bills",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("amount", sa.Float(), nullable=False),
        sa.Column("category", sa.String(), nullable=False, server_default=sa.text("'Utilities'")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_fixed_bills_id"), "fixed_bills", ["id"], unique=False)

    op.create_table(
        "savings_goals",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("target_amount", sa.Float(), nullable=False),
        sa.Column("current_saved", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_savings_goals_id"), "savings_goals", ["id"], unique=False)

    op.create_table(
        "budget_settings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("current_bank_balance", sa.Float(), nullable=False, server_default=sa.text("1500.0")),
        sa.Column("monthly_income", sa.Float(), nullable=False, server_default=sa.text("2000.0")),
        sa.Column("savings_target_percent", sa.Float(), nullable=False, server_default=sa.text("20.0")),
        sa.Column("fixed_bills", sa.Float(), nullable=False, server_default=sa.text("800.0")),
        sa.Column("payday_day", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("rollover_mode", sa.String(), nullable=False, server_default=sa.text("'smooth'")),
        sa.Column("round_up_savings_enabled", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("preferred_llm_model", sa.String(), nullable=False, server_default=sa.text("'qwen2.5:7b-instruct'")),
        sa.Column("preferred_vision_model", sa.String(), nullable=False, server_default=sa.text("'gemma4:e2b'")),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_budget_settings_id"), "budget_settings", ["id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_budget_settings_id"), table_name="budget_settings")
    op.drop_table("budget_settings")
    op.drop_index(op.f("ix_savings_goals_id"), table_name="savings_goals")
    op.drop_table("savings_goals")
    op.drop_index(op.f("ix_fixed_bills_id"), table_name="fixed_bills")
    op.drop_table("fixed_bills")
    op.drop_index(op.f("ix_merchant_rules_merchant_key"), table_name="merchant_rules")
    op.drop_index(op.f("ix_merchant_rules_id"), table_name="merchant_rules")
    op.drop_table("merchant_rules")
    op.drop_index(op.f("ix_calendar_events_uid"), table_name="calendar_events")
    op.drop_index(op.f("ix_calendar_events_id"), table_name="calendar_events")
    op.drop_index(op.f("ix_calendar_events_date"), table_name="calendar_events")
    op.drop_table("calendar_events")
    op.drop_index(op.f("ix_event_cost_cache_id"), table_name="event_cost_cache")
    op.drop_index(op.f("ix_event_cost_cache_event_title"), table_name="event_cost_cache")
    op.drop_table("event_cost_cache")
    op.drop_index(op.f("ix_transactions_id"), table_name="transactions")
    op.drop_table("transactions")
