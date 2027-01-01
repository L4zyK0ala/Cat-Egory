"""Human review (Phase 4), AI provider status and calibration. Every decision is audit-logged."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from ai_providers.registry import available
from classification import calibration, distill
from classification.confidence import SENSITIVE
from classification.engine import (
    BRAND_WATCH_SOURCE,
    REVIEW_SOURCE,
    apply_categories,
    borrowed_category,
    clear_categories,
    open_review,
    record_threats,
    threat_candidate,
)
from classification.taxonomy import default_taxonomy
from common.config import get_settings
from common.domains import DomainError, normalize_domain
from common.timeutil import local_midnight
from database.models import (
    AIPrediction,
    AssignmentOrigin,
    ClassificationStatus,
    CommunitySubmission,
    DataSource,
    DetectorVerdict,
    Domain,
    DomainCategory,
    DomainSourceRecord,
    Evidence,
    ReviewStatus,
    ReviewTask,
    ScanResult,
)
from database.models import Screenshot as ScreenshotRow
from database.session import get_session
from threats.campaigns import RelatedIndex, related_threats
from threats.guard import protected_owner
from threats.records import withdraw

from .. import audit
from ..deps import Principal, rate_limit, require
from ..errors import ApiError
from ..services.review_undo import Change, UndoRefused, undo
from .feeds import read_object
from .sgb_view import SgbOut, sgb_listings, sgb_out
from .vt_view import VtOut, vt_listings, vt_out

router = APIRouter(prefix="/api/v1/admin", tags=["review"], dependencies=[Depends(rate_limit("write"))])


def guard_protected(session: Session, name: str) -> None:
    """Refuse a threat flag on a popular/official site unless the client confirmed it (threats/guard.py)."""
    if owner := protected_owner(session, name):
        raise ApiError(409, "protected_domain",
                       f"{name} belongs to {owner}, a popular or official site; a threat flag here is usually a "
                       "mistake. Confirm to flag it anyway.", details={"owner": owner})


def get_store():
    from crawler.storage import S3Store

    return S3Store(get_settings())


class EvidenceOut(BaseModel):
    type: str
    observation: str
    verified: bool


class PredictionOut(BaseModel):
    id: int
    provider: str
    model: str
    primary_category: str | None
    secondary_categories: list[str]
    risk_categories: list[str]
    confidence: float | None
    description: str | None = Field(description="model claim, not verified")
    validation_status: str
    evidence: list[EvidenceOut]


class FeedListingOut(BaseModel):
    source: str
    brand: str | None
    url: str | None = Field(description="the listed link: can carry a victim's address, never shown publicly")


class DetectorOut(BaseModel):
    rule: str
    positive: bool
    signals: dict
    created_at: datetime


class ReviewOut(BaseModel):
    id: int
    domain: str
    reason: str
    status: str
    created_at: datetime
    current_primary: str | None
    current_secondary: list[str]
    page_title: str | None
    final_url: str | None
    http_status: int | None
    has_screenshot: bool
    prediction: PredictionOut | None
    lookalike_of: str | None = Field(default=None, description="what the CT watch thinks it imitates")
    sgb: SgbOut | None = Field(default=None, description="national SGB/USOM list, last check (None = not checked)")
    vt: VtOut | None = Field(default=None, description="VirusTotal, last check (None = not checked or no key)")
    feeds: list[FeedListingOut] = Field(default_factory=list, description="threat lists that name the host now "
                                        "(candidates only, threats/feeds.py); internal")
    detector: DetectorOut | None = Field(default=None, description="our page-proof detector's newest verdict")
    related_threats: list[dict] = Field(default_factory=list, description="confirmed threats sharing content/IP/NS")
    suggested_risk: list[str] = Field(default_factory=list, description="bulk queue only: the threat types the "
                                      "bulk screen starts with (a suggestion; the reviewer confirms)")
    community_reports: list[str] = Field(default_factory=list, description=(
        "what visitors wrote in the reports a moderator sent to threat review (newest first, plain text): for the "
        "reviewer only, never shown to the model"))


class ReviewPage(BaseModel):
    items: list[ReviewOut]
    next_cursor: int | None


class DecisionIn(BaseModel):
    action: Literal["approve", "set", "reject", "withdraw"] = Field(
        description="approve = accept the model's categories (with no valid model category: only the risk "
                    "categories given, which are then required); set = use the categories given here; "
                    "reject = keep the current state and close the task; withdraw = take back our own threat "
                    "flags on the domain (e.g. the page was cleaned) and close the task")
    primary: str | None = None
    secondary: list[str] = Field(default_factory=list, max_length=5)
    risk: list[str] = Field(default_factory=list, description="confirmed security-threat categories")
    threat_only: bool = Field(default=False, description=(
        "with approve and risk: confirm the threats and leave the domain without a content category, because the "
        "model's category is that of the site it imitates"))
    note: str | None = Field(default=None, max_length=2000)
    confirm_protected: bool = Field(default=False, description="flag a threat on a popular or official site "
                                                               "anyway (otherwise 409 protected_domain)")


def _prediction(session: Session, prediction_id: int | None) -> PredictionOut | None:
    if prediction_id is None:
        return None
    p = session.get(AIPrediction, prediction_id)
    if p is None:
        return None
    evidence = session.scalars(select(Evidence).where(Evidence.ai_prediction_id == p.id).order_by(Evidence.id))
    return PredictionOut(
        id=p.id, provider=p.provider, model=p.model, primary_category=p.primary_category_id,
        secondary_categories=p.secondary_category_ids, risk_categories=p.risk_flags,
        confidence=float(p.confidence) if p.confidence is not None else None, description=p.description,
        validation_status=str(p.validation_status),
        evidence=[EvidenceOut(type=str(e.type), observation=e.observation, verified=e.verified) for e in evidence])


# moderation_note of a community report a moderator sent to threat review (backend/app/api/community.py)
THREAT_REVIEW_NOTE = "sent to threat review"


def _community_reports(session: Session, domain_id: int) -> list[str]:
    return [c for c in session.scalars(
        select(CommunitySubmission.comment).where(CommunitySubmission.domain_id == domain_id,
                                                  CommunitySubmission.moderation_note.startswith(THREAT_REVIEW_NOTE))
        .order_by(CommunitySubmission.id.desc()).limit(5)) if c]


def _latest_scan(session: Session, domain_id: int) -> ScanResult | None:
    return session.scalar(select(ScanResult).where(ScanResult.domain_id == domain_id)
                          .order_by(ScanResult.created_at.desc()).limit(1))


def _review_out(session: Session, task: ReviewTask, related: RelatedIndex | None = None) -> ReviewOut:
    domain = session.get(Domain, task.domain_id)
    scan = _latest_scan(session, domain.id)
    shot = session.scalar(select(ScreenshotRow.id).where(ScreenshotRow.scan_result_id == scan.id)) if scan else None
    label = session.scalar(select(DomainSourceRecord.source_category)
                           .join(DataSource, DataSource.id == DomainSourceRecord.source_id)
                           .where(DomainSourceRecord.domain_id == domain.id, DataSource.slug == BRAND_WATCH_SOURCE))
    return ReviewOut(
        id=task.id, domain=domain.normalized_domain, reason=task.reason, status=str(task.status),
        created_at=task.created_at, current_primary=domain.primary_category_id,
        current_secondary=domain.secondary_categories, page_title=scan.page_title if scan else None,
        final_url=scan.final_url if scan else None, http_status=scan.http_status if scan else None,
        has_screenshot=shot is not None, prediction=_prediction(session, task.ai_prediction_id),
        lookalike_of=label.removeprefix("look-alike: ") if label else None,
        sgb=sgb_out(sgb_listings(session, {domain.id}).get(domain.id)),
        vt=vt_out(vt_listings(session, {domain.id}).get(domain.id), domain.normalized_domain),
        feeds=_feeds(session, domain.normalized_domain), detector=_detector(session, domain.id),
        related_threats=related_threats(session, scan, index=related),
        community_reports=_community_reports(session, domain.id))


def _feeds(session: Session, host: str) -> list[FeedListingOut]:
    from threats.feeds import listing

    slugs = dict(session.execute(select(DataSource.id, DataSource.slug)).all())
    return [FeedListingOut(source=slugs.get(e.source_id, "?"), brand=e.brand, url=e.url) for e in listing(session, host)]


def _detector(session: Session, domain_id: int) -> DetectorOut | None:
    row = session.scalar(select(DetectorVerdict).where(DetectorVerdict.domain_id == domain_id)
                         .order_by(DetectorVerdict.created_at.desc(), DetectorVerdict.id.desc()).limit(1))
    return DetectorOut(rule=row.rule, positive=row.positive, signals=row.signals, created_at=row.created_at) if row else None


def _distilled(session: Session) -> dict[str, list[distill.Card]]:
    from ..classify_tasks import policy_from

    settings = get_settings()
    return distill.sort_queue(session, policy_from(settings), distill=settings.queue_distill)


def cards_done_today(session: Session) -> int:
    """Reviews decided one by one today (Türkiye time): what counts towards the daily list (the random
    checks and the bulk screen are apart)."""
    settings = get_settings()
    return session.scalar(select(func.count()).select_from(ReviewTask).where(
        ReviewTask.status == ReviewStatus.DONE,
        ReviewTask.decided_at >= local_midnight(datetime.now(UTC), settings.app_utc_offset_hours),
        ReviewTask.reason.not_in(distill.SAMPLE_REASONS),
        func.coalesce(ReviewTask.decision_note, "") != distill.BULK_NOTE)) or 0


class QueueCounts(BaseModel):
    today: int = Field(description="cards left on today's list")
    target: int = Field(description="cards a day (CATEGORY_REVIEW_DAILY_TARGET)")
    done_today: int
    categories: int
    threats: int
    bulk: int = Field(description="candidates to confirm on the bulk screen")
    sample: int = Field(description="published answers drawn at random, waiting for a check")
    waiting: int = Field(description="look-alikes waiting for VirusTotal's second answer (not shown)")
    settling: int = Field(description="answered by a rule, closed within minutes")


@router.get("/review-counts", response_model=QueueCounts, summary="How the open reviews divide")
def review_counts(_: Principal = Depends(require("reviews:write")), session: Session = Depends(get_session)) -> QueueCounts:
    return queue_counts(session)


def queue_counts(session: Session) -> QueueCounts:
    groups, target, done = _distilled(session), get_settings().review_daily_target, cards_done_today(session)
    cards = groups["card"]
    threats = sum(c.threat for c in cards)
    return QueueCounts(today=min(len(cards), max(0, target - done)), target=target, done_today=done,
                       categories=len(cards) - threats, threats=threats, bulk=len(groups["bulk"]),
                       sample=len(groups["sample"]),
                       waiting=len(groups["wait"]), settling=sum(len(groups[r]) for r in distill.SETTLED))


def _sorted_page(session: Session, queue: str, limit: int, skip: int) -> ReviewPage:
    groups = _distilled(session)
    if queue == "bulk":
        cards = distill.ordered(groups["bulk"])
    elif queue == "sample":
        cards = groups["sample"]
    elif queue == "today":
        cards = distill.mixed(groups["card"])[:max(0, get_settings().review_daily_target - cards_done_today(session))]
    else:
        cards = distill.ordered([c for c in groups["card"] if queue == "all" or c.threat == (queue == "threats")])
    page = cards[skip:skip + limit]
    tasks = {t.id: t for t in session.scalars(select(ReviewTask).where(ReviewTask.id.in_([c.task_id for c in page])))}
    related = RelatedIndex(session) if page else None
    items = []
    for c in page:
        out = _review_out(session, tasks[c.task_id], related)
        out.suggested_risk = distill.suggested_risk(c) if queue == "bulk" else []
        items.append(out)
    return ReviewPage(items=items, next_cursor=skip + limit if len(cards) > skip + limit else None)


@router.get("/reviews", response_model=ReviewPage, summary="Review queue")
def list_reviews(status: Literal["open", "done", "skipped"] = "open", limit: int = Query(20, ge=1, le=100),
                 cursor: int | None = None,
                 queue: Literal["all", "categories", "threats", "today", "bulk", "sample"] = Query(
                     "all", description="categories = which category is right; threats = look-alike and "
                                        "threat-claim candidates (is this dangerous?); today = the most important of "
                                        "both, as many as are left of the day's target; bulk = candidates of the "
                                        "kinds people nearly always flag; sample = published answers drawn at "
                                        "random for checking"),
                 order: Literal["oldest", "important"] = Query(
                     "oldest", description="important: the riskiest first, without the bulk queue and without what a "
                                           "rule answers (classification/distill.py); page with skip, not cursor. "
                                           "Always so for today, bulk and sample"),
                 skip: int = Query(0, ge=0, le=20_000, description="order=important: cards to pass over"),
                 _: Principal = Depends(require("reviews:write")),
                 session: Session = Depends(get_session)) -> ReviewPage:
    if queue in ("today", "bulk", "sample") or order == "important":
        if status != "open":
            raise ApiError(422, "validation_error", "only open reviews can be sorted by importance")
        return _sorted_page(session, queue, limit, skip)
    stmt = select(ReviewTask).where(ReviewTask.status == status).order_by(ReviewTask.id).limit(limit + 1)
    if queue != "all":
        stmt = stmt.where(threat_candidate() if queue == "threats" else ~threat_candidate())
    if cursor:
        stmt = stmt.where(ReviewTask.id > cursor)
    tasks = list(session.scalars(stmt))
    next_cursor = tasks[limit - 1].id if len(tasks) > limit else None
    related = RelatedIndex(session) if tasks else None  # once for the page, not once per card
    return ReviewPage(items=[_review_out(session, t, related) for t in tasks[:limit]], next_cursor=next_cursor)


class SampleIn(BaseModel):
    n: int = Field(20, ge=1, le=50, description="how many published AI classifications to add for verification")
    by_category: bool = Field(False, description="spread over the categories with the fewest checks so far (random "
                                                 "within each); counts per category, not towards the overall figure")


@router.post("/reviews/sample", summary="Queue a random sample of published AI classifications for human verification")
def sample_for_verification(body: SampleIn, request: Request, principal: Principal = Depends(require("reviews:write")),
                            session: Session = Depends(get_session)) -> dict:
    """Confident AI answers are published without a person. Verifying a random sample of them turns them into
    human-verified data and measures the model's real accuracy (calibration report)."""
    open_task = exists(select(ReviewTask.id).where(ReviewTask.domain_id == Domain.id,
                                                   ReviewTask.status == ReviewStatus.OPEN))
    rows = session.execute(
        select(Domain, DomainCategory.ai_prediction_id)
        .join(DomainCategory, DomainCategory.domain_id == Domain.id)
        .where(Domain.is_active, Domain.classification_status == ClassificationStatus.CLASSIFIED,
               DomainCategory.valid_to.is_(None), DomainCategory.is_primary,
               DomainCategory.origin == AssignmentOrigin.AI, DomainCategory.ai_prediction_id.is_not(None), ~open_task)
        .order_by(func.random()).limit(5000 if body.by_category else body.n)).all()
    reason = "verification_sample"
    if body.by_category:
        rows = _spread_over_categories(session, rows, body.n)
        reason = "verification_category"
    for domain, prediction_id in rows:
        open_review(session, domain, session.get(AIPrediction, prediction_id), reason)
    audit.record(session, action="review.sample", target_type="review",
                 after={"created": len(rows), "by_category": body.by_category},
                 principal=principal, request_id=getattr(request.state, "request_id", None))
    session.commit()
    return {"created": len(rows)}


