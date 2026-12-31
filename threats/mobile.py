"""Dangers to phones: what scans show of exploit kits and fake apps, and what becomes of it.

**A broken-into site is not the attacker.** A newspaper with a kit planted in it is a victim: blocking it hurts its
readers and it is clean again in a week. The two are therefore kept apart:

* ``trace``: a site shows a published sign of a kit (threats/mobile_traces.py). It gets no threat record and appears on no
  list. A person looks, tells the owner (``notice``) and the national CERT (``usom_letter``), or calls it a false alarm.
  Both mails leave from our own address through the worker once a person pressed send. The site is scanned daily
  meanwhile; when the sign is gone for ``GONE_AFTER``, it closes on its own.
* ``app``: a page we already confirmed as a threat links to an Android app. Recorded only there: plenty of honest and
  dishonest sites hand out apps, and the link alone says nothing.
* ``attacker``: a name a person confirmed as the attacker's own (``flag_attacker``): it becomes an ordinary malware
  record too.

``mobile_rows`` (the ``mobile-threats`` list, setting ``mobile_threats_list``) are the last two, while our own threat record
on the name is active. Only what we saw ourselves, like every threat list here.

**Names nobody has published yet** (``find_spreading``): a kit planted in many sites shows as an outside name that several
unrelated sites (numbered mirrors count as one), scanned before without it, began to load within days. A new analytics
product looks the same, so a name waits for a person only when one of the third-party threat lists or our own records
speak against it as well.
"""
from __future__ import annotations

import logging
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from sqlalchemy import ColumnElement, and_, distinct, exists, func, or_, select
from sqlalchemy.orm import Session

from classification.engine import OWN_THREAT_SOURCES, record_threats
from common.domains import normalize_domain
from database.models import (
    AdtechHost,
    DataSource,
    Domain,
    LearnedTrace,
    MobileSighting,
    SpreadingHost,
    ThirdPartyHost,
    ThreatFeedEntry,
    ThreatIntelligence,
    ThreatReport,
)

from .mobile_traces import AFTER, BEFORE
from .records import domain_scoped
from .usom import defang

log = logging.getLogger("category.threats.mobile")

LIST_NAME = "mobile-threats"
GONE_AFTER = timedelta(days=3)     # one clean visit proves little: some kits show themselves once per visitor
CUT = BEFORE + AFTER - 10          # a piece of code this long was cut: an address at its end may be half of one
LISTED_KINDS = ("app", "attacker")
WINDOW = timedelta(days=14)        # a name spreads when this recently ...
MIN_GAINED = 3                     # ... this many sites began to load it
MAX_SITES = 300                    # a name on more sites than this is known by now
ACTIVE_KINDS = ("script", "document")  # what can run code in the page: scripts and frames


def own_threat() -> ColumnElement[bool]:
    """Our own active threat record on the domain (correlated with ``Domain``)."""
    return exists(select(ThreatIntelligence.id).join(DataSource, DataSource.id == ThreatIntelligence.source_id)
                  .where(ThreatIntelligence.domain_id == Domain.id, ThreatIntelligence.is_active, domain_scoped(),
                         DataSource.slug.in_(OWN_THREAT_SOURCES)))


def record(session: Session, domain: Domain, found: list[dict], *, now: datetime) -> int:
    """Keep what one good scan of the home page showed, and close what it no longer shows. Returns how many were kept."""
    if any(f.get("kind") == "app" for f in found) and not session.scalar(
            select(Domain.id).where(Domain.id == domain.id, own_threat())):
        found = [f for f in found if f.get("kind") != "app"]
    known = {(r.kind, r.mark): r for r in session.scalars(select(MobileSighting).where(
        MobileSighting.domain_id == domain.id, MobileSighting.kind != "attacker"))}
    seen = {(f["kind"], str(f["mark"])[:120]): f for f in found if f.get("kind") in ("trace", "app") and f.get("mark")}
    for (kind, mark), f in seen.items():
        row = known.get((kind, mark))
        if row is None:
            row = MobileSighting(domain_id=domain.id, kind=kind, mark=mark, status="open", first_seen=now)
            session.add(row)
        elif row.gone_at is not None and row.status == "notified":
            row.status, row.usom_mail_id, row.owner_mail_id, row.warned_at = "open", None, None, None  # it came back: a new case
        row.family, row.detail = (f.get("family") or None), (str(f.get("detail") or "")[:300] or None)
        row.last_seen, row.gone_at = now, None
    for key, row in known.items():
        if key not in seen and row.gone_at is None and row.last_seen < now - GONE_AFTER:
            row.gone_at = now
    session.flush()
    return len(seen)


