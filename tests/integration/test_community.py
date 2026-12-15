import pytest
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from classification.engine import apply_categories
from classification.taxonomy import default_taxonomy
from common.config import get_settings
from database.models import AssignmentOrigin, AuditLog, ClassificationStatus, Domain, ScanJob

TAX = default_taxonomy()
REPORT = "/api/v1/community/report"


@pytest.fixture
def site(engine, client, admin):
    client.post("/api/v1/admin/domains", headers=admin, json={"domains": ["club.example.com"], "scan": "none"})
    with Session(engine) as s, s.begin():
        d = s.scalar(select(Domain).where(Domain.normalized_domain == "club.example.com"))
        apply_categories(s, d, primary="gambling", secondary=["sports", "entertainment"], confidence=0.92,
                         origin=AssignmentOrigin.AI, taxonomy=TAX, status=ClassificationStatus.CLASSIFIED)
    return "club.example.com"


@pytest.fixture
def fingerprints(monkeypatch):
    monkeypatch.setattr(get_settings(), "fingerprint_secret", SecretStr("test-secret"))


def state(engine, name="club.example.com"):
    with Session(engine) as s:
        d = s.scalar(select(Domain).where(Domain.normalized_domain == name))
        return d.primary_category_id, d.secondary_categories, str(d.classification_status)


def report(client, headers=None, **kw):
    body = {"domain": "club.example.com", "type": "false_positive", "category": "sports",
            "reason": "This is a casino, there is no sports content."} | kw
    return client.post(REPORT, json=body, headers=headers or {})


def test_anonymous_report_and_validation(engine, client, site, fingerprints):
    r = report(client, evidence_urls=["https://club.example.com/about"])
    assert r.status_code == 202 and r.json()["status"] == "pending"
    assert report(client).status_code == 409  # same reporter, open report
    assert report(client, domain="unknown.example.com").status_code == 404
    assert report(client, category="made-up").status_code == 422
    assert report(client, category=None).status_code == 422
    assert report(client, reason="short").status_code == 422
    assert report(client, evidence_urls=["file:///etc/passwd"]).json()["error"]["code"] == "invalid_url"
    assert report(client, type="category_correction", proposed_categories=[]).status_code == 422
    assert state(engine)[2] == "classified"  # one report changes nothing public
    with Session(engine) as s:
        log = s.scalar(select(AuditLog).where(AuditLog.action == "community.report"))
        assert log.actor_fingerprint and log.actor_user_id is None


def test_dispute_threshold_and_restore(engine, client, site, make_key, admin):
    keys = [make_key("contributor")[0] for _ in range(3)]
    for i, headers in enumerate(keys):
        assert report(client, headers).status_code == 202
        assert state(engine)[2] == ("disputed" if i == 2 else "classified")
    assert client.get("/api/v1/domain/club.example.com").json()["classification_status"] == "disputed"
    for item in client.get("/api/v1/admin/submissions", headers=admin).json():
        assert item["reporters_for_domain"] == 3
        client.post(f"/api/v1/admin/submissions/{item['id']}/moderate", headers=admin, json={"action": "reject"})
    assert state(engine)[2] == "classified"


def test_accept_false_positive_and_negative(engine, client, site, make_key, admin):
    c1, c2 = make_key("contributor")[0], make_key("contributor")[0]
    report(client, c1)  # sports is wrong
    report(client, c2, type="false_negative", category="online-communities")
    queue = client.get("/api/v1/admin/submissions", headers=admin).json()
    by_type = {q["type"]: q for q in queue}
    assert by_type["false_positive"]["category"] == "sports"
    client.post(f"/api/v1/admin/submissions/{by_type['false_positive']['id']}/moderate", headers=admin,
                json={"action": "accept", "note": "checked: casino only"})
    assert state(engine) == ("gambling", ["entertainment"], "verified")
    client.post(f"/api/v1/admin/submissions/{by_type['false_negative']['id']}/moderate", headers=admin,
                json={"action": "accept"})
    assert state(engine) == ("gambling", ["entertainment", "online-communities"], "verified")
    origins = {c["origin"] for c in client.get("/api/v1/domain/club.example.com").json()["categories"]}
    assert origins == {"community"}