def _spread_over_categories(session: Session, rows: list, n: int) -> list:
    """From randomly ordered candidates, one per category at a time, categories with the fewest finished checks
    first, until ``n``. Within a category the pick stays random, so each category's figure is unbiased."""
    from classification.accuracy import CATEGORY_SAMPLE_REASON, SAMPLE_REASON

    checked = dict(session.execute(
        select(AIPrediction.primary_category_id, func.count())
        .join(ReviewTask, ReviewTask.ai_prediction_id == AIPrediction.id)
        .where(ReviewTask.status == ReviewStatus.DONE,
               ReviewTask.reason.in_((SAMPLE_REASON, CATEGORY_SAMPLE_REASON)))
        .group_by(AIPrediction.primary_category_id)).all())
    by_category: dict[str, list] = {}
    for domain, prediction_id in rows:
        by_category.setdefault(domain.primary_category_id or "", []).append((domain, prediction_id))
    picked: list = []
    while len(picked) < n and any(by_category.values()):
        category = min((c for c, left in by_category.items() if left), key=lambda c: (checked.get(c, 0), c))
        picked.append(by_category[category].pop(0))
        checked[category] = checked.get(category, 0) + 1
    return picked


@router.get("/reviews/{task_id}", response_model=ReviewOut, summary="One review task")
def get_review(task_id: int, _: Principal = Depends(require("reviews:write")),
               session: Session = Depends(get_session)) -> ReviewOut:
    task = session.get(ReviewTask, task_id)
    if task is None:
        raise ApiError(404, "not_found", "review task not found")
    return _review_out(session, task)


