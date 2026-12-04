"""Taking back a review decision puts the domain back as it was and opens the task again."""
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from classification.engine import record_threats
from database.models import AuditLog, ClassificationStatus, Evidence, ReviewTask, ThreatIntelligence
from tests.integration.test_classification import Scripted, current, domain, make_scan, queue_review, run


def first_task(client, admin):
    return client.get("/api/v1/admin/reviews", headers=admin).json()["items"][0]["id"]


def decide(client, admin, task_id, **body):
    r = client.post(f"/api/v1/admin/reviews/{task_id}/decision", headers=admin, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def undo(client, admin, task_id):
    return client.post(f"/api/v1/admin/reviews/{task_id}/undo", headers=admin)


def threats(engine, name="news.example.com"):
    with Session(engine) as s:
        return sorted((str(t.threat_type), t.is_active) for t in s.scalars(
            select(ThreatIntelligence).where(ThreatIntelligence.domain_id == domain(engine, name).id)))


def test_an_approval_is_taken_back(engine, client, admin):
    queue_review(engine)
    task_id = first_task(client, admin)
    decide(client, admin, task_id, action="approve")
    assert current(engine) == [("news", True, "human"), ("sports", False, "human")]

    r = undo(client, admin, task_id)
    assert r.status_code == 200 and r.json()["status"] == "open"
    assert current(engine) == []
    d = domain(engine)
    assert d.classification_status == ClassificationStatus.NEEDS_REVIEW and d.primary_category_id is None
    with Session(engine) as s:
        assert not any(s.scalars(select(Evidence.verified)))
    assert client.get("/api/v1/domain/news.example.com").json()["categories"] == []
    # the card is back in the queue and can be decided again
    assert first_task(client, admin) == task_id
    decide(client, admin, task_id, action="set", primary="sports", secondary=["news"])
    assert current(engine) == [("news", False, "human"), ("sports", True, "human")]
    assert undo(client, admin, task_id).status_code == 200
    assert undo(client, admin, task_id).json()["error"]["code"] == "not_decided"  # only once per decision


def test_the_ai_answer_comes_back_after_a_wrong_correction(engine, client, admin):
    run(engine, make_scan(engine), Scripted(confidence=0.97))  # published by the AI
    before = current(engine)
    assert before == [("news", True, "ai"), ("sports", False, "ai")]
    with Session(engine) as s, s.begin():  # a verification sample of it
        s.add(ReviewTask(domain_id=domain(engine).id, reason="verification_sample"))
    task_id = first_task(client, admin)
    decide(client, admin, task_id, action="set", primary="gambling")
    assert current(engine) == [("gambling", True, "human")]
    assert undo(client, admin, task_id).status_code == 200
    assert current(engine) == before
    d = domain(engine)
    assert (d.primary_category_id, d.secondary_categories, d.classification_status) == (
        "news", ["sports"], ClassificationStatus.CLASSIFIED)


def test_threat_flags_go_back_to_what_they_were(engine, client, admin):
    queue_review(engine)
    with Session(engine) as s, s.begin():  # an old reviewer flag, since withdrawn
        record_threats(s, domain(engine), ["scam"])
    with Session(engine) as s, s.begin():
        s.execute(update(ThreatIntelligence).values(is_active=False, deactivated_at=datetime.now(UTC)))
    task_id = first_task(client, admin)
    decide(client, admin, task_id, action="approve", risk=["phishing", "scam"])
    assert threats(engine) == [("phishing", True), ("scam", True)]
    assert undo(client, admin, task_id).status_code == 200
    assert threats(engine) == [("scam", False)]  # the new flag is gone, the old one withdrawn again
    assert client.get("/api/v1/domain/news.example.com").json()["risk"]["phishing"] is False


def test_a_withdrawal_is_taken_back(engine, client, admin):
    queue_review(engine)
    with Session(engine) as s, s.begin():
        record_threats(s, domain(engine), ["phishing"])
        s.execute(update(ReviewTask).values(reason="threat_page_changed"))
    task_id = first_task(client, admin)
    decide(client, admin, task_id, action="withdraw")
    assert threats(engine) == [("phishing", False)]
    assert undo(client, admin, task_id).status_code == 200
    assert threats(engine) == [("phishing", True)]
    with Session(engine) as s:
        assert s.scalar(select(ThreatIntelligence.deactivated_at)) is None


def test_a_rejection_is_taken_back(engine, client, admin):
    queue_review(engine)
    task_id = first_task(client, admin)
    decide(client, admin, task_id, action="reject")
    assert domain(engine).classification_status == ClassificationStatus.REANALYZE
    assert undo(client, admin, task_id).status_code == 200
    assert domain(engine).classification_status == ClassificationStatus.NEEDS_REVIEW


def test_undo_is_refused_when_it_would_be_wrong(engine, client, admin, make_key):
    queue_review(engine)
    task_id = first_task(client, admin)
    decide(client, admin, task_id, action="approve")

    other, _ = make_key("admin")
    assert undo(client, other, task_id).json()["error"]["code"] == "not_yours"

    with Session(engine) as s, s.begin():  # something else changed the domain since
        record_threats(s, domain(engine), ["malware"])
        s.execute(update(ThreatIntelligence).values(is_active=True))
    assert undo(client, admin, task_id).status_code == 200  # an unrelated new record is not this decision's
    decide(client, admin, task_id, action="set", primary="sports")
    with Session(engine) as s, s.begin():
        s.add(ReviewTask(domain_id=domain(engine).id, reason="verification_sample"))
    r = undo(client, admin, task_id)
    assert r.status_code == 409 and r.json()["error"]["code"] == "changed_since"
    with Session(engine) as s, s.begin():
        s.execute(update(ReviewTask).where(ReviewTask.id != task_id).values(status="skipped"))

    with Session(engine) as s, s.begin():
        s.get(ReviewTask, task_id).decided_at = datetime.now(UTC) - timedelta(hours=25)
    assert undo(client, admin, task_id).json()["error"]["code"] == "too_old"

    with Session(engine) as s, s.begin():  # a decision from before this release
        s.get(ReviewTask, task_id).decided_at = datetime.now(UTC)
        row = s.scalar(select(AuditLog).where(AuditLog.action == "review.decide").order_by(AuditLog.id.desc()))
        row.after = {k: v for k, v in row.after.items() if k != "undo"}
    assert undo(client, admin, task_id).json()["error"]["code"] == "no_record"
