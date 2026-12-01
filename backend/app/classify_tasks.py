"""Classification on the core worker (queue ``classify``): runs after a scan succeeded."""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_providers.base import AIProvider
from ai_providers.registry import get_provider, get_second_opinion
from ai_providers.schemas import ClassificationInput
from classification.confidence import ConfidencePolicy
from classification.engine import (
    Outcome,
    build_input,
    decide,
    is_lookalike_reason,
    lookalike_verdict,
    name_suggestion_due,
    settle_parked_lookalike,
    settle_with_second_opinion,
    suggest_from_name,
)
from classification.taxonomy import default_taxonomy, load_taxonomy
from common.config import Settings, get_settings
from database.models import AIPrediction, Domain, ReviewStatus, ReviewTask, ScanResult
from database.session import session_factory

from .worker import celery_app

log = logging.getLogger("category.classify")


def policy_from(settings: Settings) -> ConfidencePolicy:
    return ConfidencePolicy(auto_approve=settings.confidence_auto_approve,
                            extra_validation=settings.confidence_extra_validation,
                            human_review=settings.confidence_human_review,
                            auto_approve_ordinary=settings.confidence_auto_approve_ordinary)


def classify_scan(session: Session, scan_result_id: int, settings: Settings, *, provider: AIProvider,
                  second: AIProvider | None = None, store=None) -> Outcome | None:
    scan = session.get(ScanResult, scan_result_id)
    if scan is None:
        return None
    domain = session.get(Domain, scan.domain_id, with_for_update=True)
    taxonomy = load_taxonomy(settings.taxonomy_path) if settings.taxonomy_path else default_taxonomy()
    data = build_input(session, scan, store, use_screenshot=settings.classify_use_screenshot)
    local_guess = None
    result = None
    if settings.local_cascade and store is not None:
        from classification.yasmama import cascade_classify

        try:
            with session.begin_nested():
                cascaded = cascade_classify(session, domain, scan, data, store, settings, taxonomy_version=taxonomy.version)
            if cascaded is not None:
                result, local_guess = cascaded
        except Exception:  # noqa: BLE001 - cascade failure must fall back cleanly to the AI provider
            log.warning("local cascade failed; falling back to AI provider", extra={"scan_result_id": scan.id}, exc_info=True)
    if result is None:
        result = provider.classify(data)
    outcome = decide(session, domain, scan, result, taxonomy=taxonomy, policy=policy_from(settings), data=data,
                     second_provider=second, reanalyze_days=settings.reanalyze_days,
                     lookalike_recheck_days=settings.lookalike_recheck_days)
    if local_guess is not None:
        local_guess.ai_prediction_id = outcome.prediction_ids[0] if outcome.prediction_ids else None
        session.add(local_guess)
    elif settings.local_shadow and store is not None and outcome.action != "retry":
        shadow_guess(session, scan, outcome.prediction_ids[0] if outcome.prediction_ids else None, store)
    if outcome.action != "retry":
        detector_check(session, domain, scan, data, settings)
    return outcome


def detector_check(session: Session, domain: Domain, scan: ScanResult, data, settings: Settings) -> None:
    """Our page-proof threat detector (threats/detector.py): shadow verdicts, and flags once proven and allowed.
    A failure in it never affects the classification it runs after."""
    from threats.detector import check

    try:
        with session.begin_nested():
            check(session, domain, scan, data, settings)
    except Exception:  # noqa: BLE001 - the detector must never break classification
        log.warning("threat detector failed", extra={"scan_result_id": scan.id}, exc_info=True)


def shadow_guess(session: Session, scan: ScanResult, ai_prediction_id: int | None, store) -> None:
    """The local classifier's guess next to the AI answer (Yaş Mama, classification/yasmama.py). It publishes nothing, and a
    failure here (no model yet, storage down) never affects the classification it runs beside."""
    from classification.yasmama import shadow

    try:
        with session.begin_nested():
            shadow(session, scan, ai_prediction_id, store)
    except Exception:  # noqa: BLE001 - shadow mode must never break classification
        log.warning("local shadow guess failed", extra={"scan_result_id": scan.id}, exc_info=True)


@celery_app.task(name="category.classify.yasmama_train", ignore_result=True, soft_time_limit=1800, time_limit=1900)
def yasmama_train() -> str:
    """Weekly retraining of Yaş Mama while shadow mode is on (no AI calls)."""
    from classification.yasmama import train
    from crawler.storage import S3Store

    settings = get_settings()
    if not settings.local_shadow:
        return "off"
    with session_factory()() as session, session.begin():
        result = train(session, S3Store(settings), settings)
    if isinstance(result, str):
        log.info("local model not trained", extra={"reason": result})
        return "skipped"
    return result.version


