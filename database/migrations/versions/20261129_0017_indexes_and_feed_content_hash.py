"""indexes for scan_jobs.finished_at and ai_predictions.created_at, plus feed_releases.content_sha256

Revision ID: 0017
Revises: 0016
Create Date: 2026-11-29
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0017"
down_revision: Union[str, Sequence[str], None] = "0016"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index("ix_scan_jobs_finished_at", "scan_jobs", ["finished_at"],
                    postgresql_where=sa.text("finished_at IS NOT NULL"))
    op.create_index("ix_ai_predictions_created_at", "ai_predictions", ["created_at"])
    op.add_column("feed_releases", sa.Column("content_sha256", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("feed_releases", "content_sha256")
    op.drop_index("ix_ai_predictions_created_at", table_name="ai_predictions")
    op.drop_index("ix_scan_jobs_finished_at", table_name="scan_jobs")
