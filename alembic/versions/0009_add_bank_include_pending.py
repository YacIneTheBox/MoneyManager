"""Add bank_include_pending toggle to budget_settings

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-10 09:50:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0009"
down_revision: Union[str, None] = "0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    settings_cols = {c["name"] for c in inspector.get_columns("budget_settings")}
    if "bank_include_pending" not in settings_cols:
        op.add_column(
            "budget_settings",
            sa.Column("bank_include_pending", sa.Boolean(), nullable=False, server_default="0"),
        )


def downgrade() -> None:
    with op.batch_alter_table("budget_settings") as batch_op:
        batch_op.drop_column("bank_include_pending")
