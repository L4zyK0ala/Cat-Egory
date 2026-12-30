"""Distilling the review queue: which open reviews need a person, in which order, and which are answered already.

Measured on 2026-12-30 over 15,015 decisions of the reviewer (3,064 open reviews, about 455 new ones a day): most cards
repeated a question that is always answered the same way. ``verdict`` sorts every open review into one of these:

settled by a rule (``SETTLED``; ``settle_one`` closes them, once ``queue_distill`` is on)
    * ``repeat``: a person flagged this site, its re-scan claims a threat again and its main category is the same. The
      flag stays (121 of 123 were confirmed again).
    * ``restricted``: the model says illegal gambling, adult or piracy and the page could be read. People changed 1 of
      3,714 such answers, however sure the model was, so the category is published. Only without a threat claim, or
      with the vague "suspicious" and a clean VirusTotal answer.
    * ``mirror``: a parked mirror of a betting family with a betting name (``engine.mirror_rule``) on which the model
      also claimed a risk from the name alone (49 of 57 were labelled as the rule does, 1 of the last 37 flagged).
    * ``clean_name``: a look-alike **name**, but the model claims no threat, our detector found nothing and VirusTotal is
      clean, also two days later (14 of about 600 were flagged, almost all "suspicious"). Not a threat candidate any
      more; the category is published only from ``auto_approve`` (0.90), otherwise the site is watched like a parked
      look-alike, and a changed page is judged again.
    * ``emptied``: a flagged site whose page is now parked or empty. The flag stays (17 of 18), and expires on its own
      when the site is gone (threats/lifecycle.py).
    * ``unranked``: the model was unsure of a site outside the top ``POPULAR_RANK`` that is not Turkish and that nobody
      asked about. People changed 11 % of these answers, so nothing is published; it waits for a later scan.

for a person
    * ``bulk``: threat candidates of the kinds people nearly always flag (675 of 682): confirmed on one screen, with
      their screenshots. **Still a person's decision**: no rule and no model flags a site here.
    * ``wait``: would be a ``clean_name`` but VirusTotal has not answered twice yet. A phishing page's certificate is
      minutes old when we first look; vendors list it hours or days later.
    * ``sample``: published answers picked at random to measure the model. Kept apart so they are not lost among the
      cards, and never settled by a rule: that would falsify the figure.
    * ``card``: everything else, the riskiest first (``priority``).

Never settled: text aimed at classifiers, community reports, detector hits, a brand's name as a word of the host
("akbank-..."), free hosting (where phishing pages live), and answers against a person's category.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from types import SimpleNamespace

from sqlalchemy import Select, exists, func, select
from sqlalchemy.orm import Session, aliased

from common.config import get_settings
from database.models import (
    AIPrediction,
    AssignmentOrigin,
    ClassificationStatus,
    DataSource,
    DemandDaily,
    DetectorVerdict,
    Domain,
    DomainCategory,
    DomainSourceRecord,
    Evidence,
    EvidenceType,
    ExternalListing,
    ReviewStatus,
    ReviewTask,
    ScanResult,
    ThreatIntelligence,
)
from threats import virustotal

from .accuracy import CATEGORY_SAMPLE_REASON, SAMPLE_REASON
from .confidence import ConfidencePolicy
from .engine import (
    BETTING_NAME,
    COMMUNITY_THREAT,
    FEED_LISTED,
    MIRROR_WATCH_SOURCE,
    NAME_ONLY_RISKS,
    OWN_THREAT_SOURCES,
    PARKED,
    SHARED_HOSTING,
    THREAT_PAGE_CHANGED,
    THREAT_RETURNED,
    _mark_reanalyze,
    apply_categories,
    apply_mirror_rule,
    is_lookalike_reason,
    is_threat_candidate,
    mirror_rule,
)
from .taxonomy import Taxonomy

log = logging.getLogger("category.distill")

SETTLED = ("repeat", "restricted", "mirror", "clean_name", "emptied", "unranked")
RULES = (*SETTLED, "bulk", "wait", "sample", "card")
# published answers drawn at random for a person to check: the accuracy figure rests on them (classification/accuracy.py)
SAMPLE_REASONS = (SAMPLE_REASON, CATEGORY_SAMPLE_REASON)
NOTE = "distilled: "  # + rule: the decision note of a review a rule closed
BULK_NOTE = "bulk confirm"  # the decision note of a review confirmed on the bulk screen

RESTRICTED = frozenset({"illegal-gambling", "adult-content", "piracy"})
UNSURE_REASONS = frozenset({"model_requested_review", "model_disagreement", "low_confidence", "needs_extra_validation"})
POPULAR_RANK = 10_000
ASKED_SOURCES = frozenset({"demand", "community", "manual"})  # a visitor or the operator wants to know
ASKED_DAYS = 30
SECOND_LOOK = virustotal.SECOND_LOOK  # VirusTotal's answer must be this much younger than the review
WAIT_AT_MOST = timedelta(days=14)
UNRANKED_DAYS = 30
# Shorter brand strings (TEB, PTT, HGS) stand in too many honest names to mean the brand, unless a word of phishing
# stands beside them ("teb-online").
MIN_BRAND = 5
MIN_AFFIX = 4

# Free hosting that hands out names to anyone; the reviewer has flagged pages there the model found harmless.
FREE_HOSTS = SHARED_HOSTING | {"pages.dev", "workers.dev", "vercel.app", "netlify.app", "github.io", "bolt.host",
                               "craftum.io", "blogspot.com", "freehosting.dev", "telebit.io", "zeabur.app"}
# Not the site's own page: a block page, a challenge, an error. The model judged from the name then.
NOT_THE_PAGE = re.compile(r"cloudflare|just a moment|checking your|access denied|attention required|forbidden|"
                          r"not found|\b40[34]\b|suspected|index of|invalid url|erişime kapat", re.I)


@dataclass
class Card:
    """What is known about one open review, loaded for the whole queue at once (``load``)."""
    task_id: int
    domain_id: int
    domain: str
    registrable: str
    reason: str
    created_at: datetime
    prediction_id: int | None = None
    primary: str | None = None
    secondary: list[str] = field(default_factory=list)
    confidence: float = 0.0
    claims: frozenset[str] = frozenset()
    injection: bool = False
    title: str = ""
    current: str | None = None  # the domain's published main category
    human: bool = False  # ... which a person or the community set
    flags: frozenset[str] = frozenset()  # our own active threat flags on the domain
    detector: bool | None = None
    brand: str | None = None  # the brand the detector saw on the page
    vt: int | None = None  # vendors that flag it; None: not asked yet
    vt_at: datetime | None = None
    sgb: bool = False
    sources: frozenset[str] = frozenset()
    rank: int | None = None
    asked: bool = False

    @property
    def threat(self) -> bool:
        return is_threat_candidate(self.reason)


# ----------------------------------------------------------------------------- loading


def asked_names() -> Select:
    """Registrable domains that several distinct visitors looked up on one of the last days (one crawler or script is
    one visitor, backend/app/demand.py)."""
    return select(DemandDaily.domain).where(
        DemandDaily.callers >= get_settings().demand_min_callers,
        DemandDaily.day >= (datetime.now(UTC) - timedelta(days=ASKED_DAYS)).date()).distinct()


def load(session: Session, task_ids: Iterable[int] | None = None) -> list[Card]:
    """Every open review (or these), oldest first, with what the rules need: one query per kind of fact."""
    stmt = (select(ReviewTask.id, ReviewTask.reason, ReviewTask.created_at, Domain.id, Domain.normalized_domain,
                   Domain.registrable_domain, Domain.primary_category_id, AIPrediction.id,
                   AIPrediction.primary_category_id, AIPrediction.secondary_category_ids, AIPrediction.confidence,
                   AIPrediction.risk_flags)
            .join(Domain, Domain.id == ReviewTask.domain_id)
            .outerjoin(AIPrediction, AIPrediction.id == ReviewTask.ai_prediction_id)
            .where(ReviewTask.status == ReviewStatus.OPEN).order_by(ReviewTask.id))
    if task_ids is not None:
        stmt = stmt.where(ReviewTask.id.in_(list(task_ids)))
    cards = [Card(task_id=t, reason=reason, created_at=created, domain_id=d, domain=name, registrable=reg, current=cur,
                  prediction_id=p, primary=main, secondary=list(second or []), confidence=float(conf or 0),
                  claims=frozenset(risk or []))
             for t, reason, created, d, name, reg, cur, p, main, second, conf, risk in session.execute(stmt)]
    if not cards:
        return []
    ids = [c.domain_id for c in cards]
    from_domain = {c.domain_id: c for c in cards}  # at most one open review per domain (engine.open_review)

    injected = set(session.scalars(select(Evidence.ai_prediction_id).where(
        Evidence.ai_prediction_id.in_([c.prediction_id for c in cards if c.prediction_id]),
        Evidence.type == EvidenceType.SYSTEM)))
    for c in cards:
        c.injection = c.prediction_id in injected
    newest = (select(func.max(ScanResult.id)).where(ScanResult.domain_id.in_(ids), ScanResult.url_id.is_(None))
              .group_by(ScanResult.domain_id))
    for d, title in session.execute(select(ScanResult.domain_id, ScanResult.page_title)
                                    .where(ScanResult.id.in_(newest))):
        from_domain[d].title = title or ""
    last = (select(func.max(DetectorVerdict.id)).where(DetectorVerdict.domain_id.in_(ids))
            .group_by(DetectorVerdict.domain_id))
    for d, positive, brand in session.execute(
            select(DetectorVerdict.domain_id, DetectorVerdict.positive, DetectorVerdict.signals["brand"].as_string())
            .where(DetectorVerdict.id.in_(last))):
        from_domain[d].detector, from_domain[d].brand = positive, brand
    for row in session.scalars(select(ExternalListing).where(ExternalListing.domain_id.in_(ids))):
        card = from_domain[row.domain_id]
        if row.source == "virustotal":
            found = (row.matches or [{}])[0]
            card.vt = int(found.get("malicious") or 0) + int(found.get("suspicious") or 0)
            card.vt_at = row.checked_at
        elif row.source == "sgb":
            card.sgb = row.listed
    for d, slugs, rank in session.execute(
            select(DomainSourceRecord.domain_id, func.array_agg(DataSource.slug), func.min(DomainSourceRecord.source_rank))
            .join(DataSource, DataSource.id == DomainSourceRecord.source_id)
            .where(DomainSourceRecord.domain_id.in_(ids)).group_by(DomainSourceRecord.domain_id)):
        from_domain[d].sources, from_domain[d].rank = frozenset(slugs), rank
    from threats.records import domain_scoped

    for d, kinds in session.execute(
            select(ThreatIntelligence.domain_id, func.array_agg(ThreatIntelligence.threat_type))
            .join(DataSource, DataSource.id == ThreatIntelligence.source_id)
            .where(ThreatIntelligence.domain_id.in_(ids), ThreatIntelligence.is_active, domain_scoped(),
                   DataSource.slug.in_(OWN_THREAT_SOURCES)).group_by(ThreatIntelligence.domain_id)):
        from_domain[d].flags = frozenset(str(k) for k in kinds)
    for d in session.scalars(select(DomainCategory.domain_id).where(
            DomainCategory.domain_id.in_(ids), DomainCategory.valid_to.is_(None), DomainCategory.is_primary,
            DomainCategory.origin.in_((AssignmentOrigin.HUMAN, AssignmentOrigin.COMMUNITY)))):
        from_domain[d].human = True
    wanted = set(session.scalars(asked_names().where(DemandDaily.domain.in_({c.registrable for c in cards}))))
    for c in cards:
        c.asked = c.registrable in wanted or bool(c.sources & ASKED_SOURCES)
    return cards


# ----------------------------------------------------------------------------- the rules


@lru_cache(maxsize=8192)
def brand_word(domain: str) -> str | None:
    """The watched brand whose name is a word of the host, alone or with phishing affixes ("akbankx",
    "myakbank", "teb-online"), or None ("mobiletyres" merely contains "obilet")."""
    from integrations.brand_watch import default_watchlist, global_watchlist, skeleton
    from threats.detector import _affixes, glued

    words = [w for w in re.split(r"[^a-z0-9]+", skeleton(domain)) if w]
    beside = any(len(w) >= MIN_AFFIX and _affixes(w) and not w.isdigit() for w in words)
    for watchlist in (default_watchlist(), global_watchlist()):
        hit = watchlist.match(domain)
        if hit is None:
            continue
        needle = skeleton(hit.matched).replace("-", "")
        if (len(needle) >= MIN_BRAND or beside) and any(glued(w, needle, any_suffix=True) for w in words if needle in w):
            return hit.brand.name
    return None


def _free_host(domain: str) -> bool:
    return any(domain.endswith("." + h) for h in FREE_HOSTS)


def _restricted(c: Card, policy: ConfidencePolicy) -> bool:
    if c.primary not in RESTRICTED or c.confidence < policy.human_review or c.detector or c.sgb:
        return False
    if not c.title or NOT_THE_PAGE.search(c.title) or (c.human and c.current != c.primary):
        return False
    if c.reason in UNSURE_REASONS:
        return not c.claims
    if c.vt != 0:
        return False
    if c.reason == "risk_claim":
        return c.claims <= {"suspicious"}
    return c.reason == "brand_lookalike" and not c.claims and c.primary != "piracy"


def _clean_name(c: Card) -> bool:
    """Everything but VirusTotal's answer says this look-alike is only a name."""
    return (c.reason == "brand_lookalike" and c.primary is not None and not c.claims and not c.human and not c.flags
            and c.detector is False and not c.sgb and not c.vt and not _free_host(c.domain)
            and "suspected" not in c.title.lower() and brand_word(c.domain) is None)