@router.post("/reviews/{task_id}/decision", response_model=ReviewOut, summary="Decide a review task")
def decide_review(task_id: int, body: DecisionIn, request: Request,
                  principal: Principal = Depends(require("reviews:write")),
                  session: Session = Depends(get_session)) -> ReviewOut:
    task = _decide(session, task_id, body, principal, getattr(request.state, "request_id", None))
    session.commit()
    return _review_out(session, task)


class BulkItem(BaseModel):
    id: int
    risk: list[str] = Field(min_length=1, max_length=8, description="the threat types the reviewer confirms")


class BulkIn(BaseModel):
    items: list[BulkItem] = Field(min_length=1, max_length=100)


class BulkRefused(BaseModel):
    id: int
    code: str
    message: str


class BulkOut(BaseModel):
    confirmed: list[int]
    refused: list[BulkRefused] = Field(description="left open: decided meanwhile, or a popular or official site, "
                                                   "which is only ever flagged from its own card")


@router.post("/reviews/bulk-confirm", response_model=BulkOut, summary="Confirm several threat candidates at once")
def bulk_confirm(body: BulkIn, request: Request, principal: Principal = Depends(require("reviews:write")),
                 session: Session = Depends(get_session)) -> BulkOut:
    """The same decision as "approve" with threat types on each card, one record per site, so each can be taken back
    on its own."""
    done, refused = [], []
    for item in body.items:
        prediction = session.scalar(select(AIPrediction.primary_category_id).join(
            ReviewTask, ReviewTask.ai_prediction_id == AIPrediction.id).where(ReviewTask.id == item.id))
        decision = DecisionIn(action="approve", risk=item.risk, note=distill.BULK_NOTE,
                              threat_only=borrowed_category(prediction, item.risk))
        try:
            with session.begin_nested():
                _decide(session, item.id, decision, principal, getattr(request.state, "request_id", None))
        except ApiError as exc:
            refused.append(BulkRefused(id=item.id, code=exc.code, message=exc.message))
        else:
            done.append(item.id)
    session.commit()
    return BulkOut(confirmed=done, refused=refused)


