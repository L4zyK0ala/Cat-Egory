"""The Türkiye ad and tracker lists: decisions on the outside names Türkiye's sites load.

``third_party.py`` measures which outside hosts the home pages we scan ask for. Here that measurement becomes
lists. A name is decided by the automatic pipeline (``adtech_auto.py``: a model's judgement on the evidence, a
breakage test on real sites, a second model that has to agree, and new tests for as long as it is listed). Nobody has to
look: what an outside host does cannot be seen by opening it. A person may still decide (admin "Dış alan adları" tab),
and then that decision stands.

* **Candidates** are worked out on the fly: names loaded by at least ``adtech_min_turkish_sites`` Turkish sites in
  30 days, with a request that can carry an ad or a tracker (a script, a frame, an XHR, a beacon, an image: a
  pixel), that nobody has decided on yet (neither the name nor a host under it). Never a candidate: names that
  would break sites if blocked (``NEVER_LIST``: CDNs, captchas, payment widgets, video players) and names
  Cat-Egory itself classifies as infrastructure. A person may still list one host under such a name (``adservice.google.com``).
* **Decisions** (``AdtechHost``): ``ads`` / ``popunder`` -> ``tr-ads``, ``tracking`` -> ``tr-trackers``,
  ``infrastructure`` / ``ignore`` -> never listed and no longer a candidate. Each keeps the measurement it was made
  on. An automatic entry is published once the second model agreed, on two days when ``WIDE_SITES`` sites or more load
  it (``published``). A listed name can be withdrawn (a reported false positive), and one no site has loaded for
  ``adtech_stale_days`` is withdrawn on its own (``expire_stale``), so dead entries do not pile up.
* **What a listed name blocks** (``scope``, ``blocks``): ``registrable`` the name and everything under it, ``host``
  one host, ``hosts`` only the hosts under the name that sites load, never its own front page. The pipeline lists a
  tracker as ``hosts`` unless sites load the bare name itself: ``dc.services.visualstudio.com`` is telemetry, the rest
  of ``visualstudio.com`` is where people work. Hosts that pages link to, or that carry forms, are left out
  (``SPARED_HOSTS``, ``evidence["linked"]``): ``app.adjust.com`` is behind "get the app" buttons. Ad networks are
  listed whole, they open new hosts all the time.
* **Feeds** (feeds/builder.py, once ``adtech_lists`` is on): ``tr-ads``, ``tr-trackers`` and ``profile-dns`` (both
  plus the security threats), CC0 like the threat lists.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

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
BLOCK_DAYS = 90       # hosts under a listed name count for the lists this long after a site last loaded them
MIN_HOST_SITES = 2    # ... and on this many sites: ad frames have a new random host on every page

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
    # trackers and ads arrive through these, but so does code that sites need: tag managers, form and pop-up builders, the
    # ad SDK without which video players do not start. Their own trackers and ad hosts are listed under their own names.
    # HubSpot's loader brings the chat window too (its tracker is hs-analytics.net).
    "googletagmanager.com", "adobedtm.com", "tiqcdn.com", "omappapi.com", "soundestlink.com", "imasdk.googleapis.com",
    "hs-scripts.com",
    # links people click that lead on to an app or a shop
    "onelink.me", "app.link", "adj.st", "go.link",
})
# Hosts under a tracker's name that visitors use: they stay off the lists, the tracker's other hosts do not. The
# pipeline adds the hosts it finds pages linking to (evidence["linked"]).
SPARED_HOSTS = frozenset({
    "app.adjust.com",                                    # "get the app" links
    "static.klaviyo.com", "static-forms.klaviyo.com",    # sign-up forms
})
WIDE_SITES = 500  # an entry this many Turkish sites load is published only after passing on two different days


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
    published: bool = False
    linked: list[str] = field(default_factory=list)

    @property
    def spared(self) -> set[str]:
        return SPARED_HOSTS | set(self.linked)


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
                     None if d.confidence is None else float(d.confidence), published(d),
                     (d.evidence or {}).get("linked") or []))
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
    where = ThirdPartyHost.host == name if scope == "host" else ThirdPartyHost.registrable == name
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


def _loaded_itself(session: Session, name: str, *, now: datetime, days: int = DAYS) -> bool:
    """Whether at least half of the sites that load something under ``name`` load it from the bare name (or its
    www): then the name itself is the service (``plausible.io/js/script.js``), not a site with a tracker host."""
    bare = ThirdPartyHost.host.in_([name, f"www.{name}"])
    every, itself = session.execute(
        select(func.count(distinct(ThirdPartyHost.domain_id)),
               func.count(distinct(ThirdPartyHost.domain_id)).filter(bare))
        .where(ThirdPartyHost.registrable == name, ThirdPartyHost.last_seen >= now - timedelta(days=days))).one()
    return itself * 2 >= every


def decide(session: Session, raw_name: str, kind: str, *, now: datetime, principal=None, note: str | None = None,
           request_id: str | None = None, origin: str = "person", confidence: float | None = None,
           narrow: bool = False) -> AdtechHost:
    """A decision on a name (the registrable name, or one host under it): a person's, or the automatic pipeline's
    (``origin="auto"``, backend/app/adtech_auto.py). ``narrow``: a tracker's whole name becomes only the hosts under
    it that sites load, unless they load the bare name. Deciding again replaces it, and its checks start over."""
    if kind not in KINDS:
        raise AdtechError("invalid_kind", f"kind must be one of {', '.join(KINDS)}")
    name, registrable = _name(raw_name)
    scope = "registrable" if name == registrable else "host"
    if scope == "registrable" and kind in LISTED_KINDS and registrable in NEVER_LIST:
        raise AdtechError("never_list", f"{name} is never listed whole; list one of its ad hosts instead")
    evidence = measure(session, name, scope, now=now)
    if not evidence["sites"]:
        raise AdtechError("not_measured", f"no scanned site loaded {name} in the last {DAYS} days")
    if narrow and kind == "tracking" and scope == "registrable" and not _loaded_itself(session, name, now=now):
        scope = "hosts"
    row = session.scalar(select(AdtechHost).where(AdtechHost.name == name).with_for_update())
    before = _snapshot(row)
    if row is None:
        row = AdtechHost(name=name, registrable=registrable, scope=scope, decided_at=now)
        session.add(row)
    row.scope = scope
    row.kind, row.status = kind, "listed" if kind in LISTED_KINDS else "rejected"
    row.evidence, row.note, row.decided_at, row.updated_at = evidence, (note or None), now, now
    row.origin, row.confidence = origin, confidence
    row.checks, row.strikes, row.checked_at, row.next_check_at = 0, 0, None, None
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
        ~((AdtechHost.scope != "host") & seen_whole), ~((AdtechHost.scope == "host") & seen_host))
        .with_for_update()).all()
    for row in stale:
        before = _snapshot(row)
        row.status, row.note, row.updated_at = "withdrawn", f"not seen on any scanned site for {days} days", now
        audit.record(session, action="adtech.expire", target_type="adtech_host", target_id=row.name,
                     before=before, after=_snapshot(row))
    session.flush()
    return len(stale)


def _covers(name: str, hosts: dict[str, int]) -> dict[str, int]:
    """The fewest names that cover ``hosts`` (host -> sites) without covering ``name`` itself: hosts that share the
    label right under ``name`` become their longest common parent (171 random collectors under
    ``p.analitik.bik.gov.tr`` are that one name)."""
    groups: dict[str, list[str]] = {}
    for host in hosts:
        groups.setdefault(host[: -len(name) - 1].rsplit(".", 1)[-1], []).append(host)
    out = {}
    for members in groups.values():
        shared = []
        for labels in zip(*(reversed(h.split(".")) for h in members), strict=False):
            if len(set(labels)) > 1:
                break
            shared.append(labels[0])
        out[".".join(reversed(shared))] = sum(hosts[h] for h in members)
    return out


def _under(host: str, parent: str) -> bool:
    return host == parent or host.endswith("." + parent)


def _covers_but(name: str, hosts: dict[str, int], spared: set[str]) -> dict[str, int]:
    """``_covers``, but where a shared parent would take a spared host along, the hosts themselves."""
    out = {}
    for parent, sites in _covers(name, hosts).items():
        if any(_under(s, parent) for s in spared):
            out.update({h: n for h, n in hosts.items() if _under(h, parent) and not any(_under(s, h) for s in spared)})
        else:
            out[parent] = sites
    return out


def _enough(names: dict[str, int]) -> set[str]:
    """Those seen on ``MIN_HOST_SITES`` sites; the most loaded one at least."""
    if not names:
        return set()
    return {n for n, sites in names.items() if sites >= MIN_HOST_SITES} or {min(names, key=lambda n: (-names[n], n))}


def _hosts_under(session: Session, names: list[str], *, now: datetime) -> dict[str, dict[str, int]]:
    """registrable name -> the hosts seen under it (the name itself included) -> on how many sites."""
    out: dict[str, dict[str, int]] = {}
    if names:
        for reg, host, sites in session.execute(
                select(ThirdPartyHost.registrable, ThirdPartyHost.host, func.count(distinct(ThirdPartyHost.domain_id)))
                .where(ThirdPartyHost.registrable.in_(names), ThirdPartyHost.last_seen >= now - timedelta(days=BLOCK_DAYS))
                .group_by(ThirdPartyHost.registrable, ThirdPartyHost.host)):
            out.setdefault(reg, {})[host] = sites
    return out


def checks_needed(h: AdtechHost) -> int:
    return 2 if int((h.evidence or {}).get("turkish_sites") or 0) >= WIDE_SITES else 1


def published(h: AdtechHost) -> bool:
    """Whether a listed name goes into the files: a person listed it, or it passed the second look often enough."""
    return h.status == "listed" and (h.origin == "person" or h.checks >= checks_needed(h))


def decided_counts(session: Session) -> dict[str, int]:
    """Every decision, by where it put the name: on the ad or the tracker list, waiting for the second look, never
    listed, or withdrawn."""
    out = dict(ads=0, tracking=0, waiting=0, never=0, withdrawn=0)
    for h in session.scalars(select(AdtechHost)):
        out["withdrawn" if h.status == "withdrawn" else "never" if h.status == "rejected" else "waiting" if not published(h)
            else "tracking" if h.kind == "tracking" else "ads"] += 1
    return out


def forget_never_listed(session: Session) -> int:
    """Drop automatic entries on names that have joined ``NEVER_LIST`` since."""
    rows = session.scalars(select(AdtechHost).where(
        AdtechHost.origin == "auto", AdtechHost.status == "listed", AdtechHost.scope != "host",
        AdtechHost.name.in_(NEVER_LIST))).all()
    for row in rows:
        audit.record(session, action="adtech.drop", target_type="adtech_host", target_id=row.name, before=_snapshot(row),
                     after={"reason": "never_list"})
        session.delete(row)
    session.flush()
    return len(rows)


def blocks(session: Session, rows: list[AdtechHost] | list[Decision], *, exact: bool = False,
           now: datetime | None = None) -> dict[str, list[str]]:
    """Decision name -> the names a list writes for it. By default for formats where a name covers its subdomains
    (AdGuard / uBlock, RPZ). ``exact``: for hosts files and plain lists, which block only the very name they spell, so
    every host sites load is written too (``doubleclick.net`` alone would block nothing: ads come from
    ``ad.doubleclick.net``)."""
    seen = _hosts_under(session, [r.name for r in rows if r.scope != "host"], now=now or datetime.now(UTC))
    out = {}
    for r in rows:
        if r.scope == "host":
            out[r.name] = [r.name]
            continue
        under = seen.get(r.name, {})
        if r.scope == "hosts":  # the name's own front page is a site people visit
            spared = r.spared if isinstance(r, Decision) else SPARED_HOSTS | set((r.evidence or {}).get("linked") or [])
            under = {h: n for h, n in under.items() if h not in (r.name, f"www.{r.name}")
                     and not any(_under(h, s) for s in spared)}
            names = _enough(_covers_but(r.name, under, spared))
        else:
            names = {r.name}
        out[r.name] = sorted(names | _enough(under) if exact else names)
    return out


def listed_names(session: Session, *, exact: bool = False) -> dict[str, list[str]]:
    """Feed name -> the names it writes, sorted; ``exact`` as in ``blocks``."""
    rows = public_rows(session)
    names = blocks(session, rows, exact=exact)
    return {feed: sorted({n for r in rows if r.kind in kinds for n in names[r.name]})
            for feed, (_, kinds) in FEEDS.items()}


def blocked_by(session: Session, registrable: str, names: list[str]) -> bool:
    """Is one of ``names`` (a host and the names above it) on the ad or tracker list?"""
    rows = [h for h in session.scalars(select(AdtechHost).where(AdtechHost.registrable == registrable,
                                                                AdtechHost.status == "listed")) if published(h)]
    return bool(rows) and any(n in names for listed in blocks(session, rows).values() for n in listed)


def public_rows(session: Session) -> list[AdtechHost]:
    """Every published name with the evidence it was listed on (the public "why is this blocked" table)."""
    return [h for h in session.scalars(select(AdtechHost).where(AdtechHost.status == "listed").order_by(AdtechHost.name))
            if published(h)]
