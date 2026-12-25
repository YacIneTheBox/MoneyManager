"""Category budget envelopes and onboarding / auto-lock settings

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-24 17:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0008"
down_revision: Union[str, None] = "0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = inspector.get_table_names()

    if "category_budgets" not in tables:
        op.create_table(
            "category_budgets",
            sa.Column("id", sa.Integer(), primary_key=True, index=True),
            sa.Column("category", sa.String(), nullable=False, unique=True, index=True),
            sa.Column("monthly_limit", sa.Float(), nullable=False),
        )

    settings_cols = {c["name"] for c in inspector.get_columns("budget_settings")}
    if "onboarding_completed" not in settings_cols:
        op.add_column(
            "budget_settings",
            sa.Column("onboarding_completed", sa.Boolean(), nullable=False, server_default="0"),
        )
    if "auto_lock_minutes" not in settings_cols:
        op.add_column(
            "budget_settings",
            sa.Column("auto_lock_minutes", sa.Integer(), nullable=False, server_default="0"),
        )


def downgrade() -> None:
    with op.batch_alter_table("budget_settings") as batch_op:
        batch_op.drop_column("auto_lock_minutes")
        batch_op.drop_column("onboarding_completed")
    op.drop_table("category_budgets")
