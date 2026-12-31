"""Monthly numbers for the admin "İnfografik" tab: the figures behind a month's social-media post (LinkedIn etc.).

Totals only, and only what Cat-egory may publish: its own categories, the threats on its public pages, and
visitor demand as category totals. Never a looked-up name (that would say what someone asked), never the
national (USOM) list or VirusTotal answers (their terms forbid republishing them)."""
from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import Integer, func, literal_column, select
from sqlalchemy.orm import Session

from classification.engine import DETECTOR_SOURCE, OCTRYX_SOURCE, REVIEW_SOURCE
from common.config import get_settings
from database.models import (
    AIPrediction,
    AuditLog,
    ClassificationStatus,
    DataSource,
    DemandDaily,
    DetectorVerdict,
    Domain,
    DomainCategory,
    FeedDownloadDaily,
    JobStatus,
    ReviewStatus,
    ReviewTask,
    ScanJob,
    ScanResult,
    SourceLicense,
    ThreatIntelligence,
)
from database.publication import publishable
from database.session import get_session
from threats.records import domain_scoped, listed
from threats.usom import brand_of

from ..demand import local_day
from ..deps import Principal, rate_limit, require
from ..errors import ApiError
from .feeds import GUARD_FEED_PREFIX

router = APIRouter(prefix="/api/v1/admin/infographic", tags=["admin"], dependencies=[Depends(rate_limit("write"))])

PUBLISHED = (ClassificationStatus.CLASSIFIED, ClassificationStatus.VERIFIED)
OWN_SOURCES = (REVIEW_SOURCE, DETECTOR_SOURCE, OCTRYX_SOURCE)
TOP = 8


class Count(BaseModel):
    key: str
    count: int


class Totals(BaseModel):
    published: int       # published at the end of the month (classified or verified now, first seen by then)
    listed: int          # of those, without the confirmed threats: what the category lists hold ("categories" adds up to it)
    tr_listed: int       # the same for .tr names
    new_published: int   # of those, given their first main category during the month
    verified: int        # published and checked by a person
    tr_published: int    # published .tr names
    categories_used: int


class Threats(BaseModel):
    new_domains: int     # domains with a threat record first seen this month (any public source)
    own_domains: int     # of those, confirmed by our reviewers, our detector or Octryx
    by_type: list[Count]
    brands: list[Count]  # brands the new threat domains imitate (by name, or by the brand their page claimed)
    suffixes: list[Count]
    detector_pages: int = 0     # scanned pages our page-proof detector judged in the month (threats/detector.py)
    detector_positive: int = 0  # of those, pages it found proof of a threat on
    clones: int = 0             # the month's own threats whose page has word for word the text of another's
    clone_groups: int = 0       # different texts among them (threats/campaigns.py clone_groups)
    largest_clone: int = 0      # names behind the most copied one


class Demand(BaseModel):
    lookups: int
    domains: int
    feed_downloads: int
    by_category: list[Count]  # visitors (summed per day) of looked-up known names, by main category
    daily: list[Count]


class Funnel(BaseModel):
    """Discovery to verification, unique registrable domains (each a subset of the one before, except new_known)."""
    known: int             # active domains first seen before the month ended
    new_known: int         # of those, first seen in the month
    scanned: int           # unique domains with a successful whole-site scan in the month
    published: int         # with a published main category at the snapshot
    verified: int          # of those, checked by a person
    tracking_since: date | None  # first domain ever seen: in the first month every count is also a total
    first_month: bool      # tracking began in this month (known == new_known by construction)


class ThreatFlow(BaseModel):
    """Threat candidates people decide on (look-alikes, list hits, model claims), unique tasks in the month."""
    candidates: int        # opened in the month
    decided: int           # decided in the month
    confirmed: int         # decided in the month with at least one threat confirmed
    labels: int            # threat records first seen in the month (one domain can carry several)


