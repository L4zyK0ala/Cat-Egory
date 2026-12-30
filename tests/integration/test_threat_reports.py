"""Learning attacks from research, finding them in scans, and what visitors get to see (threats/reports.py, mobile.py)."""
import json
import time
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ai_providers.base import ProviderError
from ai_providers.schemas import Completion
from backend.app.scan_tasks import store_result
from common.config import get_settings
from database.models import DataSource, Domain, LearnedTrace, MobileSighting, ScanJob, ThirdPartyHost, ThreatReport
from integrations.engine import SourceError
from tests.integration.test_scan_pipeline import ZONE, S, add, run_precheck, success_result
from threats import mobile, reports

NOW = datetime.now(UTC)
SITE = "gazete.com.tr"
HOSTS = ZONE | {SITE: {"A": ["93.184.215.40"]}}
URL = "https://blog.confiant.com/p/kit"
PAGE = ("<p>GhostWave reaches iPhones through hacked shops. It loads from cdn[.]evil-kit[.]net and google[.]com, "
        + "x " * 200 + "</p>")


def feed(url):
    if "confiant" not in url:
        raise OSError("down")
    items = "".join(f"<item><title>{t}</title><link>{u}</link><pubDate>{format_datetime(NOW - timedelta(days=d))}</pubDate>"
                    "<description>x</description></item>"
                    for t, u, d in (("Kit on iPhones", URL, 1), ("Old", "https://blog.confiant.com/p/old", 200)))
    return f"<rss><channel>{items}</channel></rss>".encode()


def model(**answer):
    def ask(system, user):
        return Completion(text=json.dumps({"about": True, "platforms": ["ios"], "family": "GhostWave",
                                           "delivery": ["cdn.evil-kit.net", "google.com"], **answer}),
                          model="m", input_tokens=900, output_tokens=40)

    ask.provider = "evren"
    return ask


def site(s, name, host=None):
    d = Domain(domain=name, normalized_domain=name, registrable_domain=name, public_suffix="com.tr",
               source_id=s.scalar(select(DataSource.id).where(DataSource.slug == "manual")))
    s.add(d)
    s.flush()
    if host:
        s.add(ThirdPartyHost(domain_id=d.id, host=host, registrable="evil-kit.net", kinds=["script"], first_seen=NOW,
                             last_seen=NOW))
    return d.id


@pytest.fixture
def learned(engine, clean):
    with Session(engine) as s, s.begin():
        site(s, "magaza.com.tr", "a.cdn.evil-kit.net")
        assert reports.collect(s, feed, now=NOW) == 1 and reports.collect(s, feed, now=NOW) == 0
        report, = reports.waiting(s, 5)
        assert reports.read(s, report, lambda url: PAGE, model()) == 1


def test_an_article_teaches_hosts_and_known_sites_are_scanned_again(learned, engine):
    with Session(engine) as s:
        report = s.scalar(select(ThreatReport))
        assert (report.status, report.family, report.platforms, report.input_tokens) == ("read", "GhostWave", ["ios"], 900)
        traces = {t.host: t.refused for t in s.scalars(select(LearnedTrace))}
        assert traces["cdn.evil-kit.net"] is None and traces["google.com"]       # a popular name never becomes a trace
        job, = s.scalars(select(ScanJob)).all()
        assert (str(job.reason), job.priority) == ("rescan", 4)


def test_a_scan_finds_a_learned_host_in_the_pages_code(learned, client, engine, admin):
    add(client, admin, SITE)
    _, job_id = run_precheck(engine, SITE, HOSTS)
    result = success_result(job_id, domain=SITE)
    result.requested_url = result.final_url = f"https://{SITE}/"
    result.mobile, result.code_hosts = [], ["x.cdn.evil-kit.net", "cdn.good.net"]
    with Session(engine) as s, s.begin():
        assert store_result(s, result, job_id, S) == "succeeded"
    out = client.get("/api/v1/admin/mobile", headers=admin).json()
    trace, = out["sites"][0]["traces"]
    assert (trace["family"], trace["detail"], trace["source"]) == ("GhostWave", "x.cdn.evil-kit.net/", URL)
    assert [(r["feed"], r["learned"], r["refused"]) for r in out["reports"]] == [("Confiant", 1, 1)]


def test_a_host_many_sites_load_is_refused(engine, clean, monkeypatch):
    monkeypatch.setattr(reports, "MAX_COMMON", 2)
    with Session(engine) as s, s.begin():
        for i in range(3):
            site(s, f"m{i}.com.tr", "w.evil-kit.net")
        assert reports.learn(s, "evil-kit.net", family=None, report_id=None) == 0
        assert s.scalar(select(LearnedTrace.refused)) == "3 scanned sites load it"
        assert reports.matches(s, {"w.evil-kit.net"}) == []
        assert reports.unfit(s, "pages.dev") and reports.unfit(s, "abc.pages.dev") is None


