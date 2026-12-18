"""automatic decisions on outside names: who decided, the audit, and every probe and model judgement

backend/app/adtech_auto.py: a model judges a candidate, a breakage test on real sites confirms, a person audits
weekly random samples.

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-18
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0024"
down_revision: Union[str, Sequence[str], None] = "0023"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("adtech_hosts", sa.Column("origin", sa.String(length=8), server_default="person", nullable=False))
    op.add_column("adtech_hosts", sa.Column("confidence", sa.Numeric(precision=4, scale=3), nullable=True))
    op.add_column("adtech_hosts", sa.Column("audit_verdict", sa.String(length=8), nullable=True))
    op.add_column("adtech_hosts", sa.Column("audited_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(op.f("ck_adtech_hosts_origin_value"), "adtech_hosts", "origin IN ('person', 'auto')")
    op.create_check_constraint(op.f("ck_adtech_hosts_audit_value"), "adtech_hosts",
                               "audit_verdict IS NULL OR audit_verdict IN ('right', 'wrong')")
    op.create_table(
        "adtech_judgements",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("name", sa.String(length=253), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("probe", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"),
                  nullable=False),
        sa.Column("breakage", sa.String(length=16), nullable=True),
        sa.Column("ads_txt_sites", sa.Integer(), nullable=True),
        sa.Column("provider", sa.String(length=32), nullable=True),
        sa.Column("model", sa.String(length=128), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("cached_input_tokens", sa.Integer(), nullable=True),
        sa.Column("ai_kind", sa.String(length=16), nullable=True),
        sa.Column("ai_confidence", sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column("ai_reason", sa.String(length=500), nullable=True),
        sa.Column("outcome", sa.String(length=16), nullable=True),
        sa.Column("error", sa.String(length=300), nullable=True),
        sa.CheckConstraint("status IN ('probing', 'judged', 'failed')", name=op.f("ck_adtech_judgements_status_value")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_adtech_judgements")),
    )
    op.create_index(op.f("ix_adtech_judgements_name"), "adtech_judgements", ["name"])
    op.create_index("ix_adtech_judgements_status_created", "adtech_judgements", ["status", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_adtech_judgements_status_created", table_name="adtech_judgements")
    op.drop_index(op.f("ix_adtech_judgements_name"), table_name="adtech_judgements")
    op.drop_table("adtech_judgements")
    op.drop_constraint(op.f("ck_adtech_hosts_audit_value"), "adtech_hosts", type_="check")
    op.drop_constraint(op.f("ck_adtech_hosts_origin_value"), "adtech_hosts", type_="check")
    for column in ("audited_at", "audit_verdict", "confidence", "origin"):
        op.drop_column("adtech_hosts", column)