class AiQuality(BaseModel):
    answers: int           # answers recorded in the month: the AI's, Yaş Mama's (cascade) and failed calls
    valid: int             # of those, valid JSON with known categories (format, not correctness)
    models: list[str]      # the AI models that answered (not the local classifier)
    ai_answers: int = 0    # replies the AI gave (failed calls and Yaş Mama's answers left out)
    ai_valid: int = 0      # of those, valid (format, not correctness)
    provider_errors: int = 0  # calls that got no answer: the daily token limit, timeouts, connection errors
    local_answers: int = 0    # answered by Yaş Mama alone, without asking the AI (classification/yasmama.py)
    kept_unchanged: int = 0   # re-scans of an unchanged page that kept the earlier answer without asking (unchanged.py)
    sample_n: int          # random verification sample decided in the month (published answers)
    sample_kept: int       # kept unchanged by the reviewer
    sample_low: float | None
    sample_high: float | None
    all_sample_n: int      # the same, all months (the accuracy page's figure)
    all_sample_kept: int
    hard_n: int            # unsure / disputed answers decided in the month
    hard_kept: int
    hard_low: float | None = None   # Wilson 95 % interval of hard_kept / hard_n
    hard_high: float | None = None


class Crawler(BaseModel):
    jobs: int              # whole-site scan jobs finished in the month (one domain can have several)
    succeeded: int
    failed: int            # technical failures (DNS, timeout, browser ...)
    blocked: int           # refused by policy (robots.txt, SSRF guard): not a technical failure
    unique_succeeded: int  # unique domains with a successful scan
    page_crashed: int = 0  # pages that crashed the browser by themselves (counted with "blocked", not as our failure)
    retried: int           # jobs that needed more than one attempt
    recovered: int         # of those, succeeded in the end
    errors: list[Count]
    daily: list[Count]     # unique domains successfully scanned per day


class Usage(BaseModel):
    feed_downloads: int    # requests, not installations (the browser extension's syncs apart, below)
    feed_clients: int      # distinct callers summed over days (approximate)
    formats: list[Count]
    lists: list[Count]
    guard_requests: int = 0    # Cat-Egory Guard syncs (guard-<profile>.json), hourly per browser, 304s included
    guard_browsers: int = 0    # distinct callers a day, averaged over the days with any: roughly browsers (or networks)
    lookups: int           # public API / site lookups
    lookup_daily: list[Count]


class InfographicOut(BaseModel):
    month: str
    start: str
    end: str
    complete: bool  # the month is over
    generated_at: str
    totals: Totals
    categories: list[Count]
    tr_categories: list[Count]
    threats: Threats
    demand: Demand
    funnel: Funnel
    threat_flow: ThreatFlow
    ai: AiQuality
    crawler: Crawler
    usage: Usage


def month_bounds(month: str | None, today: date) -> tuple[date, date]:
    """First day of the month and first day of the next one; default: the last finished month."""
    if month is None:
        first = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    else:
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
            raise ApiError(422, "validation_error", "month must look like 2026-10")
        first = date(int(month[:4]), int(month[5:]), 1)
        if first > today:
            raise ApiError(422, "validation_error", "that month has not started yet")
    following = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    return first, following


def _top(rows, limit: int = TOP) -> list[Count]:
    """The largest ``limit`` counts and the rest summed as "other"."""
    rows = sorted(((str(k), int(n)) for k, n in rows if k is not None and n), key=lambda r: (-r[1], r[0]))
    out = [Count(key=k, count=n) for k, n in rows[:limit]]
    rest = sum(n for _, n in rows[limit:])
    return out + ([Count(key="other", count=rest)] if rest else [])