def _bulk(c: Card) -> bool:
    flagged = bool(c.vt)
    if c.reason.startswith(FEED_LISTED):
        return flagged and c.primary not in RESTRICTED
    if c.human or not c.claims or c.primary is None or c.primary in RESTRICTED or c.primary == PARKED:
        return False
    if c.reason == "risk_claim":
        return flagged or not c.claims <= NAME_ONLY_RISKS
    return c.reason == "brand_lookalike" and flagged


def verdict(c: Card, policy: ConfidencePolicy, now: datetime, *, distill: bool = True) -> str:
    """One of ``RULES``. With ``distill`` off no rule settles anything, so those reviews are cards."""
    if c.reason in SAMPLE_REASONS:
        return "sample"
    if c.injection or c.reason in (COMMUNITY_THREAT, THREAT_RETURNED):
        return "card"
    if distill:
        if c.reason == "risk_claim" and c.human and c.flags and c.primary is not None and c.primary == c.current:
            return "repeat"
        if c.reason == THREAT_PAGE_CHANGED and c.primary == PARKED and c.flags:
            return "emptied"
        if _restricted(c, policy):
            return "restricted"
        if (c.reason == "risk_claim" and c.primary == PARKED and not c.human and MIRROR_WATCH_SOURCE in c.sources
                and c.claims <= NAME_ONLY_RISKS and BETTING_NAME.search(c.domain)):
            return "mirror"
        if _clean_name(c):
            if c.vt_at is not None and c.vt_at >= c.created_at + SECOND_LOOK:
                return "clean_name"
            return "wait" if now - c.created_at < WAIT_AT_MOST else "card"
        if (c.reason in UNSURE_REASONS and not c.claims and not c.human and not c.asked
                and not c.domain.endswith(".tr") and (c.rank is None or c.rank > POPULAR_RANK)):
            return "unranked"
    return "bulk" if _bulk(c) else "card"


