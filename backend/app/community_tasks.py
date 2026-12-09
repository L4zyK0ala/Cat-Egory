"""Community submissions that need no moderator first (backend/app/api/community.py).

Intake: a suggested new domain joins discovery (backend/app/discovery.py, right after the names visitors looked up)
without waiting for a moderator, within limits that keep one submitter from filling the queue:

* the first ``community_intake_per_submitter`` suggestions of a submitter (account, or hashed IP) per Türkiye day,
* at most ``community_intake_daily`` a day in all, and only within discovery's own budget and the AI token cap,
* at most ``community_intake_per_registrable`` community names under one registrable domain (a1.x.com, a2.x.com),
* never for a submitter with a submission marked spam,
* the name must resolve, to public addresses only (the scan checks again before it fetches anything);
  a ``www.`` name whose bare name is known or suggested is the same site.

Anything over a limit stays pending for a moderator, as before. Nothing is published by intake: the domain is only
listed once its scan has been classified, and the scan decides its category, not the suggestion. Decisions made
here have no moderator, so they never count towards a contributor's reputation.

Opinion: a category correction, a wrong/missing category report or a confirmation gets the model's view of the
site's latest page (scanned again first when older than ``community_opinion_max_age_days``). The model sees the page
only: never the submitter's comment, which could try to steer it. The answer that page already got is reused when
there is one, so most opinions cost no tokens. The moderator sees the opinion and decides; it is never applied on its
own. Threat reports are left out: those are for a person only.
"""
from __future__ import annotations

import logging
import socket
from datetime import UTC, datetime, timedelta

from sqlalchemy import String, and_, cast, func, or_, select
from sqlalchemy.orm import Session

from ai_providers import quota
from ai_providers.base import AIProvider
from classification.engine import build_input, prediction_has_injection, record_prediction
from common.config import Settings, get_settings
from common.domains import DomainError, normalize_domain
from common.timeutil import local_midnight, quota_day_start
from crawler.ssrf import Resolver, is_public, system_resolve
from database.models import (
    AIPrediction,
    CommunitySubmission,
    Domain,
    DomainSourceRecord,
    JobStatus,
    ModerationStatus,
    ScanJob,
    ScanReason,
    ScanResult,
    SubmissionType,
)
from database.publication import publishable
from database.session import session_factory

from . import audit
from .api.community import RISK_IDS, resolve_submission
from .discovery import tokens_since
from .services.domains import add_domains, get_source, queue_scans
from .worker import celery_app

log = logging.getLogger("category.community")

COMMUNITY_SOURCE = "community"
INTAKE_NOTE = "queued automatically: within the community intake limits"
OPINION_TYPES = (SubmissionType.CATEGORY_CORRECTION, SubmissionType.FALSE_POSITIVE, SubmissionType.FALSE_NEGATIVE,
                 SubmissionType.VERIFICATION)
OPINION_PRIORITY = 6  # after manual (5), before scheduled re-scans (7) and discovery (8)
SCAN_WAIT = timedelta(days=2)  # a re-scan that has not produced a page by then: use the old page, or give up


# ----------------------------------------------------------------------------- intake


def submitter_key():
    """The submitter as one value: the account, or else the hashed IP (NULL when neither is known)."""
    return func.coalesce("u:" + cast(CommunitySubmission.submitter_id, String),
                         "f:" + CommunitySubmission.submitter_fingerprint)


def dns_verdict(name: str, resolver: Resolver = system_resolve) -> str:
    """"ok", "retry" (the resolver failed for now), "missing" (no such name, no address) or "private"."""
    try:
        addresses = resolver(name, 443)
    except socket.gaierror as exc:
        return "retry" if exc.errno in (socket.EAI_AGAIN, getattr(socket, "EAI_SYSTEM", None)) else "missing"
    except (UnicodeError, OSError):
        return "missing"
    if not addresses:
        return "missing"
    return "ok" if all(is_public(a) for a in addresses) else "private"