@router.get("", response_model=InfographicOut, summary="One month's numbers for a social-media infographic")
def infographic(month: str | None = Query(None, description="YYYY-MM (Türkiye time); default: last finished month"),
                _: Principal = Depends(require("scans:read")), session: Session = Depends(get_session)) -> InfographicOut:
    settings = get_settings()
    today = local_day(datetime.now(UTC), settings)
    first, following = month_bounds(month, today)
    offset = timedelta(hours=settings.app_utc_offset_hours)
    start = datetime(first.year, first.month, 1, tzinfo=UTC) - offset
    end = datetime(following.year, following.month, 1, tzinfo=UTC) - offset

    published = (Domain.classification_status.in_(PUBLISHED), Domain.is_active, publishable(),
                 Domain.first_seen < end, Domain.primary_category_id.is_not(None))
    tr = (Domain.public_suffix == "tr") | Domain.public_suffix.like("%.tr")
    count = func.count(Domain.id)
    first_category = (select(DomainCategory.domain_id, func.min(DomainCategory.valid_from).label("first"))
                      .where(DomainCategory.is_primary).group_by(DomainCategory.domain_id).subquery())
    totals = Totals(
        published=session.scalar(select(count).where(*published)) or 0,
        new_published=session.scalar(
            select(count).join(first_category, first_category.c.domain_id == Domain.id)
            .where(*published, first_category.c.first >= start, first_category.c.first < end)) or 0,
        verified=session.scalar(select(count).where(*published, Domain.classification_status
                                                    == ClassificationStatus.VERIFIED)) or 0,
        tr_published=session.scalar(select(count).where(*published, tr)) or 0,
        categories_used=session.scalar(select(func.count(func.distinct(Domain.primary_category_id)))
                                       .where(*published)) or 0,
        listed=0, tr_listed=0)  # set below
    # Content-category charts follow the same rule as /api/v1/stats and feeds: confirmed threats leave content lists.
    by_category = (select(Domain.primary_category_id, count)
                   .where(listed(), Domain.first_seen < end, Domain.primary_category_id.is_not(None))
                   .group_by(Domain.primary_category_id))
    categories = _top(session.execute(by_category).all())
    tr_categories = _top(session.execute(by_category.where(tr)).all())
    totals.listed, totals.tr_listed = (sum(c.count for c in x) for x in (categories, tr_categories))

    rows = session.execute(
        select(ThreatIntelligence.domain_id, ThreatIntelligence.threat_type, DataSource.slug)
        .join(Domain, Domain.id == ThreatIntelligence.domain_id)
        .join(DataSource, DataSource.id == ThreatIntelligence.source_id)
        .join(SourceLicense, SourceLicense.id == DataSource.license_id)
        .where(
            ThreatIntelligence.first_seen >= start, ThreatIntelligence.first_seen < end,
            SourceLicense.redistribution_allowed, domain_scoped(), Domain.is_active, publishable(),
            ThreatIntelligence.is_active | ThreatIntelligence.raw.has_key("expired_at"),
        )).all()
    by_type: dict[str, set[int]] = {}
    types_by_domain: dict[int, set[str]] = {}
    for r in rows:
        by_type.setdefault(str(r.threat_type), set()).add(r.domain_id)
        types_by_domain.setdefault(r.domain_id, set()).add(str(r.threat_type))
    hit = {r.domain_id for r in rows}
    hosts = session.execute(select(Domain.id, Domain.normalized_domain, Domain.public_suffix)
                            .where(Domain.id.in_(hit))).all() if hit else []
    claimed = dict(session.execute(
        select(DetectorVerdict.domain_id, DetectorVerdict.signals["brand"].astext)
        .where(DetectorVerdict.domain_id.in_(hit), DetectorVerdict.positive)
        .order_by(DetectorVerdict.id)).all()) if hit else {}  # the newest verdict wins
    brands: dict[str, int] = {}
    suffixes: dict[str, int] = {}
    for i, name, suffix in hosts:
        if brand := brand_of(name, claimed.get(i), types=types_by_domain.get(i, ())):
            brands[brand] = brands.get(brand, 0) + 1
        suffixes["." + suffix] = suffixes.get("." + suffix, 0) + 1
    from threats.campaigns import clone_groups

    groups = clone_groups(session, start, end)
    judged = (DetectorVerdict.created_at >= start, DetectorVerdict.created_at < end,
              DetectorVerdict.scan_result_id.is_not(None))
    threats = Threats(
        detector_pages=session.scalar(select(func.count(func.distinct(DetectorVerdict.scan_result_id)))
                                      .where(*judged)) or 0,
        detector_positive=session.scalar(select(func.count(func.distinct(DetectorVerdict.scan_result_id)))
                                         .where(*judged, DetectorVerdict.positive)) or 0,
        clones=len(set().union(*groups)), clone_groups=len(groups),
        largest_clone=len(groups[0]) if groups else 0,
        new_domains=len(hit),
        own_domains=len({r.domain_id for r in rows if r.slug in OWN_SOURCES}),
        by_type=_top(((k, len(v)) for k, v in by_type.items()), limit=len(by_type) or 1),
        brands=[c for c in _top(brands.items()) if c.key != "other"],
        suffixes=_top(suffixes.items(), limit=6))

    in_month = (DemandDaily.day >= first, DemandDaily.day < following)
    demand = Demand(
        lookups=session.scalar(select(func.coalesce(func.sum(DemandDaily.lookups), 0)).where(*in_month)) or 0,
        domains=session.scalar(select(func.count(func.distinct(DemandDaily.domain))).where(*in_month)) or 0,
        feed_downloads=session.scalar(select(func.coalesce(func.sum(FeedDownloadDaily.downloads), 0))
                                      .where(FeedDownloadDaily.day >= first, FeedDownloadDaily.day < following,
                                             ~FeedDownloadDaily.feed.startswith(GUARD_FEED_PREFIX))) or 0,
        by_category=_top(session.execute(
            select(Domain.primary_category_id, func.sum(DemandDaily.callers))
            .join(Domain, Domain.normalized_domain == DemandDaily.domain)
            .where(*in_month, listed(), Domain.primary_category_id.is_not(None))
            .group_by(Domain.primary_category_id)).all(), limit=6),
        daily=[Count(key=d.isoformat(), count=int(n)) for d, n in session.execute(
            select(DemandDaily.day, func.sum(DemandDaily.lookups)).where(*in_month)
            .group_by(DemandDaily.day).order_by(DemandDaily.day)).all()])
    return InfographicOut(month=first.strftime("%Y-%m"), start=start.isoformat(), end=end.isoformat(),
                          complete=following <= today, generated_at=datetime.now(UTC).isoformat(), totals=totals,
                          categories=categories, tr_categories=tr_categories, threats=threats, demand=demand,
                          funnel=funnel(session, start, end, totals, offset),
                          threat_flow=threat_flow(session, start, end, sum(c.count for c in threats.by_type)),
                          ai=ai_quality(session, start, end), crawler=crawler(session, start, end, offset),
                          usage=usage(session, first, following, demand))


