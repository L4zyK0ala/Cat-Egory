"""the model's opinion on a community category submission

A category correction, a wrong/missing category report or a confirmation gets the model's view of the site's
latest page before a moderator decides (backend/app/community_tasks.py). NULL until it has been asked.

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-09
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0021"
down_revision: Union[str, Sequence[str], None] = "0020"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("community_submissions", sa.Column("model_opinion", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("community_submissions", "model_opinion")