def _community_names(session: Session, registrable: str, source_id: int) -> int:
    return session.scalar(select(func.count()).select_from(Domain).join(
        DomainSourceRecord, and_(DomainSourceRecord.domain_id == Domain.id, DomainSourceRecord.source_id == source_id))
        .where(Domain.registrable_domain == registrable)) or 0


def _same_site(session: Session, name: str, sub_id: int) -> str | None:
    """The bare name when ``name`` is its ``www.`` form and the bare one is known or suggested."""
    if not name.startswith("www."):
        return None
    bare = name[4:]
    if session.scalar(select(Domain.id).where(Domain.normalized_domain == bare)) is not None:
        return bare
    if session.scalar(select(CommunitySubmission.id).where(
            CommunitySubmission.submitted_domain == bare, CommunitySubmission.type == SubmissionType.NEW_DOMAIN,
            CommunitySubmission.id != sub_id,
            CommunitySubmission.status.in_((ModerationStatus.PENDING, ModerationStatus.ACCEPTED)))) is not None:
        return bare
    return None


def _reject(session: Session, sub: CommunitySubmission, note: str) -> None:
    resolve_submission(session, sub, ModerationStatus.REJECTED, None, note)
    audit.record(session, action="community.intake", target_type="community_submission", target_id=sub.id,
                 before={"status": "pending"}, after={"action": "reject", "note": note})


def intake(session: Session, settings: Settings, *, now: datetime | None = None,
           resolver: Resolver = system_resolve) -> dict[str, int]:
    """Accept the pending domain suggestions that are within the limits. Returns counts by outcome."""
    counts = {"accepted": 0, "rejected": 0, "held": 0, "retry": 0}
    if settings.community_intake_daily <= 0:
        return counts
    source = get_source(session, COMMUNITY_SOURCE)
    if source is None or not source.enabled:
        return counts
    now = now or datetime.now(UTC)
    day_start = local_midnight(now, settings.app_utc_offset_hours)
    room = settings.community_intake_daily - (session.scalar(select(func.count()).select_from(CommunitySubmission).where(
        CommunitySubmission.moderation_note == INTAKE_NOTE, CommunitySubmission.resolved_at >= day_start)) or 0)
    who = submitter_key()
    spammers = set(session.scalars(select(who).where(CommunitySubmission.status == ModerationStatus.SPAM,
                                                     who.is_not(None)).distinct()))
    # Each suggestion's place among its submitter's suggestions of that Türkiye day (whatever became of them).
    local_day = func.date(func.timezone("UTC", CommunitySubmission.created_at)
                          + timedelta(hours=settings.app_utc_offset_hours))
    ranked = (select(CommunitySubmission.id, who.label("who"),
                     func.row_number().over(partition_by=(who, local_day), order_by=CommunitySubmission.id)
                     .label("place"))
              .where(CommunitySubmission.type == SubmissionType.NEW_DOMAIN).subquery())
    rows = session.execute(
        select(CommunitySubmission, ranked.c.who, ranked.c.place).join(ranked, ranked.c.id == CommunitySubmission.id)
        .where(CommunitySubmission.status == ModerationStatus.PENDING).order_by(CommunitySubmission.id)).all()
    for sub, key, place in rows:
        if key is None or key in spammers or place > settings.community_intake_per_submitter:
            counts["held"] += 1
            continue
        if room <= 0:
            counts["held"] += 1
            continue
        name = sub.submitted_domain
        if session.scalar(select(Domain.id).where(Domain.normalized_domain == name, Domain.is_active,
                                                  publishable())) is not None:
            _reject(session, sub, "already in the database")
            counts["rejected"] += 1
            continue
        bare = _same_site(session, name, sub.id)
        if bare is not None:
            _reject(session, sub, f"same site as {bare}")
            counts["rejected"] += 1
            continue
        try:
            registrable = normalize_domain(name).registrable or name
        except DomainError:
            _reject(session, sub, "not a valid domain name")
            counts["rejected"] += 1
            continue
        if _community_names(session, registrable, source.id) >= settings.community_intake_per_registrable:
            counts["held"] += 1
            continue
        dns = dns_verdict(name, resolver)
        if dns == "retry":
            counts["retry"] += 1
            continue
        if dns != "ok":
            _reject(session, sub, "does not resolve" if dns == "missing" else "resolves to a non-public address")
            counts["rejected"] += 1
            continue
        add_domains(session, [(1, name)], source=source, scan="none", reason=ScanReason.COMMUNITY)
        sub.domain_id = session.scalar(select(Domain.id).where(Domain.normalized_domain == name))
        resolve_submission(session, sub, ModerationStatus.ACCEPTED, None, INTAKE_NOTE)
        audit.record(session, action="community.intake", target_type="community_submission", target_id=sub.id,
                     before={"status": "pending"}, after={"action": "accept", "domain": name})
        session.flush()
        counts["accepted"] += 1
        room -= 1
    return counts


