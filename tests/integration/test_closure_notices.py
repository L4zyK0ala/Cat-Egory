"""A site an authority closed is parked, never government; a confirmed imitation gets no category of its model's."""
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from classification.engine import apply_categories, open_review, record_threats
from classification.taxonomy import default_taxonomy
from crawler.result import CrawlResult
from database.models import AssignmentOrigin, ClassificationStatus, Domain, ThreatIntelligence
from tests.integration.test_classification import Scripted, current, domain, make_scan, reviews, run
from tests.integration.test_review_undo import decide, first_task, threats, undo
from tests.unit.test_notices import TR
from threats.lifecycle import after_scan

GOV = {"primary_category": "government", "secondary_categories": []}
BAN = "5651 sayılı Kanun uyarınca bu internet sitesi hakkında alınan karar gereği erişim engellenmiştir"


def label(engine, name, primary, origin=AssignmentOrigin.HUMAN):
    with Session(engine) as s, s.begin():
        apply_categories(s, s.get(Domain, domain(engine, name).id), primary=primary, secondary=[], confidence=None,
                         origin=origin, taxonomy=default_taxonomy(), status=ClassificationStatus.VERIFIED)


def test_a_closed_site_is_parked_whatever_the_model_says(engine, clean):
    name = "odeme.example.net"
    scan = make_scan(engine, name, text=TR, title="Bu İnternet Adresi Erişime Kapatılmıştır")
    with Session(engine) as s, s.begin():  # a candidate waits for a person
        open_review(s, s.get(Domain, domain(engine, name).id), None, "risk_claim")
    out = run(engine, scan, Scripted(**GOV, confidence=0.97, risk_categories=["scam"]))
    assert (out.action, out.reason) == ("applied", "seizure_notice")
    assert current(engine, name) == [("parked-domains", True, "rule")]
    assert reviews(engine) == [("risk_claim", "skipped")]
    # the name comes back as something else: the rule's answer does not stand in the way
    run(engine, make_scan(engine, name), Scripted(primary_category="news", secondary_categories=[], confidence=0.97))
    assert current(engine, name) == [("news", True, "ai")]


def test_a_persons_category_and_public_bodies_are_left_alone(engine, clean):
    make_scan(engine, "odeme.example.net")
    label(engine, "odeme.example.net", "finance")
    out = run(engine, make_scan(engine, "odeme.example.net", text=TR, title=""),
              Scripted(primary_category="parked-domains", secondary_categories=[], confidence=0.97))
    assert out.action == "review" and current(engine, "odeme.example.net") == [("finance", True, "human")]
    run(engine, make_scan(engine, "kurum.gov.tr", text=TR, title=""), Scripted(**GOV, confidence=0.97))
    assert current(engine, "kurum.gov.tr") == [("government", True, "ai")]


def test_an_access_ban_publishes_nothing(engine, clean):
    out = run(engine, make_scan(engine, "haber.example.net", text=BAN, title=""), Scripted(**GOV, confidence=0.97))
    assert (out.action, out.reason) == ("reanalyze", "access_ban_notice")
    assert current(engine, "haber.example.net") == [] and reviews(engine) == []
    run(engine, make_scan(engine, "gazete.example.net"), Scripted(confidence=0.97, secondary_categories=[]))
    run(engine, make_scan(engine, "gazete.example.net", text=BAN, title=""), Scripted(**GOV, confidence=0.97))
    assert current(engine, "gazete.example.net") == [("news", True, "ai")]  # what was known stays


def test_the_flag_of_a_closed_site_runs_out(engine, clean):
    name = "odeme.example.net"
    make_scan(engine, name)
    now = datetime.now(UTC)
    page = CrawlResult(job_id="x", domain=name, requested_url=f"https://{name}/", final_url=f"https://{name}/",
                       http_status=200, page_title="", text_excerpt=TR, word_count=45)
    with Session(engine) as s, s.begin():
        d = s.get(Domain, domain(engine, name).id)
        record_threats(s, d, ["scam"])
        s.flush()
        assert after_scan(s, d, page, expire_days=14, now=now) is None
        change = after_scan(s, d, page, expire_days=14, now=now + timedelta(days=15))
        assert (change.action, change.reason) == ("expire", "taken_down")


def test_threat_only_confirms_without_a_category(engine, client, admin):
    answer = dict(primary_category="banking", secondary_categories=[], confidence=0.95, risk_categories=["phishing"])
    run(engine, make_scan(engine), Scripted(**answer))
    label(engine, "news.example.com", "banking", AssignmentOrigin.AI)
    task = first_task(client, admin)
    bad = client.post(f"/api/v1/admin/reviews/{task}/decision", headers=admin,
                      json={"action": "approve", "threat_only": True})
    assert bad.status_code == 422
    decide(client, admin, task, action="approve", risk=["phishing"], threat_only=True)
    assert current(engine) == [] and threats(engine) == [("phishing", True)]
    d = domain(engine)
    assert d.primary_category_id is None and d.classification_status == ClassificationStatus.VERIFIED
    shown = client.get("/api/v1/domain/news.example.com").json()
    assert shown["categories"] == [] and shown["risk"]["phishing"] is True

    assert undo(client, admin, task).status_code == 200
    assert current(engine) == [("banking", True, "ai")] and threats(engine) == []
    decide(client, admin, task, action="approve", risk=["phishing"], threat_only=True)
    # the next answer about the same fake page neither publishes the category nor asks again
    out = run(engine, make_scan(engine), Scripted(**answer))
    assert (out.action, out.reason) == ("watch", "confirmed_threat")
    assert current(engine) == [] and [r for r in reviews(engine) if r[1] == "open"] == []
    # once the flag is gone the site is an ordinary one again
    with Session(engine) as s, s.begin():
        s.scalar(select(ThreatIntelligence)).is_active = False
    run(engine, make_scan(engine), Scripted(confidence=0.97))
    assert current(engine)[0][0] == "news"


def test_bulk_confirm_follows_the_same_rule(engine, client, admin):
    for name, primary in (("giris.example.net", "banking"), ("bahis.example.net", "illegal-gambling")):
        run(engine, make_scan(engine, name), Scripted(primary_category=primary, secondary_categories=[], confidence=0.95,
                                                      risk_categories=["phishing"]))
    items = client.get("/api/v1/admin/reviews", headers=admin).json()["items"]
    r = client.post("/api/v1/admin/reviews/bulk-confirm", headers=admin,
                    json={"items": [{"id": i["id"], "risk": ["phishing"]} for i in items]}).json()
    assert len(r["confirmed"]) == 2
    assert current(engine, "giris.example.net") == []
    assert current(engine, "bahis.example.net") == [("illegal-gambling", True, "human")]
