"""Add Aura Vault security columns to budget_settings

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-08 18:38:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("budget_settings", schema=None) as batch_op:
        batch_op.add_column(sa.Column("vault_password_hash", sa.String(), nullable=True))
        batch_op.add_column(sa.Column("vault_salt", sa.String(), nullable=True))
        batch_op.add_column(
            sa.Column("vault_pin_enabled", sa.Boolean(), nullable=False, server_default=sa.text("0"))
        )


def downgrade() -> None:
    with op.batch_alter_table("budget_settings", schema=None) as batch_op:
        batch_op.drop_column("vault_pin_enabled")
        batch_op.drop_column("vault_salt")
        batch_op.drop_column("vault_password_hash")
