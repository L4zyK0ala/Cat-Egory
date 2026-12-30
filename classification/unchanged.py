"""Re-scans of pages that have not changed keep their AI answer instead of asking the model again.

Most sites look the same a month later, and once the free period of the AI provider ends every answer costs credits.
A scheduled re-scan may keep the domain's current answer when all of this holds; anything else asks the model:

* the scan is a scheduled one (manual, community, import and admin re-scans always ask),
* the domain is published (classified or verified) and has no active threat record, is not a look-alike candidate
  (unless its last review was closed as a harmless name, classification/distill.py),
* the newest AI answer about the domain is valid, confident (auto-publish level), asked for no person, claims no risk,
  found no injection attempt, gave the domain's current main category and is younger than
  ``reclassify_unchanged_days`` (so prompt and model improvements still reach old answers),
* the page behind that answer and the new page have the same text fingerprint, title and final host.

A page that was only compared with an older crawler that did not record fingerprints always reaches the model again.

Answers that published nothing are not repeated either (``repeat_wait``): when the model was unsure about a page
(below ``confidence_human_review``, no risk claimed), called a watched look-alike plainly parked, or the queue's
rules found a look-alike's name harmless (classification/distill.py ``clean_name``), a scheduled
re-scan that finds the same page waits instead of asking again. The model gave that answer to that page; asking
daily only bought the same answer. An unsure page waits longer each time (twice the age of the answer, 3 to 30
days); a parked look-alike keeps its weekly check, since its page turning into a copy of the brand is what matters,
and any change to the page asks the model at once. When the page does change, ``unsure_wait`` spaces the answers
out: 1, 3, 7, then 30 days after one, two, three, four or more unsure answers in a row.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models import (
    AIPrediction,
    ClassificationStatus,
    Domain,
    ScanJob,
    ScanReason,
    ScanResult,
    ThreatIntelligence,
    ValidationStatus,
)

from .confidence import ConfidencePolicy

PUBLISHED = (ClassificationStatus.CLASSIFIED, ClassificationStatus.VERIFIED)


def _host(url: str | None) -> str | None:
    return urlsplit(url).hostname if url else None


def kept_answer(session: Session, scan: ScanResult, job: ScanJob, domain: Domain, *, policy: ConfidencePolicy,
                every_days: int, now: datetime) -> AIPrediction | None:
    """The AI answer this scan keeps without asking the model, or None when the model has to be asked."""
    from .distill import cleared_name
    from .engine import lookalike_reason, prediction_has_injection

    if every_days <= 0 or job.reason != ScanReason.SCHEDULED or not scan.content_fingerprint:
        return None
    if domain.classification_status not in PUBLISHED or domain.primary_category_id is None:
        return None
    last = session.scalar(select(AIPrediction).where(AIPrediction.domain_id == domain.id)
                          .order_by(AIPrediction.created_at.desc(), AIPrediction.id.desc()).limit(1))
    if (last is None or last.validation_status != ValidationStatus.VALID or last.scan_result_id is None
            or last.created_at < now - timedelta(days=every_days)
            or last.confidence is None or float(last.confidence) < policy.auto_approve
            or last.requires_human_review or last.risk_flags
            or last.primary_category_id != domain.primary_category_id):
        return None
    if not same_page(session.get(ScanResult, last.scan_result_id), scan) or _threatened(session, domain):
        return None
    if prediction_has_injection(session, last.id):
        return None
    if lookalike_reason(session, domain) is not None and not cleared_name(session, domain):
        return None
    return last


def same_page(seen: ScanResult | None, scan: ScanResult) -> bool:
    """The same text (fingerprint), title and final host as the page behind an earlier answer."""
    return (seen is not None and seen.id != scan.id and bool(scan.content_fingerprint)
            and seen.content_fingerprint == scan.content_fingerprint
            and (seen.page_title or "") == (scan.page_title or "") and _host(seen.final_url) == _host(scan.final_url))


def _threatened(session: Session, domain: Domain) -> bool:
    return session.scalar(select(ThreatIntelligence.id).where(ThreatIntelligence.domain_id == domain.id,
                                                              ThreatIntelligence.is_active).limit(1)) is not None


# ----------------------------------------------------------------------------- answers that published nothing

UNSURE_STEPS = (1, 3, 7, 30)  # days before asking again after 1, 2, 3, 4+ unsure answers in a row
UNSURE_MAX_DAYS = 30


def _answers(session: Session, domain_id: int, limit: int) -> list[AIPrediction]:
    """The newest valid answers about a domain (unavailable providers and broken answers are not answers)."""
    return list(session.scalars(select(AIPrediction).where(AIPrediction.domain_id == domain_id,
                                                           AIPrediction.validation_status == ValidationStatus.VALID)
                                .order_by(AIPrediction.created_at.desc(), AIPrediction.id.desc()).limit(limit)))


def unsure(answer: AIPrediction, policy: ConfidencePolicy) -> bool:
    """An answer the decision sends back for re-analysis: too unsure for a person, and no risk claimed."""
    return (answer.validation_status == ValidationStatus.VALID and answer.confidence is not None
            and float(answer.confidence) < policy.human_review and not answer.risk_flags)


def unsure_wait(session: Session, domain_id: int, policy: ConfidencePolicy, base_days: int = 1) -> int:
    """Days before asking again after an unsure answer (the newest one): longer for each unsure answer in a row."""
    streak = 0
    for answer in _answers(session, domain_id, len(UNSURE_STEPS)):
        if not unsure(answer, policy):
            break
        streak += 1
    return max(base_days, UNSURE_STEPS[min(max(streak, 1), len(UNSURE_STEPS)) - 1])


def repeat_wait(session: Session, scan: ScanResult, job: ScanJob, domain: Domain, *, policy: ConfidencePolicy,
                every_days: int, lookalike_recheck_days: int, now: datetime) -> tuple[AIPrediction, int] | None:
    """(the earlier answer, days until the next check) when a scheduled re-scan finds the same page the model was
    unsure about, or called a parked look-alike, last time; None when the model has to be asked."""
    from .distill import cleared_name
    from .engine import lookalike_reason, parked_check, prediction_has_injection

    if every_days <= 0 or job.reason != ScanReason.SCHEDULED or not scan.content_fingerprint:
        return None
    answers = _answers(session, domain.id, 1)
    if not answers:
        return None
    last = answers[0]
    if (last.scan_result_id is None or last.created_at < now - timedelta(days=every_days)
            or not same_page(session.get(ScanResult, last.scan_result_id), scan) or _threatened(session, domain)
            or prediction_has_injection(session, last.id)):
        return None
    if lookalike_reason(session, domain) is not None:
        # watched (not sent to a person) because the page was parked or the queue's rule found only the name alike
        # (classification/distill.py): the same page is still that
        if domain.classification_status != ClassificationStatus.REANALYZE:
            return None
        if parked_check(primary=last.primary_category_id, confidence=float(last.confidence) if last.confidence else None,
                        risk=last.risk_flags, injection=False, policy=policy) not in ("parked", "second_opinion") \
                and not cleared_name(session, domain):
            return None
        return last, lookalike_recheck_days
    if not unsure(last, policy):
        return None
    age_days = (now - last.created_at).total_seconds() / 86400
    return last, min(UNSURE_MAX_DAYS, max(UNSURE_STEPS[1], round(2 * age_days)))
