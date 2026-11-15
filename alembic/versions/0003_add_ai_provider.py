"""Add external AI provider settings to budget_settings

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-14 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("budget_settings", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("ai_provider", sa.String(), nullable=False, server_default="ollama")
        )
        batch_op.add_column(sa.Column("ai_api_base_url", sa.String(), nullable=True))
        batch_op.add_column(sa.Column("ai_api_key", sa.String(), nullable=True))
        batch_op.add_column(sa.Column("ai_text_model", sa.String(), nullable=True))
        batch_op.add_column(sa.Column("ai_vision_model", sa.String(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("budget_settings", schema=None) as batch_op:
        batch_op.drop_column("ai_vision_model")
        batch_op.drop_column("ai_text_model")
        batch_op.drop_column("ai_api_key")
        batch_op.drop_column("ai_api_base_url")
        batch_op.drop_column("ai_provider")
