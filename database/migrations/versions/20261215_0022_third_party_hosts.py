"""outside hosts scanned home pages load

Which ad networks, trackers and CDNs Türkiye's sites use, measured by the crawler (backend/app/third_party.py).
Host names and request types only; internal, never published.

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-15
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0022"
down_revision: Union[str, Sequence[str], None] = "0021"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "third_party_hosts",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("domain_id", sa.BigInteger(), nullable=False),
        sa.Column("host", sa.String(length=253), nullable=False),
        sa.Column("registrable", sa.String(length=253), nullable=False),
        sa.Column("kinds", postgresql.ARRAY(sa.String(length=16)), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("first_seen", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("last_seen", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["domain_id"], ["domains.id"], name=op.f("fk_third_party_hosts_domain_id_domains"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_third_party_hosts")),
        sa.UniqueConstraint("domain_id", "host", name=op.f("uq_third_party_hosts_domain_id_host")),
    )
    op.create_index("ix_third_party_hosts_registrable", "third_party_hosts", ["registrable", "last_seen"])


def downgrade() -> None:
    op.drop_index("ix_third_party_hosts_registrable", table_name="third_party_hosts")
    op.drop_table("third_party_hosts")
