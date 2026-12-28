"""ad and tracker names: list a tracker by the hosts sites load, not by its whole name

backend/app/adtech.py, scope ``hosts``. The pipeline listed 105 trackers whole, among them visualstudio.com for its
telemetry host. Automatic trackers whose bare name (or its www) fewer than half of their sites load become ``hosts``.

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-28
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0025"
down_revision: Union[str, Sequence[str], None] = "0024"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NAME = "ck_adtech_hosts_scope_value"


def upgrade() -> None:
    op.drop_constraint(op.f(NAME), "adtech_hosts", type_="check")
    op.create_check_constraint(op.f(NAME), "adtech_hosts", "scope IN ('registrable', 'host', 'hosts')")
    op.execute("""
        UPDATE adtech_hosts h SET scope = 'hosts'
        FROM (SELECT registrable, count(DISTINCT domain_id) AS sites,
                     count(DISTINCT domain_id) FILTER (WHERE host IN (registrable, 'www.' || registrable)) AS bare
              FROM third_party_hosts GROUP BY registrable) s
        WHERE s.registrable = h.name AND h.scope = 'registrable' AND h.origin = 'auto' AND h.kind = 'tracking'
          AND h.status = 'listed' AND s.bare * 2 < s.sites""")


def downgrade() -> None:
    op.execute("UPDATE adtech_hosts SET scope = 'registrable' WHERE scope = 'hosts'")
    op.drop_constraint(op.f(NAME), "adtech_hosts", type_="check")
    op.create_check_constraint(op.f(NAME), "adtech_hosts", "scope IN ('registrable', 'host')")
