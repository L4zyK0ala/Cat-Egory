"""add structural page features to training_examples for Yas Mama v2

Revision ID: 0018
Revises: 0017
Create Date: 2026-11-29
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0018"
down_revision: Union[str, Sequence[str], None] = "0017"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("training_examples", sa.Column("path", sa.String(length=300), nullable=True))
    op.add_column("training_examples", sa.Column("og_type", sa.String(length=64), nullable=True))
    op.add_column("training_examples", sa.Column("og_site_name", sa.String(length=200), nullable=True))
    op.add_column("training_examples", sa.Column("language", sa.String(length=16), nullable=True))
    op.add_column("training_examples", sa.Column("word_count", sa.Integer(), nullable=True))
    op.add_column("training_examples", sa.Column("link_count", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("training_examples", "link_count")
    op.drop_column("training_examples", "word_count")
    op.drop_column("training_examples", "language")
    op.drop_column("training_examples", "og_site_name")
    op.drop_column("training_examples", "og_type")
    op.drop_column("training_examples", "path")
