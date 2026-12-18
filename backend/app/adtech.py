"""The Türkiye ad and tracker lists: decisions on the outside names Türkiye's sites load.

``third_party.py`` measures which outside hosts the home pages we scan ask for. Here that measurement becomes
lists. A name is decided by the automatic pipeline (``adtech_auto.py``: a model's judgement on the evidence, which
lists a name only when opening real sites without it breaks none of them; a person audits random samples every
week) or by a person (admin "Dış alan adları" tab), whose decision always wins.

* **Candidates** are worked out on the fly: names loaded by at least ``adtech_min_turkish_sites`` Turkish sites in
  30 days, with a request that can carry an ad or a tracker (a script, a frame, an XHR, a beacon, an image: a
  pixel), that nobody has decided on yet (neither the name nor a host under it). Never a candidate: names that
  would break sites if blocked (``NEVER_LIST``: CDNs, captchas, payment widgets, video players) and names
  Cat-Egory itself classifies as infrastructure. A person may still list one host under such a name (``adservice.google.com``).
* **Decisions** (``AdtechHost``): ``ads`` / ``popunder`` -> ``tr-ads``, ``tracking`` -> ``tr-trackers``,
  ``infrastructure`` / ``ignore`` -> never listed and no longer a candidate. Each keeps the measurement it was made
  on. A listed name can be withdrawn (a reported false positive), and one no site has loaded for
  ``adtech_stale_days`` is withdrawn on its own (``expire_stale``), so dead entries do not pile up.
* **Feeds** (feeds/builder.py, once ``adtech_lists`` is on): ``tr-ads``, ``tr-trackers`` and ``profile-dns`` (both
  plus the security threats), CC0 like the threat lists.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from common.domains import DomainError, normalize_domain
from database.models import AdtechHost, Domain, ThirdPartyHost

from . import audit
from .third_party import Row, summary, turkish_site

LISTED_KINDS = ("ads", "popunder", "tracking")
KINDS = (*LISTED_KINDS, "infrastructure", "ignore")
FEEDS = {"tr-ads": ("Turkish ads", ("ads", "popunder")), "tr-trackers": ("Turkish trackers", ("tracking",))}
DNS_PROFILE = ("profile-dns", "DNS filter (Turkish ads, trackers and security threats)")
DAYS = 30

# Request types that cannot carry an ad or a tracker on their own: a name seen only with these is not a candidate.
QUIET_KINDS = frozenset({"font", "stylesheet", "manifest", "media", "texttrack"})
# Cat-Egory's own categories for names whose blocking breaks sites rather than ads.
INFRA_CATEGORIES = frozenset({"content-delivery-networks", "cloud-computing", "search-engines", "web-hosting"})
# Registrable names that are never a candidate and never listed whole: blocking them breaks pages (scripts,
# fonts, captchas, payments, video). Hosts under them can still be listed one by one.
NEVER_LIST = frozenset({
    # CDNs and libraries
    "akamaihd.net", "akamaized.net", "azureedge.net", "b-cdn.net", "bootstrapcdn.com", "cdnjs.com", "cloudflare.com",
    "cloudflare.net", "cloudfront.net", "fastly.net", "jquery.com", "jsdelivr.net", "unpkg.com", "fontawesome.com",
    "typekit.net", "gstatic.com", "googleapis.com", "googleusercontent.com", "ggpht.com", "ytimg.com",
    "gravatar.com", "wp.com", "jwpcdn.com", "polyfill.io",
    # big platforms whose main name also serves content; their ad hosts are listed host by host
    "google.com", "google.com.tr", "youtube.com", "youtube-nocookie.com", "facebook.com", "fbcdn.net",
    "instagram.com", "cdninstagram.com", "twitter.com", "x.com", "twimg.com", "linkedin.com", "microsoft.com",
    "apple.com", "yandex.ru", "yandex.com.tr", "yandex.net", "yastatic.net", "vimeo.com", "vimeocdn.com",
    "tiktok.com", "spotify.com", "whatsapp.com", "whatsapp.net", "telegram.org", "pinterest.com", "pinimg.com",
    # captchas and consent
    "recaptcha.net", "hcaptcha.com", "cookiebot.com", "onetrust.com", "cookielaw.org",
    # payments
    "iyzipay.com", "iyzico.com", "paytr.com", "stripe.com", "stripe.network", "paypal.com", "paypalobjects.com",
    "masterpassturkiye.com", "param.com.tr",
})


class AdtechError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class Decision:
    name: str
    scope: str
    kind: str
    status: str
    decided_at: datetime
    note: str | None
    origin: str = "person"
    confidence: float | None = None
    audit_verdict: str | None = None


@dataclass
class CandidateRow:
    row: Row
    candidate: bool
    reason: str | None  # why it is not a candidate: decided, never_list, infrastructure, quiet
    decisions: list[Decision] = field(default_factory=list)


def _name(raw: str) -> tuple[str, str]:
    try:
        n = normalize_domain(raw)
    except DomainError as exc:
        raise AdtechError("invalid_name", str(exc)) from exc
    return n.ascii, n.registrable


def _infrastructure(session: Session, names: list[str]) -> set[str]:
    if not names:
        return set()
    return set(session.scalars(select(Domain.normalized_domain).where(
        Domain.normalized_domain.in_(names), Domain.primary_category_id.in_(INFRA_CATEGORIES))))


def review_rows(session: Session, *, now: datetime, min_sites: int, days: int = DAYS, limit: int = 500,
                turkish_only: bool = True) -> tuple[dict[str, int], list[CandidateRow]]:
    """The outside-names table of the admin tab, each row with the decisions under it and whether it is a
    candidate. ``min_sites`` counts Turkish sites when ``turkish_only``."""
    totals, rows = summary(session, now=now, days=days, min_sites=min_sites, limit=limit, turkish_only=turkish_only)
    regs = [r.registrable for r in rows]
    decided: dict[str, list[Decision]] = {}
    for d in session.scalars(select(AdtechHost).where(AdtechHost.registrable.in_(regs)).order_by(AdtechHost.name)):
        decided.setdefault(d.registrable, []).append(
            Decision(d.name, d.scope, d.kind, d.status, d.decided_at, d.note, d.origin,
                     None if d.confidence is None else float(d.confidence), d.audit_verdict))
    infra = _infrastructure(session, regs)
    out = []
    for r in rows:
        mine = decided.get(r.registrable, [])
        if mine:  # the name or a host under it: a person or the pipeline decided
            reason = "decided"
        elif r.registrable in NEVER_LIST:
            reason = "never_list"
        elif r.registrable in infra:
            reason = "infrastructure"
        elif r.kinds and set(r.kinds) <= QUIET_KINDS:
            reason = "quiet"
        else:
            reason = None
        out.append(CandidateRow(row=r, candidate=reason is None, reason=reason, decisions=mine))
    return totals, out


def measure(session: Session, name: str, scope: str, *, now: datetime, days: int = DAYS) -> dict:
    """What the measurement says about one name now: the evidence a decision keeps."""
    where = ThirdPartyHost.registrable == name if scope == "registrable" else ThirdPartyHost.host == name
    tr = turkish_site()
    row = session.execute(
        select(func.count(distinct(ThirdPartyHost.domain_id)),
               func.count(distinct(ThirdPartyHost.domain_id)).filter(tr),
               func.array_agg(distinct(ThirdPartyHost.host)), func.min(ThirdPartyHost.first_seen),
               func.max(ThirdPartyHost.last_seen))
        .join(Domain, Domain.id == ThirdPartyHost.domain_id)
        .where(where, ThirdPartyHost.last_seen >= now - timedelta(days=days))).one()
    kinds = session.scalars(select(func.unnest(ThirdPartyHost.kinds)).where(
        where, ThirdPartyHost.last_seen >= now - timedelta(days=days)).distinct()).all()
    hosts = sorted(row[2] or [], key=lambda h: (len(h), h))
    return {"sites": row[0], "turkish_sites": row[1], "hosts": hosts[:10], "host_count": len(hosts),
            "kinds": sorted(kinds), "first_seen": row[3].isoformat() if row[3] else None,
            "last_seen": row[4].isoformat() if row[4] else None, "days": days, "measured_at": now.isoformat()}


def _snapshot(h: AdtechHost | None) -> dict | None:
    return None if h is None else {"scope": h.scope, "kind": h.kind, "status": h.status, "note": h.note,
                                   "origin": h.origin, "confidence": None if h.confidence is None else float(h.confidence)}


def decide(session: Session, raw_name: str, kind: str, *, now: datetime, principal=None, note: str | None = None,
           request_id: str | None = None, origin: str = "person", confidence: float | None = None) -> AdtechHost:
    """A decision on a name (the registrable name, or one host under it): a person's, or the automatic pipeline's
    (``origin="auto"``, backend/app/adtech_auto.py). Deciding again replaces it; an audit verdict stays."""
    if kind not in KINDS:
        raise AdtechError("invalid_kind", f"kind must be one of {', '.join(KINDS)}")
    name, registrable = _name(raw_name)
    scope = "registrable" if name == registrable else "host"
    if scope == "registrable" and kind in LISTED_KINDS and registrable in NEVER_LIST:
        raise AdtechError("never_list", f"{name} is never listed whole; list one of its ad hosts instead")
    evidence = measure(session, name, scope, now=now)
    if not evidence["sites"]:
        raise AdtechError("not_measured", f"no scanned site loaded {name} in the last {DAYS} days")
    row = session.scalar(select(AdtechHost).where(AdtechHost.name == name).with_for_update())
    before = _snapshot(row)
    if row is None:
        row = AdtechHost(name=name, registrable=registrable, scope=scope, decided_at=now)
        session.add(row)
    row.kind, row.status = kind, "listed" if kind in LISTED_KINDS else "rejected"
    row.evidence, row.note, row.decided_at, row.updated_at = evidence, (note or None), now, now
    row.origin, row.confidence = origin, confidence
    session.flush()
    audit.record(session, action="adtech.decide", target_type="adtech_host", target_id=name, before=before,
                 after=_snapshot(row), principal=principal, request_id=request_id)
    return row


def withdraw(session: Session, raw_name: str, *, now: datetime, principal=None, note: str | None = None,
             request_id: str | None = None) -> AdtechHost:
    """Take a listed name off the lists (a reported false positive). It stays decided: not a candidate again."""
    name, _ = _name(raw_name)
    row = session.scalar(select(AdtechHost).where(AdtechHost.name == name).with_for_update())
    if row is None or row.status != "listed":
        raise AdtechError("not_listed", f"{name} is not on the lists")
    before = _snapshot(row)
    row.status, row.note, row.updated_at = "withdrawn", (note or row.note), now
    session.flush()
    audit.record(session, action="adtech.withdraw", target_type="adtech_host", target_id=name, before=before,
                 after=_snapshot(row), principal=principal, request_id=request_id)
    return row


def undecide(session: Session, raw_name: str, *, principal=None, request_id: str | None = None) -> None:
    """Forget a decision that was a mistake: the name is a candidate again (if the measurement still says so)."""
    name, _ = _name(raw_name)
    row = session.scalar(select(AdtechHost).where(AdtechHost.name == name).with_for_update())
    if row is None:
        raise AdtechError("not_decided", f"no decision on {name}")
    audit.record(session, action="adtech.undecide", target_type="adtech_host", target_id=name,
                 before=_snapshot(row), after=None, principal=principal, request_id=request_id)
    session.delete(row)
    session.flush()


def expire_stale(session: Session, *, now: datetime, days: int) -> int:
    """Withdraw listed names that no scanned site has loaded for ``days``: dead entries leave the lists."""
    since = now - timedelta(days=days)
    seen_whole = select(ThirdPartyHost.id).where(ThirdPartyHost.registrable == AdtechHost.name,
                                                 ThirdPartyHost.last_seen >= since).exists()
    seen_host = select(ThirdPartyHost.id).where(ThirdPartyHost.host == AdtechHost.name,
                                                ThirdPartyHost.last_seen >= since).exists()
    stale = session.scalars(select(AdtechHost).where(
        AdtechHost.status == "listed", AdtechHost.decided_at < since,
        ~((AdtechHost.scope == "registrable") & seen_whole), ~((AdtechHost.scope == "host") & seen_host))
        .with_for_update()).all()
    for row in stale:
        before = _snapshot(row)
        row.status, row.note, row.updated_at = "withdrawn", f"not seen on any scanned site for {days} days", now
        audit.record(session, action="adtech.expire", target_type="adtech_host", target_id=row.name,
                     before=before, after=_snapshot(row))
    session.flush()
    return len(stale)


def listed_names(session: Session) -> dict[str, list[str]]:
    """Feed name -> the names on it, sorted."""
    rows = session.execute(select(AdtechHost.kind, AdtechHost.name).where(AdtechHost.status == "listed")
                           .order_by(AdtechHost.name)).all()
    return {feed: [n for k, n in rows if k in kinds] for feed, (_, kinds) in FEEDS.items()}


def public_rows(session: Session) -> list[AdtechHost]:
    """Every listed name with the evidence it was listed on (the public "why is this blocked" table)."""
    return list(session.scalars(select(AdtechHost).where(AdtechHost.status == "listed").order_by(AdtechHost.name)))
