"""Outside hosts the sites we scan load: ad networks, trackers, CDNs, widgets.

The crawler notes the host of every request a home page makes (crawler/browser.py ``note_host``). Here the site's
own hosts are dropped and the rest is kept per site (``third_party_hosts``), so we can ask: which outside names do
Türkiye's sites load, and on how many of them? A name loaded by hundreds of Turkish sites that has no page of its
own is a strong ad or tracker candidate, and the ones missing from the global block lists are what a Türkiye list
would add. Measurement only: nothing here is published, blocked or turned into a category.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from sqlalchemy import Text, delete, distinct, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from common.domains import DomainError, normalize_domain
from crawler.result import CrawlResult
from database.models import DataSource, Domain, DomainSourceRecord, ThirdPartyHost

log = logging.getLogger("category.third_party")

MAX_HOSTS = 200  # per page, as the crawler caps it (crawler/browser.py MAX_REQUEST_HOSTS)
MAX_KINDS = 8
TURKISH_SOURCE = "crux-top-tr"  # what people in Türkiye actually open (integrations/sources.yaml)


def _registrable(host: str | None) -> str | None:
    try:
        return normalize_domain(host).registrable if host else None
    except DomainError:
        return None


def own_names(domain: Domain, result: CrawlResult) -> set[str]:
    """Registrable names that are the site itself: the scanned name and where the home page ended up."""
    names = {domain.registrable_domain}
    for url in [result.final_url, *(hop.get("url") for hop in result.redirect_chain or [])]:
        if url:
            try:
                name = _registrable(urlsplit(url).hostname)
            except ValueError:
                name = None
            if name:
                names.add(name)
    return names


def outside_hosts(domain: Domain, result: CrawlResult) -> dict[str, tuple[str, list[str]]]:
    """host -> (registrable, request types) for the hosts of the page that are not the site's own."""
    own = own_names(domain, result)
    rows: dict[str, tuple[str, list[str]]] = {}
    for raw, kinds in list((result.request_hosts or {}).items())[:MAX_HOSTS]:
        try:
            name = normalize_domain(str(raw))
        except DomainError:
            continue  # an IP address, a broken name
        if name.registrable in own:
            continue
        clean = sorted({str(k)[:16] for k in (kinds or []) if k})[:MAX_KINDS]
        rows[name.ascii] = (name.registrable, clean)
    return rows


def record(session: Session, domain: Domain, result: CrawlResult, *, now: datetime, keep_days: int) -> int:
    """Store the outside hosts of one home-page scan. Returns how many were seen on it."""
    rows = outside_hosts(domain, result)
    if rows:
        stmt = insert(ThirdPartyHost).values([
            {"domain_id": domain.id, "host": host, "registrable": reg, "kinds": kinds, "first_seen": now,
             "last_seen": now} for host, (reg, kinds) in sorted(rows.items())])
        session.execute(stmt.on_conflict_do_update(
            index_elements=[ThirdPartyHost.domain_id, ThirdPartyHost.host],
            set_={"last_seen": stmt.excluded.last_seen, "kinds": stmt.excluded.kinds,
                  "registrable": stmt.excluded.registrable}))
    session.execute(delete(ThirdPartyHost).where(ThirdPartyHost.domain_id == domain.id,
                                                 ThirdPartyHost.last_seen < now - timedelta(days=keep_days)))
    return len(rows)


def record_safely(session: Session, domain: Domain, result: CrawlResult, *, now: datetime, keep_days: int) -> None:
    """``record`` in a savepoint: a measurement must never cost the scan it came with."""
    try:
        with session.begin_nested():
            record(session, domain, result, now=now, keep_days=keep_days)
    except Exception:  # noqa: BLE001 - logged; the scan result is stored either way
        log.warning("outside hosts not recorded", exc_info=True,
                    extra={"domain": domain.normalized_domain})


@dataclass(frozen=True)
class Row:
    registrable: str
    sites: int
    turkish_sites: int
    hosts: int
    kinds: list[str]
    examples: list[str]


def turkish_site():
    """SQL condition: the site is Turkish, by its name (.tr) or because people in Türkiye open it (CrUX TR)."""
    crux = (select(DomainSourceRecord.domain_id).join(DataSource, DataSource.id == DomainSourceRecord.source_id)
            .where(DataSource.slug == TURKISH_SOURCE, DomainSourceRecord.domain_id == Domain.id).exists())
    return or_(Domain.public_suffix == "tr", Domain.public_suffix.like("%.tr"), crux)


def summary(session: Session, *, now: datetime, days: int = 30, min_sites: int = 3, limit: int = 100,
            turkish_only: bool = False) -> tuple[dict[str, int], list[Row]]:
    """Outside names by how many sites loaded them in the last ``days`` (most first), and totals."""
    since = now - timedelta(days=days)
    tr = turkish_site()
    base = (select(ThirdPartyHost.registrable, ThirdPartyHost.domain_id, ThirdPartyHost.host, ThirdPartyHost.kinds,
                   tr.label("tr"))
            .join(Domain, Domain.id == ThirdPartyHost.domain_id).where(ThirdPartyHost.last_seen >= since))
    if turkish_only:
        base = base.where(tr)
    sub = base.subquery()
    totals = session.execute(select(func.count(distinct(sub.c.domain_id)),
                                    func.count(distinct(sub.c.domain_id)).filter(sub.c.tr),
                                    func.count(distinct(sub.c.registrable)))).one()
    sites = func.count(distinct(sub.c.domain_id))
    rows = session.execute(
        select(sub.c.registrable, sites.label("sites"),
               func.count(distinct(sub.c.domain_id)).filter(sub.c.tr).label("tr_sites"),
               func.count(distinct(sub.c.host)).label("hosts"),
               func.array_agg(distinct(sub.c.host)).label("examples"),
               func.string_agg(func.array_to_string(sub.c.kinds, ","), ",", type_=Text).label("kinds"))
        .group_by(sub.c.registrable).having(sites >= min_sites)
        .order_by(sites.desc(), sub.c.registrable).limit(limit)).all()
    out = [Row(registrable=r.registrable, sites=r.sites, turkish_sites=r.tr_sites, hosts=r.hosts,
               kinds=sorted({k for k in (r.kinds or "").split(",") if k}),
               examples=sorted(r.examples or [], key=lambda h: (len(h), h))[:3]) for r in rows]
    return {"sites": totals[0], "turkish_sites": totals[1], "names": totals[2]}, out
