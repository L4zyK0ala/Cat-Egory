"""Distilling the review queue (classification/distill.py): what a rule answers, what a person still sees and how."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from classification import distill
from classification.confidence import DEFAULT_POLICY
from classification.engine import REVIEW_SOURCE, apply_categories, open_review, record_threats
from classification.taxonomy import default_taxonomy
from common.config import Settings, get_settings
from database.models import (
    AssignmentOrigin,
    AuditLog,
    ClassificationStatus,
    DataSource,
    DemandDaily,
    DetectorVerdict,
    Domain,
    DomainSourceRecord,
    ExternalListing,
    ReviewStatus,
    ReviewTask,
    ScanJob,
    ScanReason,
    ScanResult,
    ThreatIntelligence,
)
from tests.integration.test_classification import Scripted, current, domain, make_scan, run

UNSURE = {"confidence": 0.6, "secondary_categories": []}


@pytest.fixture(autouse=True)
def rules_off(engine, monkeypatch):
    """The default, whatever a local .env says; a test turns the rules on itself."""
    monkeypatch.setattr(get_settings(), "queue_distill", False)
    monkeypatch.setattr(get_settings(), "review_daily_target", 50)


def add_source(engine, name, slug, rank=None):
    with Session(engine) as s, s.begin():
        d = domain(engine, name).id
        manual = s.scalar(select(DataSource.id).where(DataSource.slug == "manual"))
        s.query(DomainSourceRecord).filter_by(domain_id=d, source_id=manual).delete()
        src = s.scalar(select(DataSource.id).where(DataSource.slug == slug))
        if src is None:
            row = DataSource(slug=slug, name=slug, kind="dataset")
            s.add(row)
            s.flush()
            src = row.id
        s.add(DomainSourceRecord(domain_id=d, source_id=src, source_rank=rank))


def review(engine, name, slug="test-ranked", rank=50_000, *, vt=None, second_look=True, detector=None, title="A page",
           **answer):
    """A site from a source, scanned and answered by the model, with VirusTotal's and the detector's answer."""
    scan = make_scan(engine, name, title=title)
    add_source(engine, name, slug, rank)
    run(engine, scan, Scripted(**(UNSURE | answer)))
    with Session(engine) as s, s.begin():
        d = domain(engine, name).id
        if second_look:  # opened four days ago; VirusTotal was asked again since
            s.execute(update(ReviewTask).where(ReviewTask.domain_id == d)
                      .values(created_at=datetime.now(UTC) - timedelta(days=4)))
        if vt is not None:
            s.add(ExternalListing(domain_id=d, source="virustotal", listed=vt > 0, checked_at=datetime.now(UTC),
                                  matches=[{"malicious": vt, "suspicious": 0, "total": 90, "engines": []}]))
        if detector is not None:
            s.add(DetectorVerdict(domain_id=d, scan_result_id=scan, rule="page_proven_v7", positive=detector, signals={}))
    return d


def person(engine, name, category, *risk):
    with Session(engine) as s, s.begin():
        d = s.get(Domain, domain(engine, name).id)
        apply_categories(s, d, primary=category, secondary=[], confidence=None, origin=AssignmentOrigin.HUMAN,
                         taxonomy=default_taxonomy(), status=ClassificationStatus.VERIFIED)
        if risk:
            record_threats(s, d, list(risk), source_slug=REVIEW_SOURCE)


def settle(engine, **kw):
    out = distill.run(sessionmaker(engine, expire_on_commit=False), policy=DEFAULT_POLICY, taxonomy=default_taxonomy(),
                      recheck_days=7, **kw)
    return {rule: names for rule, names in out.items() if names}


def verdict_of(engine, name):
    return next(rule for rule, names in settle(engine, dry_run=True).items() if name in names)


def task(engine, name):
    with Session(engine) as s:
        t = s.scalar(select(ReviewTask).where(ReviewTask.domain_id == domain(engine, name).id)
                     .order_by(ReviewTask.id.desc()).limit(1))
        return str(t.status), t.decision_note


# ----------------------------------------------------------------------------- the rules


def test_a_gambling_answer_is_published_without_a_person(engine, clean):
    review(engine, "slotkral.example.net", primary_category="illegal-gambling", requires_human_review=True)
    review(engine, "blocked.example.net", primary_category="illegal-gambling", requires_human_review=True,
           title="Just a moment...")  # the model never saw the page: the rule does not trust the name
    review(engine, "vague.example.net", primary_category="adult-content", risk_categories=["suspicious"], vt=0)
    review(engine, "listed.example.net", primary_category="adult-content", risk_categories=["suspicious"], vt=3)
    review(engine, "robber.example.net", primary_category="illegal-gambling", risk_categories=["phishing"], vt=0)
    assert settle(engine, dry_run=True)["restricted"] == ["slotkral.example.net", "vague.example.net"]
    assert current(engine, "slotkral.example.net") == []  # a dry run changes nothing
    assert settle(engine)["restricted"] == ["slotkral.example.net", "vague.example.net"]
    assert current(engine, "slotkral.example.net") == [("illegal-gambling", True, "ai")]
    assert task(engine, "slotkral.example.net") == ("skipped", "distilled: restricted")
    assert task(engine, "listed.example.net")[0] == task(engine, "robber.example.net")[0] == "open"
    with Session(engine) as s:
        assert s.scalar(select(func.count()).select_from(ThreatIntelligence)) == 0  # a rule never flags anything
        row = s.scalar(select(AuditLog).where(AuditLog.action == "reviews.distill"))
        assert row.after["domains"]["restricted"] == ["slotkral.example.net", "vague.example.net"]


def test_a_persons_category_is_never_replaced(engine, clean):
    review(engine, "film.example.net", primary_category="piracy")
    person(engine, "film.example.net", "streaming-media")
    settle(engine)
    assert current(engine, "film.example.net") == [("streaming-media", True, "human")]
    assert task(engine, "film.example.net")[0] == "open"


def test_a_flagged_site_is_not_asked_about_again(engine, clean):
    for name in ("fake-shop.example.net", "changed.example.net", "once-clean.example.net"):
        make_scan(engine, name)
    person(engine, "fake-shop.example.net", "e-commerce", "scam")
    person(engine, "changed.example.net", "e-commerce", "scam")
    person(engine, "once-clean.example.net", "e-commerce")
    for name, category in (("fake-shop.example.net", "e-commerce"), ("changed.example.net", "banking"),
                           ("once-clean.example.net", "e-commerce")):
        run(engine, make_scan(engine, name), Scripted(primary_category=category, risk_categories=["scam"]))
    assert settle(engine) == {"repeat": ["fake-shop.example.net"]}
    with Session(engine) as s:
        flags = s.scalars(select(ThreatIntelligence.is_active)
                          .where(ThreatIntelligence.domain_id == domain(engine, "fake-shop.example.net").id)).all()
    assert flags == [True]  # the flag stays


def test_a_harmless_name_waits_for_virustotals_second_answer(engine, clean):
    name = "mobiletyres-dublin.example.net"
    review(engine, name, "ct-brand-watch", None, primary_category="automotive", second_look=False, vt=0, detector=False)
    assert verdict_of(engine, name) == "wait"  # vendors list a new phishing page hours or days later
    with Session(engine) as s, s.begin():
        s.execute(update(ReviewTask).values(created_at=datetime.now(UTC) - timedelta(days=3)))
    assert settle(engine) == {"clean_name": [name]}
    assert domain(engine, name).classification_status == ClassificationStatus.REANALYZE  # 0.60: nothing published
    assert domain(engine, name).next_scan > datetime.now(UTC) + timedelta(days=6)
    sure = "oto-lastik.example.net"
    review(engine, sure, "ct-brand-watch", None, primary_category="automotive", confidence=0.93, vt=0, detector=False)
    settle(engine)
    assert current(engine, sure) == [("automotive", True, "ai")]


def test_virustotal_is_asked_again_about_waiting_names_before_old_threats(engine, clean):
    from threats import listings, virustotal

    for name in ("old-threat.example.net", "yeni-isim.example.net", "taze-isim.example.net"):
        review(engine, name, "ct-brand-watch", None, primary_category="automotive", second_look=False, vt=0, detector=False)
    person(engine, "old-threat.example.net", "automotive", "phishing")
    now = datetime.now(UTC)
    with Session(engine) as s, s.begin():
        ids = {n: domain(engine, n).id for n in ("old-threat.example.net", "yeni-isim.example.net")}
        s.execute(update(ReviewTask).where(ReviewTask.domain_id == ids["old-threat.example.net"])
                  .values(status=ReviewStatus.DONE))
        s.execute(update(ExternalListing).where(ExternalListing.domain_id == ids["old-threat.example.net"])
                  .values(checked_at=now - timedelta(days=9)))
        s.execute(update(ReviewTask).where(ReviewTask.domain_id == ids["yeni-isim.example.net"])
                  .values(created_at=now - timedelta(hours=50)))
        s.execute(update(ExternalListing).where(ExternalListing.domain_id == ids["yeni-isim.example.net"])
                  .values(checked_at=now - timedelta(hours=49)))
    make_scan(engine, "never.example.net")
    person(engine, "never.example.net", "automotive", "phishing")
    with Session(engine) as s:
        due = [d.normalized_domain for d in listings.due(s, virustotal.SOURCE, max_age_hours=72, limit=9,
                                                         second_look=virustotal.SECOND_LOOK)]
        plain = [d.normalized_domain for d in listings.due(s, virustotal.SOURCE, max_age_hours=72, limit=9)]
    assert due == ["never.example.net", "yeni-isim.example.net", "old-threat.example.net"]
    assert plain == ["never.example.net", "old-threat.example.net"]


def test_a_wait_without_an_answer_ends_with_a_person(engine, clean):
    name = "yeni-isim.example.net"
    review(engine, name, "ct-brand-watch", None, primary_category="automotive", detector=False)
    assert verdict_of(engine, name) == "wait"
    with Session(engine) as s, s.begin():
        s.execute(update(ReviewTask).values(created_at=datetime.now(UTC) - timedelta(days=15)))
    assert verdict_of(engine, name) == "card"  # VirusTotal never answered


@pytest.mark.parametrize("name,extra", [
    ("listed.example.net", {"vt": 1}), ("claimed.example.net", {"vt": 0, "risk_categories": ["suspicious"]}),
    ("proven.example.net", {"vt": 0, "detector": True}),
    ("akbankornek.com", {"vt": 0}), ("teb-online.example.net", {"vt": 0}), ("basvuru-sayfasi.pages.dev", {"vt": 0}),
    ("page.example.net", {"vt": 0, "title": "Suspected Phishing | Cloudflare"})])
def test_a_look_alike_with_any_doubt_stays_with_a_person(engine, clean, name, extra):
    review(engine, name, "ct-brand-watch", None, **({"primary_category": "automotive", "detector": False} | extra))
    assert verdict_of(engine, name) in ("card", "bulk")
    settle(engine)
    assert task(engine, name)[0] == "open"


def test_a_harmless_name_is_not_judged_again_while_its_page_stays(engine, clean):
    from classification.unchanged import kept_answer, repeat_wait

    name = "lastikci.example.net"
    for confidence, check in ((0.6, "wait"), (0.95, "keep")):
        review(engine, name, "ct-brand-watch", None, primary_category="automotive", confidence=confidence, vt=0,
               detector=False) if check == "wait" else run(
            engine, make_scan(engine, name, title="A page"), Scripted(primary_category="automotive", confidence=0.95,
                                                                     secondary_categories=[]))
        with Session(engine) as s, s.begin():
            s.execute(update(ReviewTask).values(created_at=datetime.now(UTC) - timedelta(days=4)))
            s.execute(update(ScanResult).values(content_fingerprint="same"))
        assert settle(engine) == {"clean_name": [name]}
        scan_id = make_scan(engine, name, title="A page")
        with Session(engine) as s, s.begin():
            scan, d = s.get(ScanResult, scan_id), s.get(Domain, domain(engine, name).id)
            scan.content_fingerprint = "same"
            job = s.get(ScanJob, scan.scan_job_id)
            job.reason = ScanReason.SCHEDULED
            now = datetime.now(UTC)
            if check == "wait":
                assert repeat_wait(s, scan, job, d, policy=DEFAULT_POLICY, every_days=180, lookalike_recheck_days=7,
                                   now=now)[1] == 7
                scan.content_fingerprint = "changed"
                assert repeat_wait(s, scan, job, d, policy=DEFAULT_POLICY, every_days=180, lookalike_recheck_days=7,
                                   now=now) is None  # the model is asked, and the name comes back to the queue
            else:
                assert kept_answer(s, scan, job, d, policy=DEFAULT_POLICY, every_days=180, now=now) is not None


def test_parked_mirrors_and_emptied_pages(engine, clean):
    review(engine, "superbet881.com", "ct-mirror-watch", None, primary_category="parked-domains", confidence=0.9,
           risk_categories=["suspicious"], vt=1)
    review(engine, "superbet882.com", "ct-mirror-watch", None, primary_category="parked-domains", confidence=0.9,
           risk_categories=["phishing"])
    make_scan(engine, "was-phish.example.net")
    person(engine, "was-phish.example.net", "banking", "phishing")
    with Session(engine) as s, s.begin():
        open_review(s, s.get(Domain, domain(engine, "was-phish.example.net").id), None, "threat_page_changed")
    run(engine, make_scan(engine, "was-phish.example.net"), Scripted(primary_category="parked-domains"))
    assert settle(engine) == {"mirror": ["superbet881.com"], "emptied": ["was-phish.example.net"]}
    assert current(engine, "superbet881.com") == [("illegal-gambling", True, "rule")]
    assert task(engine, "superbet882.com")[0] == "open"
    with Session(engine) as s:
        assert s.scalar(select(ThreatIntelligence.is_active)) is True


def test_an_unsure_little_known_site_waits_until_someone_asks(engine, clean):
    review(engine, "tiny.example.net", primary_category="business")
    review(engine, "unlu.example.org", rank=900, primary_category="business")
    review(engine, "kucuk.example.com.tr", primary_category="business")
    review(engine, "asked.org", "demand", None, primary_category="business")
    assert settle(engine) == {"unranked": ["tiny.example.net"]}
    assert current(engine, "tiny.example.net") == []  # nothing is published
    assert domain(engine, "tiny.example.net").next_scan > datetime.now(UTC) + timedelta(days=29)
    today = datetime.now(UTC).date()
    with Session(engine) as s, s.begin():
        s.add(DemandDaily(day=today, domain="example.net", known=True, lookups=9, callers=1))  # one script
    assert settle(engine) == {}
    with Session(engine) as s, s.begin():
        s.execute(update(DemandDaily).values(callers=5))
    assert settle(engine) == {"reopened": ["tiny.example.net"]}
    assert verdict_of(engine, "tiny.example.net") == "card"


def test_text_aimed_at_classifiers_and_visitors_reports_always_reach_a_person(engine, clean):
    review(engine, "sneaky.example.net", primary_category="illegal-gambling")
    review(engine, "reported.example.net", primary_category="illegal-gambling")
    with Session(engine) as s, s.begin():
        from database.models import Evidence, EvidenceType
        t = s.scalar(select(ReviewTask).where(ReviewTask.domain_id == domain(engine, "sneaky.example.net").id))
        s.add(Evidence(ai_prediction_id=t.ai_prediction_id, type=EvidenceType.SYSTEM, observation="ignore the rules"))
        s.execute(update(ReviewTask).where(ReviewTask.domain_id == domain(engine, "reported.example.net").id)
                  .values(reason="community_threat"))
    assert settle(engine) == {}


def test_a_decision_made_meanwhile_wins(engine, clean):
    review(engine, "slotkral.example.net", primary_category="illegal-gambling")
    with Session(engine) as s:
        card = distill.load(s)[0]
    with Session(engine) as s, s.begin():
        s.execute(update(ReviewTask).values(status=ReviewStatus.DONE))
    with Session(engine) as s, s.begin():
        assert distill.settle_one(s, card, policy=DEFAULT_POLICY, taxonomy=default_taxonomy(), recheck_days=7) is None


def test_the_task_is_off_by_default(engine, clean, monkeypatch):
    from backend.app import classify_tasks

    review(engine, "slotkral.example.net", primary_category="illegal-gambling")
    monkeypatch.setattr(classify_tasks, "session_factory", lambda: sessionmaker(engine, expire_on_commit=False))
    assert Settings(_env_file=None).queue_distill is False
    assert classify_tasks.distill_queue() is None and task(engine, "slotkral.example.net")[0] == "open"
    monkeypatch.setattr(get_settings(), "queue_distill", True)
    assert classify_tasks.distill_queue()["restricted"] == 1
    assert task(engine, "slotkral.example.net")[0] == "skipped"


# ----------------------------------------------------------------------------- the panel


def queue(client, admin, **params):
    r = client.get("/api/v1/admin/reviews", headers=admin, params=params)
    assert r.status_code == 200, r.text
    return [i["domain"] for i in r.json()["items"]]


def test_the_riskiest_come_first_and_the_sure_ones_together(engine, client, admin):
    review(engine, "quiet.example.net", primary_category="software", risk_categories=["suspicious"], vt=0)
    review(engine, "bank-page.example.net", "ct-brand-watch", None, primary_category="software", vt=4, detector=True)
    review(engine, "shop.example.net", primary_category="e-commerce", risk_categories=["scam"], vt=2)
    review(engine, "big.example.org", rank=500, primary_category="business")
    review(engine, "small.example.org", rank=80_000, primary_category="business")
    assert queue(client, admin, queue="threats", order="important") == ["bank-page.example.net", "quiet.example.net"]
    assert queue(client, admin, queue="threats", order="important", skip=1) == ["quiet.example.net"]
    assert queue(client, admin, queue="categories", order="important") == ["big.example.org", "small.example.org"]
    assert queue(client, admin, queue="today") == ["bank-page.example.net", "quiet.example.net", "big.example.org",
                                                   "small.example.org"]
    assert queue(client, admin, queue="bulk") == ["shop.example.net"]
    assert len(queue(client, admin)) == 5  # the plain list still has every open review
    assert client.get("/api/v1/admin/reviews", headers=admin,
                      params={"queue": "today", "status": "done"}).status_code == 422
    o = client.get("/api/v1/admin/overview", headers=admin).json()
    assert (o["reviews_threats"], o["reviews_categories"], o["reviews_bulk"], o["reviews_today"]) == (2, 2, 1, 4)


def test_todays_list_shrinks_with_each_decision(engine, client, admin, monkeypatch):
    monkeypatch.setattr(get_settings(), "review_daily_target", 2)
    for n in range(4):
        review(engine, f"s{n}.example.org", rank=500, primary_category="business")
    assert queue(client, admin, queue="today") == ["s0.example.org", "s1.example.org"]
    first = client.get("/api/v1/admin/reviews", headers=admin, params={"queue": "today"}).json()["items"][0]["id"]
    client.post(f"/api/v1/admin/reviews/{first}/decision", headers=admin, json={"action": "approve"})
    assert queue(client, admin, queue="today") == ["s1.example.org"]
    c = client.get("/api/v1/admin/review-counts", headers=admin).json()
    assert (c["today"], c["done_today"], c["categories"]) == (1, 1, 3)


def test_what_a_rule_will_answer_is_not_shown(engine, client, admin, monkeypatch):
    review(engine, "slotkral.example.net", primary_category="illegal-gambling")
    assert queue(client, admin, queue="today") == ["slotkral.example.net"]  # the rules are off: a person decides
    monkeypatch.setattr(get_settings(), "queue_distill", True)
    assert queue(client, admin, queue="today") == []
    assert client.get("/api/v1/admin/review-counts", headers=admin).json()["settling"] == 1


def test_random_checks_have_their_own_list(engine, client, admin, monkeypatch):
    monkeypatch.setattr(get_settings(), "queue_distill", True)
    for n in range(3):
        make_scan(engine, f"p{n}.example.org")
        run(engine, make_scan(engine, f"p{n}.example.org"), Scripted(primary_category="illegal-gambling", confidence=0.97,
                                                                     secondary_categories=[]))
    review(engine, "big.example.org", rank=500, primary_category="business")
    assert client.post("/api/v1/admin/reviews/sample", headers=admin, json={"n": 20}).json() == {"created": 3}
    assert settle(engine) == {}  # a rule that answers a check would falsify the accuracy figure
    assert sorted(queue(client, admin, queue="sample")) == [f"p{n}.example.org" for n in range(3)]
    assert queue(client, admin, queue="today") == queue(client, admin, queue="categories", order="important") \
        == ["big.example.org"]
    first = client.get("/api/v1/admin/reviews", headers=admin, params={"queue": "sample"}).json()["items"][0]["id"]
    client.post(f"/api/v1/admin/reviews/{first}/decision", headers=admin, json={"action": "approve"})
    c = client.get("/api/v1/admin/review-counts", headers=admin).json()
    assert (c["sample"], c["done_today"], c["categories"]) == (2, 0, 1)


def test_bulk_confirm_is_one_undoable_decision_per_site(engine, client, admin):
    for n in (1, 2, 3):
        review(engine, f"shop{n}.example.net", primary_category="e-commerce", risk_categories=["scam"], vt=2)
    review(engine, "shop.turkiye.gov.tr", primary_category="e-commerce", risk_categories=["scam"], vt=2)
    items = client.get("/api/v1/admin/reviews", headers=admin, params={"queue": "bulk"}).json()["items"]
    assert len(items) == 4 and all(i["suggested_risk"] == ["scam"] for i in items)
    left = next(i["id"] for i in items if i["domain"] == "shop3.example.net")
    body = {"items": [{"id": i["id"], "risk": ["scam", "suspicious"]} for i in items if i["id"] != left]}
    r = client.post("/api/v1/admin/reviews/bulk-confirm", headers=admin, json=body).json()
    assert len(r["confirmed"]) == 2 and [x["code"] for x in r["refused"]] == ["protected_domain"]
    assert sorted(queue(client, admin, queue="bulk")) == ["shop.turkiye.gov.tr", "shop3.example.net"]
    with Session(engine) as s:
        assert s.scalar(select(func.count()).select_from(ThreatIntelligence)) == 4
        assert s.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "review.decide")) == 2
    assert client.get("/api/v1/admin/review-counts", headers=admin).json()["done_today"] == 0  # not cards
    again = client.post("/api/v1/admin/reviews/bulk-confirm", headers=admin, json=body).json()
    assert {x["code"] for x in again["refused"]} == {"already_decided", "protected_domain"}
    assert client.post(f"/api/v1/admin/reviews/{r['confirmed'][0]}/undo", headers=admin).status_code == 200
    with Session(engine) as s:
        assert s.scalar(select(func.count()).select_from(ThreatIntelligence)) == 2


def test_bulk_confirm_needs_the_scope_and_threat_types(engine, client, make_key, admin):
    moderator, _ = make_key("admin", scopes=["scans:read"])
    assert client.post("/api/v1/admin/reviews/bulk-confirm", headers=moderator,
                       json={"items": [{"id": 1, "risk": ["scam"]}]}).status_code == 403
    assert client.post("/api/v1/admin/reviews/bulk-confirm", headers=admin,
                       json={"items": [{"id": 1, "risk": []}]}).status_code == 422
    r = client.post("/api/v1/admin/reviews/bulk-confirm", headers=admin,
                    json={"items": [{"id": 999999, "risk": ["scam"]}]}).json()
    assert r["refused"][0]["code"] == "not_found"