def record_safely(session: Session, domain: Domain, found: list[dict], *, now: datetime, hosts: set[str] | None = None) -> None:
    """``record`` in a savepoint: it must never cost the scan it came with. ``hosts``: the outside hosts the page loads
    or names in its code; those we learned to look for (threats/reports.py) are added to what the crawler found."""
    from .reports import matches

    try:
        with session.begin_nested():
            own = domain.registrable_domain
            outside = {h for h in hosts or set() if h != own and not h.endswith("." + own)}
            record(session, domain, [*found, *matches(session, outside)], now=now)
    except Exception:  # noqa: BLE001 - logged; the scan result is stored either way
        log.warning("mobile sightings not recorded", exc_info=True, extra={"domain": domain.normalized_domain})


def live_trace() -> ColumnElement[bool]:
    """A site that shows a kit's trace now, unless a person called it a false alarm."""
    return and_(MobileSighting.kind == "trace", MobileSighting.gone_at.is_(None), MobileSighting.status != "false_alarm")


def may_warn(rows: list[MobileSighting], *, now: datetime, after_days: int) -> datetime | None:
    """From when a person may let the site's public page warn its visitors: the owner was told ``after_days`` ago and at
    least two traces are still there. None when it is not that kind of case (one trace alone can be a coincidence)."""
    live = [r for r in rows if r.kind == "trace" and r.gone_at is None and r.status == "notified" and r.decided_at]
    return max(r.decided_at for r in live) + timedelta(days=after_days) if len(live) >= 2 else None


def warning(session: Session, domain_id: int) -> datetime | None:
    """When the owner of a site was told, if its public page is to warn visitors now."""
    return session.scalar(select(func.min(MobileSighting.decided_at)).where(
        MobileSighting.domain_id == domain_id, live_trace(), MobileSighting.status == "notified",
        MobileSighting.warned_at.is_not(None)))


def public_figures(session: Session, *, now: datetime) -> dict:
    """What the radar tells everybody: numbers and research, never which sites."""
    from .mobile_traces import default_traces

    rows = session.execute(select(MobileSighting.domain_id, func.bool_or(MobileSighting.gone_at.is_(None)),
                                  func.bool_or(MobileSighting.status == "notified"))
                           .where(MobileSighting.kind == "trace", MobileSighting.status != "false_alarm")
                           .group_by(MobileSighting.domain_id)).all()
    learned = session.scalar(select(func.count(LearnedTrace.id)).where(LearnedTrace.refused.is_(None))) or 0
    try:
        known = len(default_traces())
    except (ValueError, KeyError):
        known = 0
    reports = session.scalars(select(ThreatReport).where(ThreatReport.status == "read")
                              .order_by(ThreatReport.published_at.desc()).limit(8)).all()
    return {"sites": len(rows), "live": sum(1 for _, live, _ in rows if live), "told": sum(1 for *_, told in rows if told),
            "clean": sum(1 for _, live, _ in rows if not live), "traces": known + learned, "listed": len(mobile_rows(session)),
            "reports": reports}


def watched(session: Session, domain_id: int) -> bool:
    """Whether the site is to be scanned daily, to see when it is clean."""
    return session.scalar(select(MobileSighting.id).where(MobileSighting.domain_id == domain_id, live_trace())
                          .limit(1)) is not None


