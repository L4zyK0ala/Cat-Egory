"""ad and tracker names: a second model and repeated tests instead of a person's weekly audit

backend/app/adtech_auto.py. Whether an outside host serves ads cannot be judged by looking at it, as a site's category
can, so nobody could do the audit well and none was done. An automatic entry now needs a second model's agreement before
it is published and is tested again on other sites. The entries made before start unconfirmed (``checks`` 0).

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-29
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: Union[str, Sequence[str], None] = "0025"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_adtech_hosts_audit_value"), "adtech_hosts", type_="check")
    op.drop_column("adtech_hosts", "audited_at")
    op.drop_column("adtech_hosts", "audit_verdict")
    op.add_column("adtech_hosts", sa.Column("checks", sa.SmallInteger(), server_default="0", nullable=False))
    op.add_column("adtech_hosts", sa.Column("strikes", sa.SmallInteger(), server_default="0", nullable=False))
    op.add_column("adtech_hosts", sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("adtech_hosts", sa.Column("next_check_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("adtech_judgements", sa.Column("recheck", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column("adtech_judgements", sa.Column("second_model", sa.String(length=128), nullable=True))
    op.add_column("adtech_judgements", sa.Column("second_kind", sa.String(length=16), nullable=True))
    op.add_column("adtech_judgements", sa.Column("second_loss", sa.String(length=16), nullable=True))
    op.add_column("adtech_judgements", sa.Column("second_confidence", sa.Numeric(precision=4, scale=3), nullable=True))
    op.add_column("adtech_judgements", sa.Column("second_reason", sa.String(length=500), nullable=True))


def downgrade() -> None:
    for column in ("second_reason", "second_confidence", "second_loss", "second_kind", "second_model", "recheck"):
        op.drop_column("adtech_judgements", column)
    for column in ("next_check_at", "checked_at", "strikes", "checks"):
        op.drop_column("adtech_hosts", column)
    op.add_column("adtech_hosts", sa.Column("audit_verdict", sa.String(length=8), nullable=True))
    op.add_column("adtech_hosts", sa.Column("audited_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(op.f("ck_adtech_hosts_audit_value"), "adtech_hosts",
                               "audit_verdict IS NULL OR audit_verdict IN ('right', 'wrong')")