def suggested_risk(c: Card) -> list[str]:
    """The threat types the bulk screen starts with: the model's claim, or for a list's page phishing, and
    look-alike when our detector saw a brand on it (what the reviewer chose in most of these)."""
    if c.reason.startswith(FEED_LISTED):
        return ["phishing", *(["lookalike-domain"] if c.brand else [])]
    return sorted(c.claims)


def priority(c: Card) -> int:
    """How much this card deserves to be looked at first."""
    score = 0
    if c.threat:
        score += 60 * bool(c.detector) + 50 * c.sgb + 60 * (c.reason == COMMUNITY_THREAT)
        score += 40 * (c.reason == THREAT_RETURNED) + 30 * c.reason.startswith(FEED_LISTED)
        score += 40 if not c.claims <= NAME_ONLY_RISKS else 10 if c.claims else 0
        score += min(c.vt or 0, 5) * 6
        score += 25 * (is_lookalike_reason(c.reason) and brand_word(c.domain) is not None)
        score -= 30 * (c.primary in RESTRICTED)  # blocked by its category already
    else:
        score += 60 * c.injection + (30 if c.rank and c.rank <= 1000 else 20 if c.rank and c.rank <= POPULAR_RANK else 0)
        score -= 10 * c.human  # a published answer stands meanwhile
    return score + 25 * c.asked + 20 * c.domain.endswith(".tr")


