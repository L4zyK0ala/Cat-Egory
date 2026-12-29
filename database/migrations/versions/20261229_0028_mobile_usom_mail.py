"""which mail told the national CERT about a broken-into site

threats/mobile.py.

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-29
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0028"
down_revision: Union[str, Sequence[str], None] = "0027"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NAME = "fk_mobile_sightings_usom_mail_id_usom_mails"


def upgrade() -> None:
    op.add_column("mobile_sightings", sa.Column("usom_mail_id", sa.BigInteger(), nullable=True))
    op.create_foreign_key(op.f(NAME), "mobile_sightings", "usom_mails", ["usom_mail_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    op.drop_constraint(op.f(NAME), "mobile_sightings", type_="foreignkey")
    op.drop_column("mobile_sightings", "usom_mail_id")