def funnel(session: Session, start: datetime, end: datetime, totals: Totals, offset: timedelta = timedelta()) -> Funnel:
    known = (Domain.is_active, Domain.first_seen < end)
    scanned = (select(func.count(func.distinct(ScanJob.domain_id)))
               .where(ScanJob.status == JobStatus.SUCCEEDED, ScanJob.url_id.is_(None),
                      ScanJob.finished_at >= start, ScanJob.finished_at < end))
    since = session.scalar(select(func.min(Domain.first_seen)))
    return Funnel(known=session.scalar(select(func.count(Domain.id)).where(*known)) or 0,
                  new_known=session.scalar(select(func.count(Domain.id)).where(*known, Domain.first_seen >= start)) or 0,
                  scanned=session.scalar(scanned) or 0, published=totals.published, verified=totals.verified,
                  tracking_since=(since + offset).date() if since else None,  # Türkiye's calendar day
                  first_month=since is not None and since >= start)


def threat_flow(session: Session, start: datetime, end: datetime, labels: int) -> ThreatFlow:
    from classification.engine import threat_candidate

    candidate = threat_candidate()
    opened = session.scalar(select(func.count(ReviewTask.id))
                            .where(candidate, ReviewTask.created_at >= start, ReviewTask.created_at < end)) or 0
    decided_ids = set(session.scalars(select(ReviewTask.id).where(
        candidate, ReviewTask.status == ReviewStatus.DONE, ReviewTask.decided_at >= start, ReviewTask.decided_at < end)))
    with_risk = set(session.scalars(
        select(AuditLog.after["task_id"].astext.cast(Integer))
        .where(AuditLog.action == "review.decide", AuditLog.occurred_at >= start, AuditLog.occurred_at < end,
               func.jsonb_array_length(AuditLog.after["risk"]) > 0))) if decided_ids else set()
    return ThreatFlow(candidates=opened, decided=len(decided_ids), confirmed=len(decided_ids & with_risk),
                      labels=labels)


