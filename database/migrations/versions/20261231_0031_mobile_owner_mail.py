"""which mail told the owner of a broken-into site

threats/mobile.py.

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-31
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: Union[str, Sequence[str], None] = "0030"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NAME = "fk_mobile_sightings_owner_mail_id_usom_mails"


def upgrade() -> None:
    op.add_column("mobile_sightings", sa.Column("owner_mail_id", sa.BigInteger(), nullable=True))
    op.create_foreign_key(op.f(NAME), "mobile_sightings", "usom_mails", ["owner_mail_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    op.drop_constraint(op.f(NAME), "mobile_sightings", type_="foreignkey")
    op.drop_column("mobile_sightings", "owner_mail_id")