# ----------------------------------------------------------------------------- the list


def mobile_rows(session: Session) -> list[dict]:
    """The names of the ``mobile-threats`` list: ``fake-app`` or ``exploit-delivery``, one row per name."""
    rows: dict[str, dict] = {}
    for s, name in session.execute(
            select(MobileSighting, Domain.normalized_domain).join(Domain, Domain.id == MobileSighting.domain_id)
            .where(MobileSighting.kind.in_(LISTED_KINDS), MobileSighting.status != "false_alarm",
                   MobileSighting.gone_at.is_(None), own_threat())
            .order_by(Domain.normalized_domain, MobileSighting.kind.desc(), MobileSighting.id)):  # attacker before app
        row = rows.setdefault(name, {
            "domain": name, "danger": "exploit-delivery" if s.kind == "attacker" else "fake-app", "family": s.family,
            "first_seen": s.first_seen, "last_seen": s.last_seen})
        row["first_seen"] = min(row["first_seen"], s.first_seen)
        row["last_seen"] = max(row["last_seen"], s.last_seen)
        row["family"] = row["family"] or s.family
    return [{**r, "first_seen": r["first_seen"].astimezone(UTC).date().isoformat(),
             "last_seen": r["last_seen"].astimezone(UTC).date().isoformat()} for r in rows.values()]


def flag_attacker(session: Session, name: str, *, now: datetime, family: str | None = None,
                  user_id: int | None = None) -> Domain:
    """A person says ``name`` is the attacker's own: a malware record, and a place on the mobile list."""
    from backend.app.services.domains import add_domains, get_source

    from .reports import learn

    ascii_name = normalize_domain(name).ascii
    domain = session.scalar(select(Domain).where(Domain.normalized_domain == ascii_name))
    if domain is None:
        add_domains(session, [(1, ascii_name)], source=get_source(session, "manual"), scan="none")
        domain = session.scalars(select(Domain).where(Domain.normalized_domain == ascii_name)).one()
    record_threats(session, domain, ["malware"], reference="mobile")
    row = session.scalar(select(MobileSighting).where(
        MobileSighting.domain_id == domain.id, MobileSighting.kind == "attacker"))
    if row is None:
        row = MobileSighting(domain_id=domain.id, kind="attacker", mark=ascii_name[:120], first_seen=now)
        session.add(row)
    row.family, row.last_seen, row.gone_at, row.status = family or row.family, now, None, "notified"
    row.decided_at, row.decided_by_id = now, user_id
    learn(session, ascii_name, family=family, report_id=None)
    if spread := session.scalar(select(SpreadingHost).where(SpreadingHost.registrable == ascii_name)):
        spread.status, spread.decided_at, spread.decided_by_id = "attacker", now, user_id
    session.flush()
    return domain


# ----------------------------------------------------------------------------- names that spread


def _against(session: Session, name: str) -> str | None:
    """What else speaks against an outside name: a third-party threat list or our own record."""
    under = or_(ThreatFeedEntry.host == name, ThreatFeedEntry.host.like("%." + name))
    if source := session.scalar(select(DataSource.name).join(ThreatFeedEntry, ThreatFeedEntry.source_id == DataSource.id)
                                .where(under, ThreatFeedEntry.is_listed).limit(1)):
        return f"list: {source}"[:200]
    if session.scalar(select(Domain.id).where(Domain.registrable_domain == name, own_threat()).limit(1)):
        return "our own threat record"
    return None