def _decide(session: Session, task_id: int, body: DecisionIn, principal: Principal, request_id: str | None) -> ReviewTask:
    """One decision in the caller's transaction (not committed)."""
    task = session.get(ReviewTask, task_id, with_for_update=True)
    if task is None:
        raise ApiError(404, "not_found", "review task not found")
    if task.status != ReviewStatus.OPEN:
        raise ApiError(409, "already_decided", f"task is {task.status}")
    domain = session.get(Domain, task.domain_id, with_for_update=True)
    taxonomy = default_taxonomy()
    before = {"primary": domain.primary_category_id, "secondary": domain.secondary_categories,
              "status": str(domain.classification_status)}
    change = Change.start(session, domain, task.ai_prediction_id)  # what it changes, so it can be taken back
    risk_ids = set(taxonomy.assignable_ids("risk"))
    bad_risk = [r for r in body.risk if r not in risk_ids]
    if bad_risk:
        raise ApiError(422, "invalid_category", f"unknown security-threat categories: {bad_risk}")
    if body.risk and not body.confirm_protected:
        guard_protected(session, domain.normalized_domain)
    if body.threat_only and (body.action != "approve" or not body.risk):
        raise ApiError(422, "validation_error", "threat_only goes with approve and at least one risk category")
    withdrawn = 0
    if body.action == "reject" and body.risk:
        # "Reject" means "not this answer" (on a threat candidate: "not a threat"); it must never flag one.
        raise ApiError(422, "validation_error", "reject takes no risk categories; use approve or set to confirm "
                                                "a threat")
    if body.action == "withdraw":
        if body.risk:
            raise ApiError(422, "validation_error", "withdraw takes no risk categories")
        withdrawn = withdraw(session, domain=domain)
        if not withdrawn:
            raise ApiError(409, "nothing_to_withdraw", "the domain has no active threat flag of ours")

    primary, secondary, confidence = None, [], None
    if body.threat_only:
        clear_categories(session, domain, status=ClassificationStatus.VERIFIED)
    elif body.action == "approve":
        pred = session.get(AIPrediction, task.ai_prediction_id) if task.ai_prediction_id else None
        if (pred is None or pred.primary_category_id is None) and not body.risk:
            raise ApiError(409, "nothing_to_approve", "this task has no valid model prediction; use action=set")
        if pred is not None and pred.primary_category_id is not None:
            # A person confirmed it: the model's self-reported confidence no longer describes this assignment.
            primary, secondary = pred.primary_category_id, pred.secondary_category_ids
            session.execute(Evidence.__table__.update().where(Evidence.ai_prediction_id == pred.id)
                            .values(verified=True))
        # else: no model category, but the person confirms the threats; the categories stay as they are
    elif body.action == "set":
        if not body.primary:
            raise ApiError(422, "validation_error", "primary is required for action=set")
        primary, secondary = body.primary, body.secondary

    if primary is not None:
        try:
            apply_categories(session, domain, primary=primary, secondary=secondary, confidence=confidence,
                             origin=AssignmentOrigin.HUMAN, taxonomy=taxonomy, status=ClassificationStatus.VERIFIED,
                             prediction_id=task.ai_prediction_id, user_id=principal.user_id,
                             source_slug=REVIEW_SOURCE)
        except ValueError as exc:
            raise ApiError(422, "invalid_category", str(exc)) from exc
    elif not body.threat_only and domain.classification_status == ClassificationStatus.NEEDS_REVIEW:
        domain.classification_status = ClassificationStatus.REANALYZE  # rejected and nothing better known
    if body.risk:
        record_threats(session, domain, body.risk, source_slug=REVIEW_SOURCE, reference=f"review:{task.id}")

    task.status, task.decided_by_id, task.decided_at = ReviewStatus.DONE, principal.user_id, datetime.now(UTC)
    task.decision_primary_id, task.decision_secondary_ids = primary, secondary
    task.decision_note = body.note
    audit.record(session, action="review.decide", target_type="domain", target_id=domain.normalized_domain,
                 before=before, after={"action": body.action, "primary": primary, "secondary": secondary,
                                       "risk": body.risk, "threat_only": body.threat_only, "task_id": task.id,
                                       "withdrawn": withdrawn,
                                       "undo": change.finish(session, domain, task.ai_prediction_id)},
                 principal=principal, request_id=request_id)
    return task