def test_primary_removal_needs_replacement(engine, client, site, make_key, admin):
    report(client, make_key("contributor")[0], category="gambling")
    sub = client.get("/api/v1/admin/submissions", headers=admin).json()[0]
    r = client.post(f"/api/v1/admin/submissions/{sub['id']}/moderate", headers=admin, json={"action": "accept"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "primary_required"
    r = client.post(f"/api/v1/admin/submissions/{sub['id']}/moderate", headers=admin,
                    json={"action": "accept", "primary": "sports", "secondary": []})
    assert r.status_code == 200 and state(engine) == ("sports", [], "verified")
    again = client.post(f"/api/v1/admin/submissions/{sub['id']}/moderate", headers=admin, json={"action": "reject"})
    assert again.status_code == 409


def test_correction(engine, client, site, make_key, admin):
    report(client, make_key("contributor")[0], type="category_correction", category=None,
           proposed_categories=["sports", "news"])
    sub = client.get("/api/v1/admin/submissions", headers=admin).json()[0]
    client.post(f"/api/v1/admin/submissions/{sub['id']}/moderate", headers=admin, json={"action": "accept"})
    assert state(engine) == ("sports", ["news"], "verified")


def test_suggest_new_domain(engine, client, admin, fingerprints):
    r = client.post("/api/v1/community/submit", json={"domain": "https://New-Site.example.org/x",
                                                      "proposed_categories": ["blogs"], "comment": "a cooking blog"})
    assert r.status_code == 202 and r.json()["domain"] == "new-site.example.org"
    dup = client.post("/api/v1/community/submit", json={"domain": "new-site.example.org"})
    assert dup.json()["error"]["code"] == "already_suggested"
    public = client.get("/api/v1/community/submissions").json()
    assert public[0]["domain"] == "new-site.example.org" and "comment" not in public[0]
    sub = client.get("/api/v1/admin/submissions", headers=admin).json()[0]
    assert sub["comment"] == "a cooking blog"
    client.post(f"/api/v1/admin/submissions/{sub['id']}/moderate", headers=admin, json={"action": "accept"})
    with Session(engine) as s:
        d = s.scalar(select(Domain).where(Domain.normalized_domain == "new-site.example.org"))
        assert d is not None and s.scalar(select(ScanJob.reason).where(ScanJob.domain_id == d.id)) == "community"
    assert client.get("/api/v1/domain/new-site.example.org").status_code == 200  # community source is public
    known = client.post("/api/v1/community/submit", json={"domain": "new-site.example.org"})
    assert known.json()["error"]["code"] == "already_known"


def test_the_moderator_can_publish_another_category(engine, client, site, make_key, admin):
    """The proposal is wrong but the site is real: accept it with the right category (nextdns.io offered as business)."""
    report(client, make_key("contributor")[0], type="category_correction", category=None, proposed_categories=["business"])
    sub = client.get("/api/v1/admin/submissions", headers=admin).json()[0]
    client.post(f"/api/v1/admin/submissions/{sub['id']}/moderate", headers=admin,
                json={"action": "accept", "primary": "cybersecurity", "secondary": ["information-technology"]})
    assert state(engine) == ("cybersecurity", ["information-technology"], "verified")

    # a new domain accepted with a category: published now, and still scanned
    client.post("/api/v1/community/submit", json={"domain": "knot-dns.example.net", "proposed_categories": ["blogs"]})
    sub = client.get("/api/v1/admin/submissions", headers=admin).json()[0]
    r = client.post(f"/api/v1/admin/submissions/{sub['id']}/moderate", headers=admin,
                    json={"action": "accept", "primary": "software"})
    assert r.status_code == 200
    with Session(engine) as s:
        d = s.scalar(select(Domain).where(Domain.normalized_domain == "knot-dns.example.net"))
        assert (d.primary_category_id, str(d.classification_status)) == ("software", "verified")
        assert s.scalar(select(ScanJob.id).where(ScanJob.domain_id == d.id)) is not None
    bad = client.post("/api/v1/community/submit", json={"domain": "other.example.net"})
    sub = client.get("/api/v1/admin/submissions", headers=admin).json()[0]
    assert client.post(f"/api/v1/admin/submissions/{sub['id']}/moderate", headers=admin,
                       json={"action": "accept", "primary": "not-a-category"}).status_code == 422
    assert bad.status_code == 202


def test_votes_and_permissions(engine, client, site, make_key, admin):
    author, _ = make_key("contributor")
    voter, _ = make_key("contributor")
    sub = report(client, author).json()
    url = f"/api/v1/community/submissions/{sub['id']}/vote"
    assert client.post(url, json={"vote": 1}).status_code == 401
    assert client.post(url, headers=author, json={"vote": 1}).status_code == 409
    assert client.post(url, headers=voter, json={"vote": 1}).json()["score"] == 1
    assert client.post(url, headers=voter, json={"vote": -1}).json()["score"] == -1  # changed, not added
    assert client.post(url, headers=voter, json={"vote": 5}).status_code == 422
    assert client.get("/api/v1/admin/submissions", headers=voter).status_code == 403
    readonly, _ = make_key("admin", scopes=["scans:read"])
    assert report(client, readonly).status_code == 403


def test_threat_reports(engine, client, site, make_key, admin, monkeypatch):
    """A threat flag can be disputed or reported like a category; it never marks the classification disputed."""
    monkeypatch.setattr(get_settings(), "dispute_threshold", 1)
    from classification.engine import record_threats
    from database.models import DataSource, ThreatIntelligence, ThreatType

    with Session(engine) as s, s.begin():
        d = s.scalar(select(Domain).where(Domain.normalized_domain == "club.example.com"))
        record_threats(s, d, ["phishing"])
        feed = s.scalar(select(DataSource).where(DataSource.slug == "community"))  # stands in for a feed
        s.add(ThreatIntelligence(domain_id=d.id, threat_type=ThreatType.SCAM, source_id=feed.id))
    owner, user = make_key("contributor")[0], make_key("contributor")[0]
    assert report(client, owner, category="phishing", reason="We are the owners; there is no login form.") \
        .status_code == 202
    assert report(client, user, type="false_negative", category="malware",
                  reason="The download button serves an .exe flagged by antivirus.").status_code == 202
    assert report(client, user, category="not-a-category").status_code == 422
    assert state(engine)[2] == "classified"  # threat reports do not dispute the content classification

    queue = {q["category"]: q["id"] for q in client.get("/api/v1/admin/submissions", headers=admin).json()}
    for sub in queue.values():
        assert client.post(f"/api/v1/admin/submissions/{sub}/moderate", headers=admin,
                           json={"action": "accept"}).status_code == 200
    risk = client.get("/api/v1/domain/club.example.com").json()["risk"]
    assert (risk["phishing"], risk["malware"], risk["scam"]) == (False, True, True)  # third-party scam stays
    assert state(engine)[0] == "gambling"  # categories untouched
    with Session(engine) as s:
        withdrawn = s.scalar(select(AuditLog.after).where(AuditLog.action == "community.moderate",
                                                          AuditLog.after["threat_withdrawn"].astext == "phishing"))
        assert withdrawn["withdrawn"] == 1 and withdrawn["third_party_remaining"] == 0


def test_a_report_naming_a_threat_goes_to_threat_review(engine, client, site, make_key, admin):
    """"Phishing, scam" under "this category is wrong": the moderator sends it to a person's threat review. The page
    is scanned again, the review stays a threat question whatever the model says next, and nothing is flagged."""
    from classification.engine import open_review
    from database.models import ReviewStatus, ReviewTask, ScanReason, ThreatIntelligence

    assert report(client, make_key("contributor")[0], reason="Phishing, scam: the login page asks for card numbers.") \
        .status_code == 202
    sub = client.get("/api/v1/admin/submissions", headers=admin).json()[0]
    r = client.post(f"/api/v1/admin/submissions/{sub['id']}/moderate", headers=admin, json={"action": "threat_review"})
    assert r.status_code == 200 and r.json()["status"] == "accepted"
    assert r.json()["moderation_note"] == "sent to threat review"
    assert state(engine) == ("gambling", ["sports", "entertainment"], "classified")  # no category changes
    with Session(engine) as s, s.begin():
        d = s.scalar(select(Domain).where(Domain.normalized_domain == "club.example.com"))
        task = s.scalar(select(ReviewTask).where(ReviewTask.domain_id == d.id, ReviewTask.status == ReviewStatus.OPEN))
        job = s.scalar(select(ScanJob).where(ScanJob.domain_id == d.id))
        assert task.reason == "community_threat" and (job.reason, job.priority) == (ScanReason.COMMUNITY, 3)
        assert s.scalar(select(ThreatIntelligence).where(ThreatIntelligence.domain_id == d.id)) is None
        open_review(s, d, None, "low_confidence")  # the model's next answer does not take the question away
        assert task.reason == "community_threat"
    items = client.get("/api/v1/admin/reviews", headers=admin, params={"queue": "threats"}).json()["items"]
    assert [(i["domain"], i["reason"]) for i in items] == [("club.example.com", "community_threat")]
    assert items[0]["community_reports"] == ["Phishing, scam: the login page asks for card numbers."]

    # a threat report is accepted or rejected as it is; a new domain is not known yet
    report(client, make_key("contributor")[0], type="false_negative", category="phishing",
           reason="The login page asks for card numbers.")
    suggestion = client.post("/api/v1/community/submit", headers=make_key("contributor")[0],
                             json={"domain": "fresh-site.example.org", "comment": "a phishing kit, scam"})
    for q in client.get("/api/v1/admin/submissions", headers=admin).json():
        r = client.post(f"/api/v1/admin/submissions/{q['id']}/moderate", headers=admin, json={"action": "threat_review"})
        assert r.status_code == 409
        assert r.json()["error"]["code"] == ("unknown_domain" if q["type"] == "new_domain" else "already_a_threat_report")
    assert suggestion.status_code == 202


def test_deactivated_domain_can_be_suggested_again(engine, client, site):
    with Session(engine) as s, s.begin():
        d = s.scalar(select(Domain).where(Domain.normalized_domain == "club.example.com"))
        d.is_active = False
    r = client.post("/api/v1/community/submit", json={"domain": "club.example.com"})
    assert r.status_code == 202