def find_spreading(session: Session, *, now: datetime) -> int:
    """Refresh ``spreading_hosts``. Returns how many of the open names something else speaks against."""
    from backend.app.adtech import NEVER_LIST

    from .guard import protected_owner

    t = ThirdPartyHost
    # when we began to measure each site: a name is new on it only when it came later
    start = select(t.domain_id, func.min(t.first_seen).label("at")).group_by(t.domain_id).subquery()
    came = and_(t.first_seen > start.c.at + timedelta(days=1), t.first_seen >= now - WINDOW)
    # numbered mirrors of one betting brand are one site: they share a CDN and appear by the dozen
    site = func.regexp_replace(Domain.registrable_domain, "[0-9]+", "", "g")
    gained, sites = func.count(distinct(site)).filter(came), func.count(distinct(site))
    decided = select(AdtechHost.id).where(AdtechHost.registrable == t.registrable).exists()
    rows = session.execute(
        select(t.registrable, gained.label("gained"), sites.label("sites"),
               func.min(t.first_seen).label("first"),
               func.array_agg(distinct(Domain.registrable_domain)).filter(came).label("examples"))
        .join(start, start.c.domain_id == t.domain_id).join(Domain, Domain.id == t.domain_id)
        .where(t.last_seen >= now - 2 * WINDOW, t.kinds.overlap(list(ACTIVE_KINDS)), ~decided)
        .group_by(t.registrable)
        .having(gained >= MIN_GAINED, gained * 2 >= sites, sites <= MAX_SITES)).all()
    known = {r.registrable: r for r in session.scalars(select(SpreadingHost))}
    current, waiting = set(), 0
    for r in rows:
        if r.registrable in NEVER_LIST or protected_owner(session, r.registrable):
            continue
        current.add(r.registrable)
        row = known.get(r.registrable)
        if row is None:
            row = SpreadingHost(registrable=r.registrable, status="open", first_seen=r.first, gained=0, sites=0)
            session.add(row)
        row.gained, row.sites, row.examples, row.updated_at = r.gained, r.sites, sorted(r.examples or [])[:8], now
        row.corroborated = _against(session, r.registrable)
        waiting += row.status == "open" and row.corroborated is not None
    for name, row in known.items():
        if name not in current and row.status == "open":
            session.delete(row)
    session.flush()
    return waiting


def waiting(session: Session) -> int:
    """What waits for a person: sites whose owner has not been told, and spreading names with something against them."""
    sites = session.scalar(select(func.count(distinct(MobileSighting.domain_id))).where(
        live_trace(), MobileSighting.status == "open")) or 0
    names = session.scalar(select(func.count(SpreadingHost.id)).where(
        SpreadingHost.status == "open", SpreadingHost.corroborated.is_not(None))) or 0
    return sites + names


def _unclickable(detail: str) -> str:
    """A piece of code or an address as it was seen, with its hosts written so that no mail program links to them."""
    detail = re.sub(r"\bhttp(s?)://([^\s\"'<>/)]+)", lambda m: f"hxxp{m[1]}://{defang(m[2])}", detail)
    return re.sub(r"^([a-z0-9.-]+\.[a-z]{2,})(?=/)", lambda m: defang(m[1]), detail)


def notice_subject(domain: str) -> str:
    return f"{domain} ana sayfasında size ait olmayan kod olabilir"


def notice(domain: str, details: list[str], seen: datetime, *, page: str) -> str:
    """What to send the owner of a site that was broken into. Says what we saw and what to do, accuses nobody."""
    places = "\n".join(f"  - {_unclickable(d)}" for d in details)
    day = seen.astimezone(UTC).strftime("%d.%m.%Y")
    return f"""Merhaba,

{domain} adresinin ana sayfasında, telefonları hedef alan bir saldırı kitine ait olduğu yayımlanmış bir iz gördük ({day}).
Bu, sitenize sizin bilginiz dışında kod eklenmiş olabileceği anlamına gelir. Ziyaretçileriniz risk altında olabilir.

Gördüğümüz yer (adresler yanlışlıkla açılmasın diye hxxp ve [.] ile yazıldı):
{places}

Önerimiz:
  1. Ana sayfanın ve şablonların kaynak kodunda bu izi arayın, sizin eklemediğiniz kodu kaldırın.
  2. İçerik yönetim sistemini, eklentileri ve sunucuyu güncelleyin, yönetici parolalarını ve erişim anahtarlarını değiştirin.
  3. Ekleme yolunu bulmak için erişim kayıtlarını saklayın ve Siber Güvenlik Başkanlığı'na (USOM) bildirin.

Yanılıyor olabiliriz. Öyleyse bu postayı yanıtlamanız yeterli. Sitenizi engelleme listelerimize eklemedik.

Cat-Egory, {page}

---
Hello, the home page of {domain} showed a published trace of an exploit kit that targets phones ({day}); the places are
listed above. Someone may have added code to your site without your knowledge. Please check it, update your system and
change its passwords. We have not added your site to any block list.
"""