@router.post("/reviews/{task_id}/undo", response_model=ReviewOut,
             summary="Take back a review decision (the person who made it, within 24 hours)")
def undo_review(task_id: int, request: Request, principal: Principal = Depends(require("reviews:write")),
                session: Session = Depends(get_session)) -> ReviewOut:
    """Puts back the categories, threat records and status the decision changed and opens the task again. Refused
    (409) when the domain changed after the decision, for someone else's decision, after 24 hours, and for
    decisions made before this was possible."""
    task = session.get(ReviewTask, task_id, with_for_update=True)
    if task is None:
        raise ApiError(404, "not_found", "review task not found")
    decided = {"primary": task.decision_primary_id, "secondary": task.decision_secondary_ids}
    try:
        undone = undo(session, task, user_id=principal.user_id)
    except UndoRefused as exc:
        raise ApiError(409, exc.code, exc.message) from exc
    audit.record(session, action="review.undo", target_type="domain",
                 target_id=session.get(Domain, task.domain_id).normalized_domain, before=decided,
                 after={"task_id": task.id, **undone}, principal=principal,
                 request_id=getattr(request.state, "request_id", None))
    session.commit()
    return _review_out(session, task)


@router.get("/domains/{domain}/screenshot", summary="Latest screenshot of a domain (private artefact)",
            responses={200: {"content": {"image/png": {}}}})
