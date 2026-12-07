"""record how many input tokens the gateway read from its prompt cache

EVREN reads a request's opening tokens from its cache when they match an earlier request; those count 3 % against
the daily token limit. ``input_tokens`` stays the full prompt size; ``cached_input_tokens`` is the cached part, or
NULL when the gateway did not say.

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-07
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0020"
down_revision: Union[str, Sequence[str], None] = "0019"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = ("ai_predictions", "model_comparisons")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column("cached_input_tokens", sa.Integer(), nullable=True))


def downgrade() -> None:
    for table in TABLES:
        op.drop_column(table, "cached_input_tokens")
