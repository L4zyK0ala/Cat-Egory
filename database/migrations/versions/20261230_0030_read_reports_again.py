"""read research articles again: lists on GitHub and long lists were not seen the first time (threats/reports.py)

Only articles a model was asked about are put back. What was learned from them stays.

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-30
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0030"
down_revision: Union[str, Sequence[str], None] = "0029"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE threat_reports SET status = 'new', attempts = 0, error = NULL "
               "WHERE status IN ('new', 'read', 'failed') AND attempts > 0")


def downgrade() -> None:
    """Nothing to undo: the articles are simply read once more."""