def screenshot(domain: str, _: Principal = Depends(require("reviews:write")),
               session: Session = Depends(get_session), store=Depends(get_store)) -> Response:
    try:
        name = normalize_domain(domain).ascii
    except DomainError as exc:
        raise ApiError(422, "invalid_domain", str(exc)) from exc
    row = session.execute(
        select(ScreenshotRow).join(ScanResult, ScanResult.id == ScreenshotRow.scan_result_id)
        .join(Domain, Domain.id == ScanResult.domain_id).where(Domain.normalized_domain == name)
        .order_by(ScreenshotRow.created_at.desc()).limit(1)).scalar()
    if row is None:
        raise ApiError(404, "not_found", "no screenshot for this domain")
    # Served with a restrictive CSP and as an attachment-safe image; the bytes come from our own capture.
    body = read_object(store, row.object_key, missing_message="screenshot not found in storage")
    return Response(body, media_type="image/png",
                    headers={"Cache-Control": "private, max-age=300", "Content-Security-Policy": "default-src 'none'",
                             "X-Content-Type-Options": "nosniff"})


def ask_worker(probe: bool) -> dict | None:
    """The API container has no AI key by design; the worker that classifies reports its own provider status."""
    from ..worker import celery_app

    try:
        return celery_app.send_task("category.maintenance.provider_health", kwargs={"probe": probe},
                                    queue="maintenance").get(timeout=300 if probe else 15)
    except Exception:  # noqa: BLE001 - timeout, broker down, worker error: reported as unknown
        return None