def _address(detail: str) -> str | None:
    """The address a sighting is about, written so that nobody clicks it: the one nearest to the trace, which stands
    ``BEFORE`` characters into the piece of code (mobile_traces.py). Others in it belong to the page."""
    if re.match(r"^[a-z0-9.-]+\.[a-z]{2,}/", detail):
        detail = f"https://{detail}"
    found = [m for m in re.finditer(r"https?://[^\s\"'<>)]+", detail) if m.end() < len(detail) or len(detail) < CUT]
    if not found:
        return None
    url = min(found, key=lambda m: 0 if m.start() <= BEFORE <= m.end() else min(abs(m.start() - BEFORE), abs(m.end() - BEFORE)))
    try:
        host = urlsplit(url.group()).hostname or ""
    except ValueError:
        return None
    return url.group().replace(host, defang(host), 1).replace("http", "hxxp", 1)


def usom_letter(sites: dict[str, list[MobileSighting]], sources: dict[str, str | None], *, page: str) -> tuple[str, str]:
    """Subject and text of the mail to the national CERT about broken-into sites. In Turkish, a person edits it."""
    lines, hosts = [], set()
    for i, (name, rows) in enumerate(sorted(sites.items()), 1):
        first, last = (f(r.astimezone(UTC) for r in ts).strftime("%d.%m.%Y") for f, ts in (
            (min, [r.first_seen for r in rows]), (max, [r.last_seen for r in rows])))
        lines.append(f"{i}. {defang(name)} (ilk {first}, son {last})")
        places = sorted({a for r in rows if (a := _address(r.detail or ""))})
        lines += [f"   - {p}" for p in places] or [f"   - iz: {r.mark}" for r in rows]
        lines.append("")
        for p in places:
            host = p.replace("hxxps://", "").replace("hxxp://", "").split("/", 1)[0]
            if host != defang(name):
                hosts.add(host)
    known = sorted({s for rows in sites.values() for r in rows if (s := sources.get(r.mark))})
    parts = ["Merhaba,", "",
             f"Web sitelerini kategorilere ayıran Cat-Egory projesinin ({page}) taramalarında, telefonları hedef alan exploit "
             "kitlerine ait olduğu yayımlanmış izleri taşıyan siteler gördük. Sitelerin ele geçirilmiş olduğunu, sahiplerinin "
             "bundan haberi olmadığını düşünüyoruz. Bu siteleri engelleme listelerimize eklemedik.", "",
             "SİTELER VE SAYFALARINDA GÖRDÜĞÜMÜZ ADRESLER", "", *lines]
    if hosts:
        parts += ["KODU SUNAN ADRESLER", "", *(f"- {h}" for h in sorted(hosts)), ""]
    if known:
        parts += ["İZLERİN YAYIMLANDIĞI KAYNAK", "", *known, ""]
    parts += ["Zararlı kodu indirip incelemedik; hangi kitin kullanıldığını doğrulamadık. Sayfa kopyaları elimizde, isterseniz "
              "iletebiliriz.", "", "Adresler bilerek tıklanamaz biçimde ([.]) yazılmıştır.", "", "Saygılarımızla,", "Cat-Egory"]
    return "Ele geçirilmiş sitelerde telefonları hedefleyen exploit kiti izi", "\n".join(parts)
