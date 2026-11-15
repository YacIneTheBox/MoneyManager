"""Multi-account support: accounts, account_transfers, transactions.account_id

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-14 12:00:00.000000

Crée un compte « Compte courant » principal portant le solde actuel et y rattache
toutes les transactions existantes (aucune perte de données).
"""
from datetime import datetime
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "accounts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("type", sa.String(), nullable=False, server_default="checking"),
        sa.Column("institution", sa.String(), nullable=True),
        sa.Column("balance", sa.Float(), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(), nullable=False, server_default="EUR"),
        sa.Column("include_in_budget", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("external_id", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_accounts_id", "accounts", ["id"])
    op.create_index("ix_accounts_external_id", "accounts", ["external_id"])

    op.create_table(
        "account_transfers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("from_account_id", sa.Integer(), sa.ForeignKey("accounts.id"), nullable=False),
        sa.Column("to_account_id", sa.Integer(), sa.ForeignKey("accounts.id"), nullable=False),
        sa.Column("amount", sa.Float(), nullable=False),
        sa.Column("label", sa.String(), nullable=True),
    )
    op.create_index("ix_account_transfers_id", "account_transfers", ["id"])
    op.create_index("ix_account_transfers_from_account_id", "account_transfers", ["from_account_id"])
    op.create_index("ix_account_transfers_to_account_id", "account_transfers", ["to_account_id"])

    with op.batch_alter_table("transactions", schema=None) as batch_op:
        batch_op.add_column(sa.Column("account_id", sa.Integer(), nullable=True))
        batch_op.create_index("ix_transactions_account_id", ["account_id"])
        batch_op.create_foreign_key("fk_transactions_account_id", "accounts", ["account_id"], ["id"])

    # Migration des données : le solde unique devient le compte courant principal
    conn = op.get_bind()
    row = conn.execute(sa.text("SELECT current_bank_balance FROM budget_settings LIMIT 1")).fetchone()
    tx_count = conn.execute(sa.text("SELECT count(*) FROM transactions")).scalar() or 0
    if row is None and tx_count == 0:
        return  # Installation neuve : le compte principal est créé au premier accès
    balance = float(row[0]) if row and row[0] is not None else 0.0
    conn.execute(
        sa.text(
            "INSERT INTO accounts (name, type, balance, currency, include_in_budget, is_primary, "
            "is_archived, created_at) VALUES (:name, 'checking', :balance, 'EUR', 1, 1, 0, :now)"
        ),
        {"name": "Compte courant", "balance": balance, "now": datetime.utcnow()},
    )
    account_id = conn.execute(sa.text("SELECT id FROM accounts WHERE is_primary = 1")).scalar()
    conn.execute(sa.text("UPDATE transactions SET account_id = :aid"), {"aid": account_id})


def downgrade() -> None:
    with op.batch_alter_table("transactions", schema=None) as batch_op:
        batch_op.drop_constraint("fk_transactions_account_id", type_="foreignkey")
        batch_op.drop_index("ix_transactions_account_id")
        batch_op.drop_column("account_id")
    op.drop_table("account_transfers")
    op.drop_table("accounts")