def ai_quality(session: Session, start: datetime, end: datetime) -> AiQuality:
    from ai_providers.schemas import ValidationStatus
    from classification.accuracy import HARD_REASONS, SAMPLE_REASON, wilson
    from classification.yasmama import CASCADE_PROVIDER

    in_month = (AIPrediction.created_at >= start, AIPrediction.created_at < end)
    by = {(provider == CASCADE_PROVIDER, status): int(n) for provider, status, n in session.execute(
        select(AIPrediction.provider, AIPrediction.validation_status, func.count(AIPrediction.id))
        .where(*in_month).group_by(AIPrediction.provider, AIPrediction.validation_status))}
    answers = sum(by.values())
    valid = sum(n for (_, status), n in by.items() if status == ValidationStatus.VALID)
    local = sum(n for (is_local, _), n in by.items() if is_local)
    errors = sum(n for (is_local, status), n in by.items() if not is_local and status == ValidationStatus.PROVIDER_ERROR)
    ai_valid = sum(n for (is_local, status), n in by.items() if not is_local and status == ValidationStatus.VALID)
    kept_unchanged = session.scalar(select(func.count(ScanResult.id)).where(
        ScanResult.reused_prediction_id.is_not(None), ScanResult.url_id.is_(None),
        ScanResult.created_at >= start, ScanResult.created_at < end)) or 0
    models = sorted(m for (m,) in session.execute(select(func.distinct(AIPrediction.model)).where(
        *in_month, AIPrediction.provider != CASCADE_PROVIDER,
        AIPrediction.validation_status != ValidationStatus.PROVIDER_ERROR)) if m)
    decided = (select(ReviewTask.reason, ReviewTask.decided_at, AIPrediction.primary_category_id,
                      ReviewTask.decision_primary_id)
               .join(AIPrediction, AIPrediction.id == ReviewTask.ai_prediction_id)
               .where(ReviewTask.status == ReviewStatus.DONE, AIPrediction.primary_category_id.is_not(None),
                      ReviewTask.reason.in_((SAMPLE_REASON, *HARD_REASONS))))
    rows = session.execute(decided).all()
    month = [r for r in rows if r.decided_at is not None and start <= r.decided_at < end]
    sample = [r for r in month if r.reason == SAMPLE_REASON]
    every_sample = [r for r in rows if r.reason == SAMPLE_REASON]
    hard = [r for r in month if r.reason in HARD_REASONS]
    kept = sum(r.primary_category_id == r.decision_primary_id for r in sample)
    interval = wilson(kept, len(sample))
    hard_kept = sum(r.primary_category_id == r.decision_primary_id for r in hard)
    hard_interval = wilson(hard_kept, len(hard))
    return AiQuality(answers=answers, valid=valid, models=models, ai_answers=answers - local - errors, ai_valid=ai_valid,
                     provider_errors=errors, local_answers=local, kept_unchanged=kept_unchanged,
                     sample_n=len(sample), sample_kept=kept,
                     sample_low=interval[0] if interval else None, sample_high=interval[1] if interval else None,
                     all_sample_n=len(every_sample),
                     all_sample_kept=sum(r.primary_category_id == r.decision_primary_id for r in every_sample),
                     hard_n=len(hard), hard_kept=hard_kept, hard_low=hard_interval[0] if hard_interval else None,
                     hard_high=hard_interval[1] if hard_interval else None)