@celery_app.task(name="category.maintenance.community_intake", ignore_result=True, soft_time_limit=240,
                 time_limit=300)
def run_intake() -> dict[str, int]:
    with session_factory()() as session, session.begin():
        counts = intake(session, get_settings())
    log.info("community intake", extra=counts)
    return counts


# ----------------------------------------------------------------------------- the model's opinion


def verdict(kind: SubmissionType, proposed: list[str], current_primary: str | None, primary: str | None,
            secondary: list[str]) -> str:
    """Whether the model's categories back the submission: "agree", "partly" or "disagree"."""
    claimed = proposed[0] if proposed else None
    if kind == SubmissionType.CATEGORY_CORRECTION:
        return "agree" if claimed == primary else "partly" if claimed in secondary else "disagree"
    if kind == SubmissionType.FALSE_POSITIVE:  # "this category is wrong"
        return "disagree" if claimed == primary else "partly" if claimed in secondary else "agree"
    if kind == SubmissionType.FALSE_NEGATIVE:  # "this category is missing"
        return "agree" if claimed is not None and (claimed == primary or claimed in secondary) else "disagree"
    if current_primary is None:  # a confirmation of a site without a category: nothing to confirm
        return "disagree"
    return "agree" if current_primary == primary else "partly" if current_primary in secondary else "disagree"


def opinion_due():
    """Pending category submissions (not threat reports) the model has not answered yet."""
    state = CommunitySubmission.model_opinion["state"].astext
    return and_(CommunitySubmission.status == ModerationStatus.PENDING, CommunitySubmission.type.in_(OPINION_TYPES),
                CommunitySubmission.domain_id.is_not(None),
                or_(CommunitySubmission.model_opinion.is_(None), state == "waiting_scan"))


def _threat(sub: CommunitySubmission) -> bool:
    return bool(sub.proposed_category_ids) and sub.proposed_category_ids[0] in RISK_IDS


def _latest_scan(session: Session, domain_id: int) -> ScanResult | None:
    return session.scalar(select(ScanResult).where(ScanResult.domain_id == domain_id)
                          .order_by(ScanResult.created_at.desc(), ScanResult.id.desc()).limit(1))


def _usable_prediction(session: Session, scan: ScanResult) -> AIPrediction | None:
    return session.scalar(select(AIPrediction).where(AIPrediction.scan_result_id == scan.id,
                                                     AIPrediction.primary_category_id.is_not(None))
                          .order_by(AIPrediction.id.desc()).limit(1))