def ordered(cards: list[Card]) -> list[Card]:
    return sorted(cards, key=lambda c: (-priority(c), c.task_id))


def mixed(cards: list[Card]) -> list[Card]:
    """Threat candidates and category reviews in one list, two to one, the most important of each first: by points
    alone the category reviews would never come up."""
    threats, categories = ordered([c for c in cards if c.threat]), ordered([c for c in cards if not c.threat])
    out: list[Card] = []
    while threats or categories:
        out += threats[:2] + categories[:1]
        del threats[:2], categories[:1]
    return out


def sort_queue(session: Session, policy: ConfidencePolicy, *, distill: bool, now: datetime | None = None) \
        -> dict[str, list[Card]]:
    """The open reviews by ``verdict``."""
    now = now or datetime.now(UTC)
    out: dict[str, list[Card]] = {r: [] for r in RULES}
    for c in load(session):
        out[verdict(c, policy, now, distill=distill)].append(c)
    return out


# ----------------------------------------------------------------------------- settling

newer = aliased(ReviewTask)


def settle_one(session: Session, card: Card, *, policy: ConfidencePolicy, taxonomy: Taxonomy, recheck_days: int,
               now: datetime | None = None) -> str | None:
    """Close one review by its rule, in the caller's transaction. The facts are read again under a lock: a person may
    have decided meanwhile, or a new scan answered. Returns the rule, or None when nothing was done."""
    now = now or datetime.now(UTC)
    task = session.scalar(select(ReviewTask).where(ReviewTask.id == card.task_id, ReviewTask.status == ReviewStatus.OPEN)
                          .with_for_update(skip_locked=True).execution_options(populate_existing=True))
    if task is None:
        return None
    domain = session.get(Domain, task.domain_id, with_for_update=True, populate_existing=True)
    fresh = load(session, [task.id])
    if not fresh or (rule := verdict(fresh[0], policy, now)) not in SETTLED:
        return None
    c = fresh[0]
    if rule == "mirror":
        final_url = session.scalar(select(ScanResult.final_url).where(ScanResult.domain_id == domain.id)
                                   .order_by(ScanResult.id.desc()).limit(1))
        out = SimpleNamespace(primary_category=c.primary, confidence=c.confidence)
        how = mirror_rule(session, domain, out, policy, final_url)
        if how not in ("parked", "decoy"):
            return None
        apply_mirror_rule(session, domain, how, prediction_id=c.prediction_id, secondary=[], confidence=c.confidence,
                          taxonomy=taxonomy)
    elif (rule == "restricted" and not c.human) or (rule == "clean_name" and c.confidence >= policy.auto_approve):
        apply_categories(session, domain, primary=c.primary, secondary=c.secondary, confidence=c.confidence,
                         origin=AssignmentOrigin.AI, taxonomy=taxonomy, status=ClassificationStatus.CLASSIFIED,
                         prediction_id=c.prediction_id)
    elif rule == "clean_name":
        _mark_reanalyze(domain, recheck_days)
    elif rule == "unranked":
        _mark_reanalyze(domain, UNRANKED_DAYS)
    task.status, task.decided_at, task.decision_note = ReviewStatus.SKIPPED, now, NOTE + rule
    return rule


