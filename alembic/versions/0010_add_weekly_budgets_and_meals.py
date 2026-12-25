"""Add weekly_budgets, meal_plan_entries, and weekly_shopping_items tables

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-25 19:35:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0010"
down_revision: Union[str, None] = "0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = inspector.get_table_names()

    if "weekly_budgets" not in tables:
        op.create_table(
            "weekly_budgets",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("name", sa.String(), nullable=False),
            sa.Column("category", sa.String(), nullable=False, server_default="FOOD", index=True),
            sa.Column("weekly_limit", sa.Float(), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default="1"),
        )

    if "meal_plan_entries" not in tables:
        op.create_table(
            "meal_plan_entries",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("week_start", sa.Date(), nullable=False, index=True),
            sa.Column("day_of_week", sa.Integer(), nullable=False),
            sa.Column("slot", sa.String(), nullable=False),
            sa.Column("meal_name", sa.String(), nullable=False),
            sa.Column("meal_type", sa.String(), nullable=False, server_default="home"),
            sa.Column("estimated_cost", sa.Float(), nullable=False, server_default="0"),
            sa.Column("ingredients", sa.String(), nullable=True),
            sa.Column("is_prepared", sa.Boolean(), nullable=False, server_default="0"),
            sa.UniqueConstraint(
                "week_start", "day_of_week", "slot", name="uq_meal_plan_week_day_slot"
            ),
        )

    if "weekly_shopping_items" not in tables:
        op.create_table(
            "weekly_shopping_items",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("week_start", sa.Date(), nullable=False, index=True),
            sa.Column("name", sa.String(), nullable=False),
            sa.Column("quantity", sa.String(), nullable=True),
            sa.Column("estimated_price", sa.Float(), nullable=False, server_default="0"),
            sa.Column("is_checked", sa.Boolean(), nullable=False, server_default="0"),
            sa.Column("source_meal", sa.String(), nullable=True),
        )


def downgrade() -> None:
    op.drop_table("weekly_shopping_items")
    op.drop_table("meal_plan_entries")
    op.drop_table("weekly_budgets")