@router.get("/providers", summary="AI provider status (reported by the classification worker)")
def providers(probe: bool = Query(False, description="send one small live request (uses quota, can take minutes)"),
              _: Principal = Depends(require("reviews:write"))) -> dict:
    settings = get_settings()
    worker = ask_worker(probe)
    active = worker or {"provider": settings.ai_provider, "model": None, "status": "unknown",
                        "detail": "the classification worker did not answer", "supports_images": None,
                        "second_opinion": None}
    return {
        "available": available(),
        "active": {k: active.get(k) for k in ("provider", "model", "status", "detail", "supports_images")},
        "second_opinion": active.get("second_opinion"),
        "policy": {"auto_approve": settings.confidence_auto_approve,
                   "auto_approve_ordinary": settings.confidence_auto_approve_ordinary,
                   "sensitive_categories": sorted(SENSITIVE),
                   "extra_validation": settings.confidence_extra_validation,
                   "human_review": settings.confidence_human_review},
    }


@router.get("/calibration", summary="Model accuracy per confidence band (from human reviews)")
def calibration_report(_: Principal = Depends(require("reviews:write")),
                       session: Session = Depends(get_session)) -> dict:
    return calibration.report(session)


def send_task(name: str) -> None:
    from ..worker import celery_app

    celery_app.send_task(name)


@router.post("/feeds/build", status_code=202, summary="Rebuild feeds now (normally hourly)")
def build_feeds(request: Request, principal: Principal = Depends(require("reviews:write")),
                session: Session = Depends(get_session)) -> dict:
    send_task("category.feeds.build")
    audit.record(session, action="feeds.build", target_type="feeds", principal=principal,
                 request_id=getattr(request.state, "request_id", None))
    session.commit()
    return {"queued": True}
