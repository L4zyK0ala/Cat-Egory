"""retire hosts seen through Microsoft Defender for Cloud Apps' rewriting proxy (x.com.tr.mcas.ms)

Such hosts are other sites' pages under the proxy's name (common/domains.REWRITING_PROXY_DOMAINS). New ones are
refused at intake since this release; this hides the ones already catalogued (inactive: out of the feeds and the
public data, history kept), cancels their queued scans and closes their open reviews. The proxies' own registrable
domains (mcas.ms, admin-mcas.ms, ...) are left as they are. Not undone on downgrade: the rows stay, only hidden.

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-03
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0019"
down_revision: Union[str, Sequence[str], None] = "0018"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# A copy of the list at the time of this migration (the module may change later; a migration must not).
PROXIES = ("mcas.ms", "admin-mcas.ms", "mcas-df.ms", "admin-mcas-df.ms",
           "mcas-gov.ms", "admin-mcas-gov.ms", "mcas-gov.us", "admin-mcas-gov.us")
COPIES = ("SELECT id FROM domains WHERE registrable_domain = ANY(:proxies) "
          "AND normalized_domain <> registrable_domain")


def upgrade() -> None:
    conn = op.get_bind()
    params = {"proxies": list(PROXIES)}
    conn.execute(sa.text(f"UPDATE scan_jobs SET status = 'cancelled', error_code = 'proxy_copy', finished_at = now() "
                         f"WHERE status = 'queued' AND domain_id IN ({COPIES})"), params)
    conn.execute(sa.text(f"UPDATE review_tasks SET status = 'skipped', decided_at = now(), "
                         f"decision_note = 'proxy copy: another site seen through Microsoft Defender for Cloud Apps' "
                         f"WHERE status IN ('open', 'in_progress') AND domain_id IN ({COPIES})"), params)
    hidden = conn.execute(sa.text(f"UPDATE domains SET is_active = false WHERE is_active AND id IN ({COPIES})"),
                          params).rowcount
    conn.execute(sa.text("INSERT INTO audit_logs (action, target_type, target_id, after) "
                         "VALUES ('domains.retire_proxy_copies', 'migration', '0019', CAST(:after AS jsonb))"),
                 {"after": f'{{"domains": {hidden}}}'})


def downgrade() -> None:
    pass