def reopen_asked(session: Session) -> list[str]:
    """Open the reviews closed as ``unranked`` again when visitors asked about the site since and it still has no
    category."""
    rows = session.execute(
        select(ReviewTask, Domain.normalized_domain).join(Domain, Domain.id == ReviewTask.domain_id)
        .where(ReviewTask.status == ReviewStatus.SKIPPED, ReviewTask.decision_note == NOTE + "unranked",
               Domain.primary_category_id.is_(None), Domain.registrable_domain.in_(asked_names()),
               ~exists(select(newer.id).where(newer.domain_id == Domain.id, newer.id > ReviewTask.id)))
        .with_for_update(of=ReviewTask, skip_locked=True)).all()
    for task, _ in rows:
        task.status, task.decided_at, task.decision_note = ReviewStatus.OPEN, None, None
    return [name for _, name in rows]


def run(factory: Callable[[], Session], *, policy: ConfidencePolicy, taxonomy: Taxonomy, recheck_days: int,
        dry_run: bool = False) -> dict[str, list[str]]:
    """Settle what the rules settle; one transaction per review, so nothing is held for long. Returns the domains by
    rule; for a dry run also the ones left (``bulk``, ``wait``, ``card``)."""
    with factory() as session:
        groups = sort_queue(session, policy, distill=True)
    if dry_run:
        return {rule: [c.domain for c in cards] for rule, cards in groups.items()}
    done: dict[str, list[str]] = {rule: [] for rule in SETTLED}
    for card in (c for rule in SETTLED for c in groups[rule]):
        try:
            with factory() as session, session.begin():
                rule = settle_one(session, card, policy=policy, taxonomy=taxonomy, recheck_days=recheck_days)
        except Exception:  # noqa: BLE001 - one review must not stop the others; it stays open
            log.warning("review not settled", extra={"domain": card.domain}, exc_info=True)
            continue
        if rule:
            done[rule].append(card.domain)
    from backend.app import audit

    with factory() as session, session.begin():
        done["reopened"] = reopen_asked(session)
        if any(done.values()):
            audit.record(session, action="reviews.distill", target_type="review",
                         after={"counts": {r: len(n) for r, n in done.items() if n},
                                "domains": {r: n[:200] for r, n in done.items() if n}})
    return done


def cleared_name(session: Session, domain: Domain) -> bool:
    """Whether the newest review of this look-alike was closed as ``clean_name``: while its page stays the same, the
    model's answer about it still holds (classification/unchanged.py)."""
    newest = session.execute(select(ReviewTask.status, ReviewTask.decision_note)
                             .where(ReviewTask.domain_id == domain.id).order_by(ReviewTask.id.desc()).limit(1)).first()
    return newest is not None and newest[0] == ReviewStatus.SKIPPED and newest[1] == NOTE + "clean_name"
