"""The admin "İnfografik" tab: one month's publishable totals, never a looked-up name."""
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.app.api.infographic import month_bounds
from classification.engine import DETECTOR_SOURCE, apply_categories, record_threats
from classification.taxonomy import default_taxonomy
from database.models import (
    AssignmentOrigin,
    ClassificationStatus,
    DemandDaily,
    Domain,
    DomainCategory,
    FeedDownloadDaily,
    ThreatIntelligence,
)

OCTOBER = datetime(2026, 10, 15, 12, tzinfo=UTC)
EARLIER = datetime(2026, 8, 1, tzinfo=UTC)


def test_month_bounds():
    assert month_bounds(None, date(2026, 11, 19)) == (date(2026, 10, 1), date(2026, 11, 1))
    assert month_bounds("2026-12", date(2026, 12, 2)) == (date(2026, 12, 1), date(2027, 1, 1))
    assert month_bounds("2025-12", date(2026, 11, 19)) == (date(2025, 12, 1), date(2026, 1, 1))


@pytest.mark.parametrize("month", ["2026-13", "26-10", "2026-1", "2099-01"])
def test_bad_or_future_months_are_refused(client, admin, month):
    assert client.get("/api/v1/admin/infographic", headers=admin, params={"month": month}).status_code == 422


def test_a_month_of_numbers(engine, clean, client, admin):
    sites = {"news.example.com": ("news", OCTOBER, ClassificationStatus.CLASSIFIED),
             "haber.com.tr": ("news", EARLIER, ClassificationStatus.VERIFIED),
             "oyun.com.tr": ("gaming", OCTOBER, ClassificationStatus.CLASSIFIED),  # known since August, see below
             "ziraatbank-giris.com": ("banking", OCTOBER, ClassificationStatus.CLASSIFIED),
             "later.com.tr": ("news", datetime(2026, 11, 5, tzinfo=UTC), ClassificationStatus.CLASSIFIED),
             "waiting.com.tr": ("news", OCTOBER, ClassificationStatus.NEEDS_REVIEW)}
    client.post("/api/v1/admin/domains", headers=admin, json={"domains": list(sites), "scan": "none"})
    with Session(engine) as s, s.begin():
        for name, (primary, seen, status) in sites.items():
            d = s.scalar(select(Domain).where(Domain.normalized_domain == name))
            apply_categories(s, d, primary=primary, secondary=[], confidence=0.9, origin=AssignmentOrigin.AI,
                             taxonomy=default_taxonomy(), status=status)
            d.first_seen = seen
            s.execute(update(DomainCategory).where(DomainCategory.domain_id == d.id).values(valid_from=seen))
        # known long before, first categorised in October: new this month (by its category, not its discovery)
        s.execute(update(Domain).where(Domain.normalized_domain == "oyun.com.tr").values(first_seen=EARLIER))
        bank = s.scalar(select(Domain).where(Domain.normalized_domain == "ziraatbank-giris.com"))
        record_threats(s, bank, ["phishing", "lookalike-domain"], source_slug=DETECTOR_SOURCE)
        s.flush()
        s.execute(update(ThreatIntelligence).values(first_seen=OCTOBER))
        s.add_all([DemandDaily(day=date(2026, 10, 3), domain="news.example.com", known=True, lookups=7, callers=4),
                   DemandDaily(day=date(2026, 10, 4), domain="someones-private-name.net", known=False, lookups=2,
                               callers=1),
                   DemandDaily(day=date(2026, 9, 30), domain="oyun.com.tr", known=True, lookups=50, callers=50),
                   FeedDownloadDaily(day=date(2026, 10, 9), feed="adult-content.txt", downloads=12, callers=3)])

    r = client.get("/api/v1/admin/infographic", headers=admin, params={"month": "2026-10"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["month"] == "2026-10" and j["complete"] is True
    assert j["start"].startswith("2026-09-30T21:00")  # Türkiye midnight
    assert j["totals"] == {"published": 4, "new_published": 3, "verified": 1, "tr_published": 2, "categories_used": 3,
                           "listed": 3, "tr_listed": 2}
    assert j["categories"] == [{"key": "news", "count": 2}, {"key": "gaming", "count": 1}]  # flagged domain excluded
    assert {c["key"] for c in j["tr_categories"]} == {"news", "gaming"}
    t = j["threats"]
    assert (t["new_domains"], t["own_domains"]) == (1, 1)
    assert {c["key"] for c in t["by_type"]} == {"phishing", "lookalike-domain"}
    assert t["brands"] == [{"key": "Ziraat Bankası", "count": 1}] and t["suffixes"] == [{"key": ".com", "count": 1}]
    d = j["demand"]
    assert (d["lookups"], d["domains"], d["feed_downloads"]) == (9, 2, 12)
    assert d["by_category"] == [{"key": "news", "count": 4}]
    assert d["daily"] == [{"key": "2026-10-03", "count": 7}, {"key": "2026-10-04", "count": 2}]
    assert "someones-private-name" not in r.text and "news.example.com" not in r.text  # totals only


def test_needs_a_reader_key(client, make_key):
    contributor, _ = make_key("contributor")
    assert client.get("/api/v1/admin/infographic", headers=contributor).status_code == 403


def test_the_kpi_sections(engine, clean, client, admin):
    """Funnel, threat flow, AI quality, crawler and usage: each counted the way the KPI report defines it."""
    import uuid

    from classification.engine import REVIEW_SOURCE  # noqa: F401 - the reviewer's source
    from database.models import AIPrediction, AuditLog, JobStatus, ReviewStatus, ReviewTask, ScanJob, ScanReason

    names = ["a.example.net", "b.example.net", "c.example.net", "lookalike.example.net", "old.example.net"]
    client.post("/api/v1/admin/domains", headers=admin, json={"domains": names, "scan": "none"})
    at = OCTOBER
    with Session(engine) as s, s.begin():
        ids = {n: s.scalar(select(Domain.id).where(Domain.normalized_domain == n)) for n in names}
        s.execute(update(Domain).values(first_seen=at))
        s.execute(update(Domain).where(Domain.normalized_domain == "old.example.net").values(first_seen=EARLIER))
        for n in ("a.example.net", "b.example.net"):
            d = s.get(Domain, ids[n])
            apply_categories(s, d, primary="news", secondary=[], confidence=0.9, origin=AssignmentOrigin.AI,
                             taxonomy=default_taxonomy(), status=ClassificationStatus.CLASSIFIED)
        # crawler: a twice-tried success, a plain success (same domain again), a failure and a robots block
        for n, status, attempts, code in (("a.example.net", JobStatus.SUCCEEDED, 2, None),
                                          ("a.example.net", JobStatus.SUCCEEDED, 1, None),
                                          ("b.example.net", JobStatus.SUCCEEDED, 1, None),
                                          ("c.example.net", JobStatus.FAILED, 3, "dns_error"),
                                          ("old.example.net", JobStatus.BLOCKED, 1, "robots_disallowed")):
            s.add(ScanJob(id=uuid.uuid4(), domain_id=ids[n], reason=ScanReason.MANUAL, status=status, attempts=attempts,
                          error_code=code, finished_at=at))
        # AI: two answers in October (one invalid), a random-sample review kept, a hard case changed
        preds = []
        for n, valid in (("a.example.net", "valid"), ("b.example.net", "invalid_json")):
            p = AIPrediction(domain_id=ids[n], provider="evren", model="qwen3.8-flash-next", prompt_version="x",
                             taxonomy_version="3.0.0", validation_status=valid, primary_category_id="news",
                             confidence=0.95, created_at=at)
            s.add(p)
            preds.append(p)
        s.flush()
        s.add_all([ReviewTask(domain_id=ids["a.example.net"], ai_prediction_id=preds[0].id, reason="verification_sample",
                              status=ReviewStatus.DONE, decision_primary_id="news", decided_at=at, created_at=at),
                   ReviewTask(domain_id=ids["b.example.net"], ai_prediction_id=preds[1].id, reason="low_confidence",
                              status=ReviewStatus.DONE, decision_primary_id="blogs", decided_at=at, created_at=at)])
        # threat flow: two look-alike candidates opened, one decided with a threat, one still open
        t1 = ReviewTask(domain_id=ids["lookalike.example.net"], reason="brand_lookalike", status=ReviewStatus.DONE,
                        decided_at=at, created_at=at)
        t2 = ReviewTask(domain_id=ids["c.example.net"], reason="lookalike_of:amazon.com", status=ReviewStatus.OPEN,
                        created_at=at)
        s.add_all([t1, t2])
        s.flush()
        s.add(AuditLog(action="review.decide", target_type="domain", target_id="lookalike.example.net",
                       after={"task_id": t1.id, "risk": ["phishing"]}, occurred_at=at))
        s.add_all([FeedDownloadDaily(day=date(2026, 10, 9), feed="phishing.rpz", downloads=5, callers=2),
                   FeedDownloadDaily(day=date(2026, 10, 9), feed="profile-family.txt", downloads=3, callers=1)])

    j = client.get("/api/v1/admin/infographic", headers=admin, params={"month": "2026-10"}).json()
    assert j["funnel"] == {"known": 5, "new_known": 4, "scanned": 2, "published": 2, "verified": 0,
                           "tracking_since": "2026-08-01", "first_month": False}
    assert j["threat_flow"] == {"candidates": 2, "decided": 1, "confirmed": 1, "labels": 0}
    ai = j["ai"]
    assert (ai["answers"], ai["valid"], ai["models"]) == (2, 1, ["qwen3.8-flash-next"])
    assert (ai["sample_n"], ai["sample_kept"], ai["hard_n"], ai["hard_kept"]) == (1, 1, 1, 0)
    assert ai["hard_low"] == 0 and 0 < ai["hard_high"] < 1  # Wilson interval of 0 / 1
    c = j["crawler"]
    assert (c["jobs"], c["succeeded"], c["failed"], c["blocked"], c["unique_succeeded"]) == (5, 3, 1, 1, 2)
    assert (c["retried"], c["recovered"]) == (2, 1)
    assert {e["key"] for e in c["errors"]} == {"dns_error", "robots_disallowed"}
    assert c["daily"] == [{"key": "2026-10-15", "count": 2}]
    u = j["usage"]
    assert (u["feed_downloads"], u["feed_clients"]) == (8, 3)
    assert {f["key"]: f["count"] for f in u["formats"]} == {"rpz": 5, "txt": 3}
    assert j["generated_at"]


def test_the_first_month_says_so(engine, clean, client, admin):
    """In the month tracking began, every domain is new: the card must not present a total as monthly growth."""
    client.post("/api/v1/admin/domains", headers=admin, json={"domains": ["first.example.net"], "scan": "none"})
    with Session(engine) as s, s.begin():
        s.execute(update(Domain).values(first_seen=OCTOBER))
    f = client.get("/api/v1/admin/infographic", headers=admin, params={"month": "2026-10"}).json()["funnel"]
    assert (f["known"], f["new_known"], f["first_month"], f["tracking_since"]) == (1, 1, True, "2026-10-15")


def test_private_withdrawn_and_url_threats_are_excluded(engine, clean, client, admin):
    """Private imports, withdrawn false positives, URL-scoped and non-redistributable threats never enter totals."""
    from database.models import DataSource, SourceLicense, ThreatType
    from threats.records import record_url_threats, withdraw

    client.post("/api/v1/admin/domains", headers=admin, json={"domains": ["public.example.com"], "scan": "none"})
    client.post("/api/v1/admin/domains/import", headers=admin, data={"scan": "none"},
                files={"file": ("private.txt", b"secret.example.net\n", "text/plain")})
    with Session(engine) as s, s.begin():
        pub = s.scalar(select(Domain).where(Domain.normalized_domain == "public.example.com"))
        priv = s.scalar(select(Domain).where(Domain.normalized_domain == "secret.example.net"))
        for d in (pub, priv):
            apply_categories(s, d, primary="news", secondary=[], confidence=0.95, origin=AssignmentOrigin.AI,
                             taxonomy=default_taxonomy(), status=ClassificationStatus.CLASSIFIED)
            d.first_seen = OCTOBER
        # withdrawn false positive, URL-scoped threat, and internal-only feed threat on public.example.com
        record_threats(s, pub, ["phishing"], source_slug=DETECTOR_SOURCE)
        s.flush()
        withdraw(s, domain=pub)
        record_url_threats(s, "https://public.example.com/hacked", ["malware"])
        internal_lic = s.scalar(select(SourceLicense).where(SourceLicense.redistribution_allowed.is_(False)).limit(1))
        internal_src = DataSource(slug="test-internal-feed", name="Internal", kind="threat_feed",
                                  license_id=internal_lic.id, enabled=True)
        s.add(internal_src)
        s.flush()
        s.add(ThreatIntelligence(domain_id=pub.id, threat_type=ThreatType.SCAM, source_id=internal_src.id))
        s.flush()
        s.execute(update(ThreatIntelligence).values(first_seen=OCTOBER))

    j = client.get("/api/v1/admin/infographic", headers=admin, params={"month": "2026-10"}).json()
    assert j["totals"]["published"] == 1  # secret.example.net excluded
    assert j["threats"]["new_domains"] == 0 and j["threats"]["own_domains"] == 0


def test_what_spared_the_ai_and_what_the_detector_and_guard_did(engine, clean, client, admin):
    """Answers given without the AI, failed calls apart, the detector's pages, campaigns, Guard and page crashes."""
    import uuid

    from classification.engine import REVIEW_SOURCE
    from database.models import AIPrediction, DetectorVerdict, JobStatus, ScanJob, ScanReason, ScanResult
    from tests.integration.test_classification import make_scan

    at = OCTOBER
    scans = {n: make_scan(engine, n) for n in ("kit-one.example.net", "kit-two.example.net", "news.example.com")}
    with Session(engine) as s, s.begin():
        ids = {n: s.scalar(select(Domain.id).where(Domain.normalized_domain == n)) for n in scans}
        s.execute(update(Domain).values(first_seen=EARLIER))
        s.execute(update(ScanResult).values(created_at=at))
        for n in ("kit-one.example.net", "kit-two.example.net"):  # one phishing kit on two names: one campaign
            s.get(ScanResult, scans[n]).content_fingerprint = "f" * 64
            record_threats(s, s.get(Domain, ids[n]), ["phishing"], source_slug=REVIEW_SOURCE)
        s.execute(update(ThreatIntelligence).values(first_seen=at))
        for provider, status in (("evren", "valid"), ("evren", "provider_error"), ("evren", "invalid_json"),
                                 ("yasmama", "valid"), ("yasmama", "valid")):
            s.add(AIPrediction(domain_id=ids["news.example.com"], provider=provider, model=f"{provider}-model",
                               prompt_version="x", taxonomy_version="3.0.0", validation_status=status,
                               primary_category_id="news" if status == "valid" else None, created_at=at))
        s.flush()
        kept = s.get(ScanResult, scans["news.example.com"])  # the page had not changed: the answer was kept
        kept.reused_prediction_id = s.scalar(select(AIPrediction.id).where(AIPrediction.provider == "evren")
                                             .order_by(AIPrediction.id).limit(1))
        for n, positive in (("kit-one.example.net", True), ("kit-two.example.net", True), ("news.example.com", False)):
            s.add(DetectorVerdict(domain_id=ids[n], scan_result_id=scans[n], rule="page_proven_v5", positive=positive,
                                  signals={}, created_at=at))
        for status, code in ((JobStatus.SUCCEEDED, None), (JobStatus.FAILED, "timeout"),
                             (JobStatus.FAILED, "page_crashed")):
            s.add(ScanJob(id=uuid.uuid4(), domain_id=ids["news.example.com"], reason=ScanReason.MANUAL, status=status,
                          error_code=code, finished_at=at))
        s.add_all([FeedDownloadDaily(day=date(2026, 10, 9), feed="phishing.txt", downloads=4, callers=2),
                   FeedDownloadDaily(day=date(2026, 10, 9), feed="guard-security.json", downloads=48, callers=3),
                   FeedDownloadDaily(day=date(2026, 10, 9), feed="guard-family.json", downloads=24, callers=1),
                   FeedDownloadDaily(day=date(2026, 10, 10), feed="guard-security.json", downloads=60, callers=6)])

    j = client.get("/api/v1/admin/infographic", headers=admin, params={"month": "2026-10"}).json()
    ai = j["ai"]
    assert (ai["answers"], ai["valid"], ai["local_answers"], ai["provider_errors"]) == (5, 3, 2, 1)
    assert (ai["ai_answers"], ai["ai_valid"], ai["kept_unchanged"]) == (2, 1, 1)
    assert ai["models"] == ["evren-model"]  # the local classifier is not an AI model, a failed call names none
    th = j["threats"]
    assert (th["detector_pages"], th["detector_positive"]) == (3, 2)
    assert (th["clones"], th["clone_groups"], th["largest_clone"]) == (0, 0, 0)  # two subdomains of one name: one site
    c = j["crawler"]
    assert (c["failed"], c["blocked"], c["page_crashed"]) == (1, 1, 1)  # the crash is the page's, not ours
    u = j["usage"]
    assert (u["feed_downloads"], u["guard_requests"], u["guard_browsers"]) == (4, 132, 5)  # (3 + 1 + 6) / 2 days
    assert {f["key"] for f in u["formats"]} == {"txt"} and j["demand"]["feed_downloads"] == 4


def test_clones_are_the_same_text_on_separate_names(engine, clean, client, admin):
    """A card says in public how many threat sites show one page: the same text counts, a shared server does not."""
    from classification.engine import REVIEW_SOURCE
    from database.models import ScanResult
    from tests.integration.test_classification import make_scan

    def site(name, text, *, ips=(), http=200, threat=True, status=None):
        scan = make_scan(engine, name)
        with Session(engine) as s, s.begin():
            row = s.get(ScanResult, scan)
            row.content_fingerprint, row.resolved_ips, row.http_status = text, list(ips), http
            d = s.get(Domain, row.domain_id)
            d.first_seen = EARLIER
            if threat:
                record_threats(s, d, ["scam"], source_slug=REVIEW_SOURCE)
            if status:
                d.classification_status = status

    for name in ("example-panel-one.net", "www.example-panel-one.net", "example-panel-two.net", "example-panel-three.net",
                 "kit-a.framer.website", "kit-b.framer.website"):  # the last two: two customers of one platform
        site(name, "panel" if name.count("panel") else "kit")
    for i in range(3):
        site(f"example-neighbour-{i}.net", f"own text {i}", ips=["198.51.100.7"])  # one server, three pages
        site(f"example-gone-{i}.net", "not found", http=404)
    for i in range(2):
        site(f"example-parked-{i}.net", "this name is for sale")
        site(f"example-honest-{i}.net", "this name is for sale", threat=False, status=ClassificationStatus.CLASSIFIED)
    site("example-later.net", "panel")
    with Session(engine) as s, s.begin():
        s.execute(update(ThreatIntelligence).values(first_seen=OCTOBER))
        later = s.scalar(select(Domain.id).where(Domain.normalized_domain == "example-later.net"))
        s.execute(update(ThreatIntelligence).where(ThreatIntelligence.domain_id == later)
                  .values(first_seen=datetime(2026, 11, 5, tzinfo=UTC)))

    th = client.get("/api/v1/admin/infographic", headers=admin, params={"month": "2026-10"}).json()["threats"]
    assert (th["clones"], th["clone_groups"], th["largest_clone"]) == (5, 2, 3)


def test_guard_and_custom_lists_are_counted(engine, clean, client, fake_redis):
    assert client.get("/api/v1/feeds/guard.json", params={"profile": "family"}).status_code == 200
    assert client.get("/api/v1/feeds/guard.json", params={"cats": "news"}).status_code == 200
    assert client.get("/api/v1/feeds/custom.txt", params={"cats": "news"}).status_code == 200
    assert client.get("/api/v1/feeds/guard.json", params={"profile": "nope"}).status_code == 422  # not counted
    counted = {k.decode(): int(v) for key in fake_redis.keys("demand:*:feeds")
               for k, v in fake_redis.hgetall(key).items()}
    assert counted == {"guard-family.json": 1, "guard-custom.json": 1, "custom.txt": 1}
