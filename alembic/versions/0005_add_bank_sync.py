"""Open Banking sync: bank_connections, account/transaction external links, provider settings

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-14 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "bank_connections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("provider", sa.String(), nullable=False, server_default="enablebanking"),
        sa.Column("aspsp_name", sa.String(), nullable=False),
        sa.Column("aspsp_country", sa.String(), nullable=False, server_default="FR"),
        sa.Column("state", sa.String(), nullable=True),
        sa.Column("session_id", sa.String(), nullable=True),
        sa.Column("status", sa.String(), nullable=False, server_default="pending"),
        sa.Column("valid_until", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("last_sync_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.String(), nullable=True),
    )
    op.create_index("ix_bank_connections_id", "bank_connections", ["id"])
    op.create_index("ix_bank_connections_state", "bank_connections", ["state"], unique=True)

    with op.batch_alter_table("accounts", schema=None) as batch_op:
        batch_op.add_column(sa.Column("bank_connection_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("last_synced_at", sa.DateTime(), nullable=True))
        batch_op.create_index("ix_accounts_bank_connection_id", ["bank_connection_id"])
        batch_op.create_foreign_key(
            "fk_accounts_bank_connection_id", "bank_connections", ["bank_connection_id"], ["id"]
        )

    with op.batch_alter_table("transactions", schema=None) as batch_op:
        batch_op.add_column(sa.Column("external_id", sa.String(), nullable=True))
        batch_op.create_index("ix_transactions_external_id", ["external_id"])

    with op.batch_alter_table("budget_settings", schema=None) as batch_op:
        batch_op.add_column(sa.Column("bank_app_id", sa.String(), nullable=True))
        batch_op.add_column(sa.Column("bank_private_key", sa.String(), nullable=True))
        batch_op.add_column(sa.Column("bank_redirect_url", sa.String(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("budget_settings", schema=None) as batch_op:
        batch_op.drop_column("bank_redirect_url")
        batch_op.drop_column("bank_private_key")
        batch_op.drop_column("bank_app_id")
    with op.batch_alter_table("transactions", schema=None) as batch_op:
        batch_op.drop_index("ix_transactions_external_id")
        batch_op.drop_column("external_id")
    with op.batch_alter_table("accounts", schema=None) as batch_op:
        batch_op.drop_constraint("fk_accounts_bank_connection_id", type_="foreignkey")
        batch_op.drop_index("ix_accounts_bank_connection_id")
        batch_op.drop_column("last_synced_at")
        batch_op.drop_column("bank_connection_id")
    op.drop_table("bank_connections")
