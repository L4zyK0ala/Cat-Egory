"""attacks learned from published research, and a visitor's warning on a broken-into site

threats/reports.py and threats/mobile.py.

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0029"
down_revision: Union[str, Sequence[str], None] = "0028"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "threat_reports",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("feed", sa.String(length=40), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("title", sa.String(length=310), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="new", nullable=False),
        sa.Column("platforms", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("family", sa.String(length=60), nullable=True),
        sa.Column("attempts", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column("error", sa.String(length=300), nullable=True),
        sa.Column("provider", sa.String(length=32), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("cached_input_tokens", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status IN ('new', 'read', 'other', 'failed')", name=op.f("ck_threat_reports_status_value")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_threat_reports")),
        sa.UniqueConstraint("url", name=op.f("uq_threat_reports_url")),
    )
    op.create_index("ix_threat_reports_status", "threat_reports", ["status", "published_at"])
    op.create_table(
        "learned_traces",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("host", sa.String(length=253), nullable=False),
        sa.Column("family", sa.String(length=60), nullable=True),
        sa.Column("report_id", sa.BigInteger(), nullable=True),
        sa.Column("refused", sa.String(length=100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["report_id"], ["threat_reports.id"], name=op.f("fk_learned_traces_report_id_threat_reports"),
                                ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_learned_traces")),
        sa.UniqueConstraint("host", name=op.f("uq_learned_traces_host")),
    )
    op.add_column("mobile_sightings", sa.Column("warned_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("mobile_sightings", "warned_at")
    op.drop_table("learned_traces")
    op.drop_index("ix_threat_reports_status", table_name="threat_reports")
    op.drop_table("threat_reports")