def opinion_for(session: Session, sub: CommunitySubmission, settings: Settings, *, provider: AIProvider | None,
                store=None, now: datetime | None = None) -> str:
    """Give ``sub`` the model's opinion, or start what it needs. Returns "done", "waiting_scan", "no_page",
    "no_answer", "retry" (provider failed; asked again next run) or "skipped"."""
    now = now or datetime.now(UTC)
    if _threat(sub):
        sub.model_opinion = {"state": "skipped", "at": now.isoformat()}
        return "skipped"
    domain = session.get(Domain, sub.domain_id)
    if domain is None:
        return "skipped"
    scan = _latest_scan(session, domain.id)
    waiting_since = None
    if sub.model_opinion and sub.model_opinion.get("state") == "waiting_scan":
        waiting_since = datetime.fromisoformat(sub.model_opinion["at"])
    fresh = scan is not None and scan.created_at >= now - timedelta(days=settings.community_opinion_max_age_days)
    if not fresh:
        if waiting_since is None:
            open_job = session.scalar(select(ScanJob.id).where(
                ScanJob.domain_id == domain.id, ScanJob.status.in_((JobStatus.QUEUED, JobStatus.RUNNING))).limit(1))
            if open_job is None:
                queue_scans(session, [domain.id], reason=ScanReason.COMMUNITY, priority=OPINION_PRIORITY,
                            requested_by_id=None)
            sub.model_opinion = {"state": "waiting_scan", "at": now.isoformat()}
            return "waiting_scan"
        if now - waiting_since < SCAN_WAIT:
            return "waiting_scan"
        if scan is None:  # the site could not be scanned: a person decides without the model
            sub.model_opinion = {"state": "no_page", "at": now.isoformat()}
            return "no_page"
    pred = _usable_prediction(session, scan)
    if pred is None:
        if provider is None:
            return "retry"
        result = provider.classify(build_input(session, scan, store, use_screenshot=settings.classify_use_screenshot))
        pred = record_prediction(session, domain, scan, result)
        if not result.ok:
            if result.status.value == "provider_error":
                return "retry"
            sub.model_opinion = {"state": "no_answer", "at": now.isoformat(), "prediction_id": pred.id}
            return "no_answer"
    primary, secondary = pred.primary_category_id, list(pred.secondary_category_ids or [])
    sub.model_opinion = {
        "state": "done", "at": now.isoformat(),
        "verdict": verdict(sub.type, list(sub.proposed_category_ids or []), domain.primary_category_id, primary,
                           secondary),
        "primary": primary, "secondary": secondary,
        "confidence": float(pred.confidence) if pred.confidence is not None else None,
        "description": pred.description, "model": pred.model, "prediction_id": pred.id,
        "page_scanned_at": scan.created_at.isoformat(),
        "injection": prediction_has_injection(session, pred.id),
    }
    return "done"


def ai_paused(session: Session, settings: Settings, now: datetime) -> bool:
    """EVREN's daily limit is used up, or this EVREN day's token cap is reached (as for discovery)."""
    if quota.quota_gate(settings).paused_until() is not None:
        return True
    return bool(settings.ai_daily_token_cap) and tokens_since(
        session, quota_day_start(now, settings.evren_quota_reset_utc_hour)) >= settings.ai_daily_token_cap


def opinions(session: Session, settings: Settings, *, provider: AIProvider | None, store=None,
             now: datetime | None = None) -> dict[str, int]:
    counts: dict[str, int] = {}
    if settings.community_opinion_batch <= 0:
        return counts
    now = now or datetime.now(UTC)
    if ai_paused(session, settings, now):
        provider = None  # answers already on file can still be used; nothing new is asked
    subs = session.scalars(select(CommunitySubmission).where(opinion_due()).order_by(CommunitySubmission.id)
                           .limit(settings.community_opinion_batch).with_for_update(skip_locked=True))
    for sub in subs:
        outcome = opinion_for(session, sub, settings, provider=provider, store=store, now=now)
        counts[outcome] = counts.get(outcome, 0) + 1
    return counts


@celery_app.task(name="category.classify.community_opinions", ignore_result=True, soft_time_limit=900,
                 time_limit=960)
def run_opinions() -> dict[str, int]:
    from ai_providers.registry import get_provider
    from crawler.storage import S3Store

    settings = get_settings()
    with session_factory()() as session, session.begin():
        counts = opinions(session, settings, provider=get_provider(settings=settings), store=S3Store(settings))
    log.info("community opinions", extra=counts)
    return counts