def test_a_publishers_file_brings_hundreds_of_names(engine, clean, monkeypatch):
    lab = reports.Feed("confiant", "Confiant", "https://blog.confiant.com/feed", mobile=True, github=("Lab",))
    monkeypatch.setattr(reports, "feeds", lambda: [lab])
    page = PAGE + '<a href="https://github.com/Lab/IOC/tree/main/kit">list</a>'
    names = [f"evil-{i}.net" for i in range(500)]

    def get(url):
        if "api.github.com" in url:
            return json.dumps({"tree": [{"path": "kit/domains.csv", "type": "blob", "size": 9000}]}).encode()
        return "\n".join(["www.evil-0.net", *names[1:], "google.com"]).encode()

    def down(url):
        raise OSError("down")

    def refuses(url):
        raise SourceError("http_status", "feed answered HTTP 403")

    began = time.perf_counter()
    with Session(engine) as s, s.begin():
        site(s, "magaza.com.tr", "x.evil-0.net")
        s.execute(update(ThirdPartyHost).values(registrable="evil-0.net"))
        reports.collect(s, feed, now=NOW)
        report = s.scalar(select(ThreatReport).where(ThreatReport.url == URL))
        ask = model(delivery=[], lists=["F1"])
        assert reports.read(s, report, lambda url: page, ask, down) == 0
        assert report.status == "new" and report.error.startswith("ValueError: indicator files: OSError")
        assert reports.read(s, report, lambda url: page, ask, refuses) == 0        # too many requests: no failed attempt
        assert (report.status, report.attempts) == ("new", 1) and report.error.startswith("waiting: indicator files")
        assert reports.read(s, report, lambda url: page, ask, get) == 500
        assert s.scalar(select(LearnedTrace.refused).where(LearnedTrace.host == "google.com"))
        assert reports.matches(s, {"x.evil-0.net"}) and len(s.scalars(select(ScanJob)).all()) == 1
        report.status, report.attempts = "new", 2                                 # at last the article alone has to do
        assert reports.read(s, report, lambda url: page, ask, down) == 500 and report.status == "read"
        report.status, report.attempts, report.created_at = "new", 2, NOW - timedelta(days=4)
        assert reports.read(s, report, lambda url: page, ask, refuses) == 500 and report.status == "read"
    assert time.perf_counter() - began < 30


def test_an_article_that_cannot_be_read_is_tried_three_times(engine, clean):
    def down(system, user):
        raise ProviderError("timeout", "no answer")

    with Session(engine) as s, s.begin():
        reports.collect(s, feed, now=NOW)
        report = s.scalar(select(ThreatReport).where(ThreatReport.url == URL))
        for expected in ("new", "new", "failed"):
            assert reports.read(s, report, lambda url: PAGE, down) == 0 and report.status == expected
        assert reports.waiting(s, 5) == []


def test_an_attacker_a_person_confirms_is_looked_for_too(engine, clean):
    with Session(engine) as s, s.begin():
        mobile.flag_attacker(s, "own-find.net", now=NOW, family="Coruna")
        assert reports.matches(s, {"js.own-find.net"})[0]["family"] == "Coruna"


# ----------------------------------------------------------------------------- what visitors see


@pytest.fixture
def told(engine, client, admin):
    """A site with two traces whose owner was told eight days ago."""
    add(client, admin, SITE)
    with Session(engine) as s, s.begin():
        d = s.scalar(select(Domain.id).where(Domain.normalized_domain == SITE))
        for mark in ("t1", "t2"):
            s.add(MobileSighting(domain_id=d, kind="trace", mark=mark, status="notified", first_seen=NOW - timedelta(days=9),
                                 last_seen=NOW, decided_at=NOW - timedelta(days=8)))


def warn(client, admin, on=True):
    return client.post("/api/v1/admin/mobile/sites/warn", headers=admin, json={"domain": SITE, "warn": on})


def public(client):
    return client.get(f"/api/v1/domain/{SITE}").json()["phone_attack_trace_since"]


def test_visitors_are_warned_only_when_a_person_says_so(told, client, engine, admin):
    assert public(client) is None
    assert warn(client, admin).status_code == 200 and public(client) is not None
    risk = client.get(f"/api/v1/domain/{SITE}").json()["risk"]
    assert not any(v is True for v in risk.values())                              # still no threat of its own
    assert warn(client, admin, on=False).status_code == 200 and public(client) is None
    warn(client, admin)
    with Session(engine) as s, s.begin():
        mobile.record(s, s.scalar(select(Domain).where(Domain.normalized_domain == SITE)), [], now=NOW + timedelta(days=4))
    assert public(client) is None                                                 # clean: the note goes by itself


def test_the_owner_has_time_and_one_trace_is_not_enough(told, client, engine, admin):
    with Session(engine) as s, s.begin():
        s.execute(update(MobileSighting).values(decided_at=NOW - timedelta(days=6)))
    assert (warn(client, admin).status_code, warn(client, admin).json()["error"]["code"]) == (409, "too_early")
    with Session(engine) as s, s.begin():
        s.execute(update(MobileSighting).values(decided_at=NOW - timedelta(days=30)))
        s.execute(update(MobileSighting).where(MobileSighting.mark == "t2").values(gone_at=NOW))
    assert warn(client, admin).json()["error"]["code"] == "not_enough"


def test_the_radar_tells_numbers_and_research_but_no_names(told, client, engine, monkeypatch):
    monkeypatch.setattr(get_settings(), "stats_cache_seconds", 0)
    assert client.get("/api/v1/radar").json()["mobile"] is None                   # not before the list is published
    with Session(engine) as s, s.begin():
        s.add(ThreatReport(feed="confiant", url=URL, title="Kit on iPhones", published_at=NOW, status="read", family="GhostWave"))
        s.add(ThreatReport(feed="confiant", url=URL + "2", title="Awards", published_at=NOW, status="other"))
    monkeypatch.setattr(get_settings(), "mobile_threats_list", True)
    body = client.get("/api/v1/radar?days=7")
    out = body.json()["mobile"]
    assert (out["sites"], out["live"], out["told"], out["clean"]) == (1, 1, 1, 0)
    assert [r["title"] for r in out["reports"]] == ["Kit on iPhones"] and SITE not in body.text
