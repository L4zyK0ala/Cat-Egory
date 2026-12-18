"""decisions on outside names: the Türkiye ad and tracker lists

A person decides which outside names Türkiye's sites load are ads or trackers (backend/app/adtech.py). Only
these decisions publish anything; the measurement in third_party_hosts stays internal.

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-18
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0023"
down_revision: Union[str, Sequence[str], None] = "0022"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "adtech_hosts",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("name", sa.String(length=253), nullable=False),
        sa.Column("registrable", sa.String(length=253), nullable=False),
        sa.Column("scope", sa.String(length=16), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("evidence", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"),
                  nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("scope IN ('registrable', 'host')", name=op.f("ck_adtech_hosts_scope_value")),
        sa.CheckConstraint("kind IN ('ads', 'tracking', 'popunder', 'infrastructure', 'ignore')",
                           name=op.f("ck_adtech_hosts_kind_value")),
        sa.CheckConstraint("status IN ('listed', 'rejected', 'withdrawn')", name=op.f("ck_adtech_hosts_status_value")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_adtech_hosts")),
        sa.UniqueConstraint("name", name=op.f("uq_adtech_hosts_name")),
    )
    op.create_index(op.f("ix_adtech_hosts_registrable"), "adtech_hosts", ["registrable"])
    op.create_index("ix_adtech_hosts_status_kind", "adtech_hosts", ["status", "kind"])


def downgrade() -> None:
    op.drop_index("ix_adtech_hosts_status_kind", table_name="adtech_hosts")
    op.drop_index(op.f("ix_adtech_hosts_registrable"), table_name="adtech_hosts")
    op.drop_table("adtech_hosts")