@celery_app.task(name="category.classify.scan", bind=True, ignore_result=True, max_retries=3,
                 soft_time_limit=600, time_limit=660)
def classify(self, scan_result_id: int) -> str | None:
    from crawler.storage import S3Store

    settings = get_settings()
    with session_factory()() as session, session.begin():
        outcome = classify_scan(session, scan_result_id, settings, provider=get_provider(settings=settings),
                                second=get_second_opinion(settings), store=S3Store(settings))
    if outcome is None:
        return None
    log.info("classified", extra={"scan_result_id": scan_result_id, "action": outcome.action, "reason": outcome.reason})
    if outcome.action == "retry":  # provider unavailable: the prediction row records the error; try again later
        raise self.retry(countdown=300 * (self.request.retries + 1))
    return outcome.action


def second_opinion_for_task(session: Session, task_id: int, settings: Settings, *, second: AIProvider,
                            store=None) -> str:
    """Ask the second model about one open ``needs_extra_validation`` review (see settle_with_second_opinion)."""
    task = session.get(ReviewTask, task_id, with_for_update=True)
    if task is None or task.status != ReviewStatus.OPEN or not (
            task.reason == "needs_extra_validation" or is_lookalike_reason(task.reason)):
        return "skipped"
    first = session.get(AIPrediction, task.ai_prediction_id) if task.ai_prediction_id else None
    scan = session.get(ScanResult, first.scan_result_id) if first and first.scan_result_id else None
    if scan is None:
        return "skipped"  # nothing to show the second model; a person decides
    if is_lookalike_reason(task.reason) and lookalike_verdict(session, task, first, policy_from(settings)) \
            != "second_opinion":
        return "skipped"  # not an unsure parked page, or the second model already answered (queued twice)
    taxonomy = load_taxonomy(settings.taxonomy_path) if settings.taxonomy_path else default_taxonomy()
    result = second.classify(build_input(session, scan, store, use_screenshot=settings.classify_use_screenshot))
    if is_lookalike_reason(task.reason):  # a parked look-alike the first model was 0.70-0.89 sure about
        return settle_parked_lookalike(session, task, scan, result, policy=policy_from(settings),
                                       recheck_days=settings.lookalike_recheck_days)
    return settle_with_second_opinion(session, task, scan, result, taxonomy=taxonomy, policy=policy_from(settings))


@celery_app.task(name="category.classify.second_opinion", bind=True, ignore_result=True, max_retries=3,
                 soft_time_limit=600, time_limit=660)
def second_opinion(self, task_id: int) -> str | None:
    from crawler.storage import S3Store

    settings = get_settings()
    second = get_second_opinion(settings)
    if second is None:
        log.warning("second opinion requested but CATEGORY_EVREN_SECOND_MODEL is not set")
        return None
    with session_factory()() as session, session.begin():
        outcome = second_opinion_for_task(session, task_id, settings, second=second, store=S3Store(settings))
    log.info("second opinion", extra={"review_task_id": task_id, "outcome": outcome})
    if outcome == "error":  # provider unavailable; the task stays open, try again later
        raise self.retry(countdown=300 * (self.request.retries + 1))
    return outcome


def scan_result_for_job(session: Session, job_id: str) -> int | None:
    import uuid

    return session.scalar(select(ScanResult.id).where(ScanResult.scan_job_id == uuid.UUID(job_id)))


def suggest_by_name(session: Session, domain_id: int, settings: Settings, *, provider: AIProvider) -> str:
    """robots.txt closes this site to bots: ask the model what it knows about the name; a person decides."""
    domain = session.get(Domain, domain_id, with_for_update=True)
    if domain is None or not domain.is_active or not name_suggestion_due(session, domain):
        return "skipped"
    name = domain.normalized_domain
    data = ClassificationInput(url=f"https://{name}/", domain=name, not_fetched="robots_disallowed")
    return suggest_from_name(session, domain, provider.classify(data))


@celery_app.task(name="category.classify.name_only", bind=True, ignore_result=True, max_retries=3,
                 soft_time_limit=600, time_limit=660)
def name_only(self, domain_id: int) -> str:
    settings = get_settings()
    with session_factory()() as session, session.begin():
        outcome = suggest_by_name(session, domain_id, settings, provider=get_provider(settings=settings))
    log.info("name-only suggestion", extra={"domain_id": domain_id, "action": outcome})
    if outcome == "retry":
        raise self.retry(countdown=300 * (self.request.retries + 1))
    return outcome