def crawler(session: Session, start: datetime, end: datetime, offset: timedelta) -> Crawler:
    finished = (ScanJob.url_id.is_(None), ScanJob.finished_at >= start, ScanJob.finished_at < end,
                ScanJob.status.in_((JobStatus.SUCCEEDED, JobStatus.FAILED, JobStatus.BLOCKED)))
    by_status = dict(session.execute(select(ScanJob.status, func.count()).where(*finished)
                                     .group_by(ScanJob.status)).all())
    retried = session.execute(select(ScanJob.status, func.count()).where(*finished, ScanJob.attempts > 1)
                              .group_by(ScanJob.status)).all()
    errors = session.execute(select(ScanJob.error_code, func.count())
                             .where(*finished, ScanJob.status != JobStatus.SUCCEEDED, ScanJob.error_code.is_not(None))
                             .group_by(ScanJob.error_code)).all()
    local_day = func.date(ScanJob.finished_at + literal_column(f"interval '{int(offset.total_seconds())} seconds'"))
    daily = session.execute(select(local_day, func.count(func.distinct(ScanJob.domain_id)))
                            .where(*finished, ScanJob.status == JobStatus.SUCCEEDED)
                            .group_by(local_day).order_by(local_day)).all()
    unique = session.scalar(select(func.count(func.distinct(ScanJob.domain_id)))
                            .where(*finished, ScanJob.status == JobStatus.SUCCEEDED)) or 0
    # a page that crashed the browser by itself (crawler/browser.py JS_HEAP_MB) is the page's doing, not our failure
    crashed = session.scalar(select(func.count()).select_from(ScanJob).where(
        *finished, ScanJob.status == JobStatus.FAILED, ScanJob.error_code == "page_crashed")) or 0
    return Crawler(jobs=sum(by_status.values()), succeeded=by_status.get(JobStatus.SUCCEEDED, 0),
                   failed=by_status.get(JobStatus.FAILED, 0) - crashed,
                   blocked=by_status.get(JobStatus.BLOCKED, 0) + crashed, page_crashed=crashed,
                   unique_succeeded=unique, retried=sum(n for _, n in retried),
                   recovered=sum(n for st, n in retried if st == JobStatus.SUCCEEDED),
                   errors=_top(errors, limit=5), daily=[Count(key=d.isoformat(), count=int(n)) for d, n in daily])


def usage(session: Session, first: date, following: date, demand: Demand) -> Usage:
    rows = session.execute(select(FeedDownloadDaily.feed, func.sum(FeedDownloadDaily.downloads),
                                  func.sum(FeedDownloadDaily.callers))
                           .where(FeedDownloadDaily.day >= first, FeedDownloadDaily.day < following)
                           .group_by(FeedDownloadDaily.feed)).all()
    guard = [r for r in rows if r[0].startswith(GUARD_FEED_PREFIX)]
    rows = [r for r in rows if not r[0].startswith(GUARD_FEED_PREFIX)]
    daily = session.execute(select(FeedDownloadDaily.day, func.sum(FeedDownloadDaily.callers))
                            .where(FeedDownloadDaily.day >= first, FeedDownloadDaily.day < following,
                                   FeedDownloadDaily.feed.startswith(GUARD_FEED_PREFIX))
                            .group_by(FeedDownloadDaily.day)).all()
    formats: dict[str, int] = {}
    lists: dict[str, int] = {}
    for feed, downloads, _ in rows:
        name, _, ext = feed.rpartition(".")
        formats[ext or "other"] = formats.get(ext or "other", 0) + int(downloads)
        lists[name or feed] = lists.get(name or feed, 0) + int(downloads)
    return Usage(feed_downloads=sum(int(d) for _, d, _ in rows), feed_clients=sum(int(c) for _, _, c in rows),
                 formats=_top(formats.items(), limit=6), lists=_top(lists.items(), limit=6),
                 guard_requests=sum(int(d) for _, d, _ in guard),
                 guard_browsers=round(sum(int(c) for _, c in daily) / len(daily)) if daily else 0,
                 lookups=demand.lookups, lookup_daily=demand.daily)
