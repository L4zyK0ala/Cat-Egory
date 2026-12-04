"""Answers that published nothing (unsure, or a parked look-alike) are not asked again about the same page."""
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app import scan_tasks
from backend.app.classify_tasks import classify_scan, policy_from
from classification.unchanged import repeat_wait, unsure_wait
from database.models import AIPrediction, ClassificationStatus, Domain, ScanJob, ScanReason, ScanResult
from tests.integration.test_classification import S, Scripted, make_scan
from tests.integration.test_lookalike_flow import top_source  # noqa: F401 - fixture
from tests.integration.test_unchanged_pages import NAME, answered, rescan

UNSURE = {"confidence": 0.40}
PARKED = {"primary_category": "parked-domains", "secondary_categories": [], "confidence": 0.96}


def waited(engine, scan_id, now=None):
    with Session(engine) as s:
        scan = s.get(ScanResult, scan_id)
        out = repeat_wait(s, scan, s.get(ScanJob, scan.scan_job_id), s.get(Domain, scan.domain_id),
                          policy=policy_from(S), every_days=180, lookalike_recheck_days=7,
                          now=now or datetime.now(UTC))
        return None if out is None else (out[0].id, out[1])


def next_check_days(engine, name=NAME):
    with Session(engine) as s:
        d = s.scalar(select(Domain).where(Domain.normalized_domain == name))
        return round((d.next_scan - datetime.now(UTC)).total_seconds() / 86400)


# --------------------------------------------------------------------------- an unsure answer

def test_the_same_unsure_page_waits_longer_each_time(engine, clean):
    answered(engine, **UNSURE)
    with Session(engine) as s:
        answer = s.scalar(select(AIPrediction.id))
        assert s.scalar(select(Domain.classification_status)) == ClassificationStatus.REANALYZE
    assert next_check_days(engine) == 1  # the first unsure answer: tomorrow, as before
    scan_id = rescan(engine)
    now = datetime.now(UTC)
    assert waited(engine, scan_id, now + timedelta(days=1)) == (answer, 3)
    assert waited(engine, scan_id, now + timedelta(days=4)) == (answer, 8)
    assert waited(engine, scan_id, now + timedelta(days=12)) == (answer, 24)
    assert waited(engine, scan_id, now + timedelta(days=40)) == (answer, 30)


def test_a_changed_page_a_requested_scan_or_a_sure_answer_asks_the_model(engine, clean):
    answered(engine, **UNSURE)
    assert waited(engine, rescan(engine, fingerprint="f2")) is None
    assert waited(engine, rescan(engine, title="Now a shop")) is None
    assert waited(engine, rescan(engine, reason=ScanReason.MANUAL)) is None
    answered(engine)  # a confident answer: the unchanged-page rule (kept_answer) covers it, not this one
    assert waited(engine, rescan(engine)) is None


def test_unsure_answers_in_a_row_on_changing_pages_are_spaced_out(engine, clean):
    days = []
    for i in range(5):
        answered(engine, fingerprint=f"f{i}", **UNSURE)
        days.append(next_check_days(engine))
    assert days == [1, 3, 7, 30, 30]
    answered(engine, fingerprint="sure")  # a confident answer ends the streak
    answered(engine, fingerprint="again", **UNSURE)
    assert next_check_days(engine) == 1
    with Session(engine) as s:
        assert unsure_wait(s, s.scalar(select(Domain.id)), policy_from(S), base_days=2) == 2


def test_a_risk_claim_is_never_waited_out(engine, clean):
    answered(engine, risk_categories=["phishing"], confidence=0.40)
    assert waited(engine, rescan(engine)) is None


# --------------------------------------------------------------------------- a parked look-alike

def test_a_watched_parked_lookalike_keeps_its_weekly_check_without_the_model(engine, top_source):  # noqa: F811
    name = "amazom.com"
    first = make_scan(engine, name, text="Domain for sale", title="amazom.com")
    with Session(engine) as s, s.begin():
        s.get(ScanResult, first).content_fingerprint = "parked"
        out = classify_scan(s, first, S, provider=Scripted(**PARKED))
        assert (out.action, out.reason) == ("watch", "parked_lookalike")
        answer = s.scalar(select(AIPrediction.id))

    def again(fingerprint="parked", title="amazom.com"):
        scan_id = make_scan(engine, name, title=title)
        with Session(engine) as s, s.begin():
            scan = s.get(ScanResult, scan_id)
            s.get(ScanJob, scan.scan_job_id).reason = ScanReason.SCHEDULED
            scan.content_fingerprint = fingerprint
        return scan_id

    assert waited(engine, again()) == (answer, 7)
    assert waited(engine, again(fingerprint="login form")) is None  # the page changed: ask at once

    with Session(engine) as s, s.begin():  # sent to a person instead of being watched: always ask
        s.scalar(select(Domain).where(Domain.normalized_domain == name)).classification_status = \
            ClassificationStatus.NEEDS_REVIEW
    assert waited(engine, again()) is None


# --------------------------------------------------------------------------- the persist task

def test_the_persist_task_waits_instead_of_asking(engine, clean):
    answered(engine, **UNSURE)
    scan_id = rescan(engine)
    with Session(engine) as s, s.begin():
        job_id = str(s.get(ScanResult, scan_id).scan_job_id)
        assert scan_tasks.wait_for_change(s, scan_id, job_id, S)
    with Session(engine) as s:
        answer = s.scalar(select(AIPrediction.id))
        assert s.get(ScanResult, scan_id).reused_prediction_id == answer
    assert next_check_days(engine) == 3
