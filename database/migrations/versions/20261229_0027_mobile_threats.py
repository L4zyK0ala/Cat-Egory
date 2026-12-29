"""dangers to phones: kit traces on scanned sites, fake Android apps, and outside names that spread suddenly

threats/mobile.py.

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-29
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0027"
down_revision: Union[str, Sequence[str], None] = "0026"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _when(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=None if nullable else sa.text("now()"),
                     nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "mobile_sightings",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("domain_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("mark", sa.String(length=120), nullable=False),
        sa.Column("family", sa.String(length=40), nullable=True),
        sa.Column("detail", sa.String(length=300), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="open", nullable=False),
        _when("first_seen", False), _when("last_seen", False), _when("gone_at"), _when("decided_at"),
        sa.Column("decided_by_id", sa.BigInteger(), nullable=True),
        sa.CheckConstraint("kind IN ('trace', 'app', 'attacker')", name=op.f("ck_mobile_sightings_kind_value")),
        sa.CheckConstraint("status IN ('open', 'notified', 'false_alarm')", name=op.f("ck_mobile_sightings_status_value")),
        sa.ForeignKeyConstraint(["domain_id"], ["domains.id"], name=op.f("fk_mobile_sightings_domain_id_domains"),
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["decided_by_id"], ["users.id"], name=op.f("fk_mobile_sightings_decided_by_id_users"),
                                ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_mobile_sightings")),
        sa.UniqueConstraint("domain_id", "kind", "mark", name=op.f("uq_mobile_sightings_domain_id_kind_mark")),
    )
    op.create_index("ix_mobile_sightings_kind_status", "mobile_sightings", ["kind", "status"])
    op.create_table(
        "spreading_hosts",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("registrable", sa.String(length=253), nullable=False),
        sa.Column("gained", sa.Integer(), nullable=False),
        sa.Column("sites", sa.Integer(), nullable=False),
        sa.Column("examples", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"),
                  nullable=False),
        sa.Column("corroborated", sa.String(length=200), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="open", nullable=False),
        _when("first_seen", False), _when("updated_at", False), _when("decided_at"),
        sa.Column("decided_by_id", sa.BigInteger(), nullable=True),
        sa.CheckConstraint("status IN ('open', 'attacker', 'harmless')", name=op.f("ck_spreading_hosts_status_value")),
        sa.ForeignKeyConstraint(["decided_by_id"], ["users.id"], name=op.f("fk_spreading_hosts_decided_by_id_users"),
                                ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_spreading_hosts")),
        sa.UniqueConstraint("registrable", name=op.f("uq_spreading_hosts_registrable")),
    )


def downgrade() -> None:
    op.drop_table("spreading_hosts")
    op.drop_index("ix_mobile_sightings_kind_status", table_name="mobile_sightings")
    op.drop_table("mobile_sightings")
