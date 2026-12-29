import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.app import adtech
from backend.app.scan_tasks import store_result
from backend.app.third_party import record
from classification.taxonomy import default_taxonomy
from common.config import get_settings
from crawler.result import CrawlResult
from crawler.storage import MemoryStore
from database.models import AdtechHost, AuditLog, Domain, FeedRelease
from feeds.builder import build
from tests.integration.test_scan_pipeline import ZONE, S, add, run_precheck, success_result

# Five Turkish sites (.tr) load an ad network, a tracker, a CDN and a font host; one foreign site loads a pixel.
TR_SITES = [f"site{i}.com.tr" for i in range(5)]
LOADS = {"ads.adnet.com.tr": ["script"], "pop.popnet.com.tr": ["document"], "px.trackco.com.tr": ["image", "ping"],
         "cdn.jsdelivr.net": ["script"], "fonts.fontco.com.tr": ["font", "stylesheet"],
         "mc.yandex.ru": ["script", "xhr"]}


HOSTS = ZONE | {n: {"A": [f"93.184.215.{40 + i}"]} for i, n in enumerate([*TR_SITES, "world.com"])}


def scanned(client, engine, admin, name, hosts):
    add(client, admin, name)
    _, job_id = run_precheck(engine, name, HOSTS)
    result = success_result(job_id, domain=name)
    result.requested_url = result.final_url = f"https://{name}/"
    result.redirect_chain = [{"url": f"https://{name}/", "status": 200}]
    result.request_hosts = hosts
    with Session(engine) as s, s.begin():
        assert store_result(s, result, job_id, S) == "succeeded"


@pytest.fixture
def measured(client, engine, admin):
    for name in TR_SITES:
        scanned(client, engine, admin, name, LOADS)
    scanned(client, engine, admin, "world.com", {"px.trackco.com.tr": ["image"], "solo.lonely.com.tr": ["script"]})


def rows(engine, min_sites=5):
    with Session(engine) as s:
        _, out = adtech.review_rows(s, now=datetime.now(UTC), min_sites=min_sites)
    return {r.row.registrable: r for r in out}


def decide(engine, name, kind, **kw):
    with Session(engine) as s, s.begin():
        h = adtech.decide(s, name, kind, now=datetime.now(UTC), **kw)
        h.checks = 2  # an automatic entry that passed its second look
        return h.status


def test_candidates_follow_the_rule(measured, engine):
    got = rows(engine)
    assert {n for n, r in got.items() if r.candidate} == {"adnet.com.tr", "popnet.com.tr", "trackco.com.tr"}
    assert got["jsdelivr.net"].reason == "never_list"       # blocking it breaks pages
    assert got["yandex.ru"].reason == "never_list"           # listed host by host only
    assert got["fontco.com.tr"].reason == "quiet"           # fonts and styles carry no ad
    assert got["trackco.com.tr"].row.turkish_sites == 5     # the foreign site does not count
    assert "lonely.com.tr" not in rows(engine, min_sites=1)  # Turkish sites only


def test_infrastructure_by_our_own_category(measured, engine):
    with Session(engine) as s, s.begin():
        s.add(Domain(domain="adnet.com.tr", normalized_domain="adnet.com.tr", registrable_domain="adnet.com.tr",
                     public_suffix="com.tr", primary_category_id="content-delivery-networks"))
    assert rows(engine)["adnet.com.tr"].reason == "infrastructure"


def test_decisions_list_reject_and_leave_the_candidates(measured, engine):
    assert decide(engine, "adnet.com.tr", "ads") == "listed"
    assert decide(engine, "pop.popnet.com.tr", "popunder") == "listed"  # one host, not the whole name
    assert decide(engine, "trackco.com.tr", "infrastructure", note="their own widget") == "rejected"
    assert decide(engine, "mc.yandex.ru", "tracking") == "listed"         # a host under a never-list name is fine
    got = rows(engine)
    assert not any(r.candidate for r in got.values())
    assert got["adnet.com.tr"].reason == "decided"
    assert got["popnet.com.tr"].reason == "decided"  # a host under it was decided
    with Session(engine) as s:
        h = s.scalar(select(AdtechHost).where(AdtechHost.name == "adnet.com.tr"))
        assert (h.scope, h.kind, h.evidence["turkish_sites"], h.evidence["kinds"]) == ("registrable", "ads", 5,
                                                                                       ["script"])
        assert s.scalar(select(AdtechHost.scope).where(AdtechHost.name == "pop.popnet.com.tr")) == "host"
        assert s.scalar(select(AuditLog.action).where(AuditLog.target_id == "adnet.com.tr")) == "adtech.decide"
        assert adtech.listed_names(s) == {"tr-ads": ["adnet.com.tr", "pop.popnet.com.tr"],
                                          "tr-trackers": ["mc.yandex.ru"]}


def test_decisions_need_evidence_and_respect_the_never_list(measured, engine):
    with pytest.raises(adtech.AdtechError) as e:
        decide(engine, "unseen.com.tr", "ads")
    assert e.value.code == "not_measured"
    with pytest.raises(adtech.AdtechError) as e:
        decide(engine, "jsdelivr.net", "ads")
    assert e.value.code == "never_list"
    assert decide(engine, "jsdelivr.net", "infrastructure") == "rejected"  # saying "never" is always allowed
    with pytest.raises(adtech.AdtechError) as e:
        decide(engine, "adnet.com.tr", "banners")
    assert e.value.code == "invalid_kind"


def test_withdraw_and_undecide(measured, engine):
    decide(engine, "adnet.com.tr", "ads")
    with Session(engine) as s, s.begin():
        adtech.withdraw(s, "adnet.com.tr", now=datetime.now(UTC), note="breaks the news player")
    with Session(engine) as s:
        assert adtech.listed_names(s)["tr-ads"] == []
    assert rows(engine)["adnet.com.tr"].candidate is False  # withdrawn stays decided
    with Session(engine) as s, s.begin(), pytest.raises(adtech.AdtechError):
        adtech.withdraw(s, "adnet.com.tr", now=datetime.now(UTC))
    with Session(engine) as s, s.begin():
        adtech.undecide(s, "adnet.com.tr")
    assert rows(engine)["adnet.com.tr"].candidate is True


def test_names_no_site_loads_any_more_are_withdrawn(measured, engine):
    decide(engine, "adnet.com.tr", "ads")
    decide(engine, "mc.yandex.ru", "tracking")
    later = datetime.now(UTC) + timedelta(days=100)
    with Session(engine) as s, s.begin():
        assert adtech.expire_stale(s, now=later, days=90) == 2
    with Session(engine) as s, s.begin():  # one site loads the ad network again: it would have stayed
        site = s.scalar(select(Domain).where(Domain.normalized_domain == TR_SITES[0]))
        record(s, site, CrawlResult(job_id="j", domain=site.normalized_domain, requested_url=f"https://{TR_SITES[0]}/",
                                    final_url=f"https://{TR_SITES[0]}/",
                                    request_hosts={"ads.adnet.com.tr": ["script"]}), now=later, keep_days=90)
        s.execute(AdtechHost.__table__.update().where(AdtechHost.name == "adnet.com.tr").values(status="listed"))
        assert adtech.expire_stale(s, now=later, days=90) == 0
        assert s.scalar(select(AuditLog.action).where(AuditLog.action == "adtech.expire").limit(1)) == "adtech.expire"


def feed(store, engine, name):
    with Session(engine) as s:
        key = s.scalar(select(FeedRelease.object_key).where(FeedRelease.feed == name).order_by(FeedRelease.id.desc()))
    return None if key is None else store.get(key).decode()


TRACKERS = {
    # every site loads the telemetry host, one also shows a picture from the site people visit
    "visualstudio.com": [["dc.services.visualstudio.com"]] * 4 + [["dc.services.visualstudio.com",
                                                                   "www.visualstudio.com", "visualstudio.com"]],
    # a random collector per page under one analytics name
    "bik.gov.tr": [["cdn.p.analitik.bik.gov.tr", f"v2-{i}.collector.p.analitik.bik.gov.tr"] for i in range(5)],
    "plausible.io": [["plausible.io"]] * 5,                    # the bare name is the service
    "newrelic.com": [["js-agent.newrelic.com"]] * 4 + [["odd.newrelic.com"]],
}


@pytest.fixture
def trackers(client, engine, admin):
    for i, name in enumerate(TR_SITES[:5]):
        scanned(client, engine, admin, name, {h: ["script"] for per_site in TRACKERS.values() for h in per_site[i]})


def test_a_tracker_blocks_only_the_hosts_sites_load(trackers, engine):
    for name in TRACKERS:
        decide(engine, name, "tracking", origin="auto", confidence=0.95, narrow=True)
    with Session(engine) as s:
        listed = {h.name: h for h in adtech.public_rows(s)}
        assert {n: h.scope for n, h in listed.items()} == {"visualstudio.com": "hosts", "bik.gov.tr": "hosts",
                                                           "plausible.io": "registrable", "newrelic.com": "hosts"}
        assert adtech.blocks(s, list(listed.values())) == {
            "visualstudio.com": ["dc.services.visualstudio.com"],    # never its own front page
            "bik.gov.tr": ["p.analitik.bik.gov.tr"],
            "plausible.io": ["plausible.io"],
            "newrelic.com": ["js-agent.newrelic.com"]}               # one site alone does not add a host
        exact = adtech.blocks(s, list(listed.values()), exact=True)
        assert exact["bik.gov.tr"] == ["cdn.p.analitik.bik.gov.tr", "p.analitik.bik.gov.tr"]
        assert exact["visualstudio.com"] == ["dc.services.visualstudio.com"]
        # half a year later no site has loaded them
        assert adtech.blocks(s, [listed["newrelic.com"]], now=datetime.now(UTC) + timedelta(days=180)) == {
            "newrelic.com": []}


def test_hosts_visitors_use_stay_off_the_lists(client, engine, admin):
    for i, name in enumerate(TR_SITES[:5]):
        scanned(client, engine, admin, name, {"app.adjust.com": ["image"], "view.adjust.com": ["script"],
                                              f"c{i}.eu.track.example.net": ["fetch"], "go.track.example.net": ["fetch"]})
    decide(engine, "adjust.com", "tracking", origin="auto", narrow=True)
    decide(engine, "example.net", "tracking", origin="auto", narrow=True)
    with Session(engine) as s, s.begin():
        rows = {h.name: h for h in adtech.public_rows(s)}
        assert adtech.blocks(s, list(rows.values())) == {
            "adjust.com": ["view.adjust.com"], "example.net": ["track.example.net"]}
        rows["example.net"].evidence = {**rows["example.net"].evidence, "linked": ["go.track.example.net"]}
        assert adtech.blocks(s, [rows["example.net"]])["example.net"] == ["eu.track.example.net"]
    # where the shared parent would take the linked host along, the hosts themselves are written
    seen = {"a.track.example.net": 3, "b.track.example.net": 2}
    assert adtech._covers_but("example.net", seen, set()) == {"track.example.net": 5}
    assert adtech._covers_but("example.net", seen, {"go.track.example.net"}) == seen


def test_a_person_who_picks_the_whole_name_gets_it(trackers, engine):
    decide(engine, "newrelic.com", "tracking", origin="auto", narrow=True)
    decide(engine, "newrelic.com", "tracking")
    decide(engine, "bik.gov.tr", "ads", narrow=True)  # ad networks are listed whole
    with Session(engine) as s:
        assert adtech.listed_names(s) == {"tr-ads": ["bik.gov.tr"], "tr-trackers": ["newrelic.com"]}


def test_ad_hosts_are_spelled_out_for_exact_formats(client, engine, admin):
    for i, name in enumerate(TR_SITES[:5]):
        scanned(client, engine, admin, name, {"ad.doubleclick.net": ["script"], f"r{i}.frame.doubleclick.net": ["document"]})
    decide(engine, "doubleclick.net", "ads", origin="auto", narrow=True)
    with Session(engine) as s:
        assert adtech.listed_names(s)["tr-ads"] == ["doubleclick.net"]
        assert adtech.listed_names(s, exact=True)["tr-ads"] == ["ad.doubleclick.net", "doubleclick.net"]


def test_migration_narrows_the_trackers_listed_whole(trackers, engine):
    for name in TRACKERS:
        decide(engine, name, "tracking", origin="auto")
    decide(engine, "newrelic.com", "tracking")  # a person's choice stays
    path = Path(__file__).parents[2] / "database/migrations/versions/20261228_0025_adtech_hosts_scope.py"
    update = re.search(r'op\.execute\("""(.*?)"""\)', path.read_text(), re.S)[1]
    with Session(engine) as s, s.begin():
        s.execute(text(update))
    with Session(engine) as s:
        assert {h.name: h.scope for h in adtech.public_rows(s)} == {
            "visualstudio.com": "hosts", "bik.gov.tr": "hosts", "plausible.io": "registrable",
            "newrelic.com": "registrable"}


def test_feeds_only_when_published(measured, engine):
    decide(engine, "adnet.com.tr", "ads")
    decide(engine, "mc.yandex.ru", "tracking")
    store = MemoryStore()
    with Session(engine) as s, s.begin():
        build(s, store, default_taxonomy())
    assert feed(store, engine, "tr-ads.txt") is None
    with Session(engine) as s, s.begin():
        build(s, store, default_taxonomy(), adtech=True, homepage="https://cat-egory.org/feeds")
    ads = feed(store, engine, "tr-ads.adblock")
    assert "! License: CC0-1.0" in ads and "! Homepage: https://cat-egory.org/feeds" in ads and "! Expires: 1 day" in ads
    assert [ln for ln in ads.splitlines() if not ln.startswith("!")] == ["||adnet.com.tr^"]
    assert "0.0.0.0 mc.yandex.ru" in feed(store, engine, "tr-trackers.hosts")
    dns = [ln for ln in feed(store, engine, "profile-dns.txt").splitlines() if not ln.startswith("#")]
    assert dns == ["adnet.com.tr", "ads.adnet.com.tr", "mc.yandex.ru"]  # a plain list blocks only what it spells
    assert "0.0.0.0 ads.adnet.com.tr" in feed(store, engine, "tr-ads.hosts")


def test_admin_api(measured, client, admin, make_key):
    body = client.get("/api/v1/admin/adtech/review", headers=admin).json()
    assert body["min_sites"] == get_settings().adtech_min_turkish_sites == 5
    assert body["candidates"] == 3 and body["lists_published"] is False
    only = client.get("/api/v1/admin/adtech/review?view=candidates", headers=admin).json()["rows"]
    assert {r["name"] for r in only} == {"adnet.com.tr", "popnet.com.tr", "trackco.com.tr"}

    r = client.post("/api/v1/admin/adtech/decide", headers=admin, json={"name": "ADS.adnet.com.tr", "kind": "ads"})
    assert r.status_code == 200 and (r.json()["name"], r.json()["scope"]) == ("ads.adnet.com.tr", "host")
    assert client.post("/api/v1/admin/adtech/decide", headers=admin,
                       json={"name": "jsdelivr.net", "kind": "ads"}).json()["error"]["code"] == "never_list"
    whole = client.get("/api/v1/admin/adtech/review?view=decided", headers=admin).json()
    assert whole["decided"] == {"ads": 1, "tracking": 0, "waiting": 0, "never": 0, "withdrawn": 0}
    decided = whole["rows"]
    assert decided[0]["decisions"][0]["blocks"] == ["ads.adnet.com.tr"]  # what the lists would write for it
    assert [(r["name"], r["decisions"][0]["name"]) for r in decided] == [("adnet.com.tr", "ads.adnet.com.tr")]
    assert client.post("/api/v1/admin/adtech/withdraw", headers=admin, json={"name": "ads.adnet.com.tr"}).json()[
        "status"] == "withdrawn"
    assert [d["status"] for d in client.get("/api/v1/admin/adtech/decisions", headers=admin).json()] == ["withdrawn"]
    assert client.post("/api/v1/admin/adtech/undecide", headers=admin, json={"name": "ads.adnet.com.tr"}
                       ).status_code == 204
    assert client.post("/api/v1/admin/adtech/undecide", headers=admin, json={"name": "ads.adnet.com.tr"}
                       ).status_code == 404

    contributor, _ = make_key("contributor")
    assert client.get("/api/v1/admin/adtech/review", headers=contributor).status_code == 403
    assert client.post("/api/v1/admin/adtech/decide", headers=contributor,
                       json={"name": "adnet.com.tr", "kind": "ads"}).status_code == 403
    assert client.get("/api/v1/admin/adtech/review").status_code == 401


def test_public_list_and_custom_feed(measured, client, admin, monkeypatch):
    client.post("/api/v1/admin/adtech/decide", headers=admin, json={"name": "adnet.com.tr", "kind": "ads"})
    client.post("/api/v1/admin/adtech/decide", headers=admin, json={"name": "mc.yandex.ru", "kind": "tracking"})
    client.post("/api/v1/admin/adtech/decide", headers=admin, json={"name": "trackco.com.tr", "kind": "ignore"})
    assert client.get("/api/v1/adtech").status_code == 404
    assert client.get("/api/v1/feeds/custom.txt?security=false&ads=true").json()["error"]["code"] == "not_published"

    monkeypatch.setattr(get_settings(), "adtech_lists", True)
    body = client.get("/api/v1/adtech").json()
    assert body["license"] == "CC0-1.0" and "second model" in body["decided_by"]
    assert [(e["name"], e["list"], e["turkish_sites"]) for e in body["entries"]] == [
        ("adnet.com.tr", "tr-ads", 5), ("mc.yandex.ru", "tr-trackers", 5)]
    plain = client.get("/api/v1/feeds/custom.txt?security=false&ads=true&trackers=true").text
    assert [ln for ln in plain.splitlines() if not ln.startswith("#")] == ["adnet.com.tr", "ads.adnet.com.tr",
                                                                          "mc.yandex.ru"]
    rules = client.get("/api/v1/feeds/custom.adblock?security=false&ads=true").text
    assert [ln for ln in rules.splitlines() if not ln.startswith("!")] == ["||adnet.com.tr^"]
    assert [(e["scope"], e["blocks"]) for e in body["entries"]] == [("registrable", ["adnet.com.tr"]),
                                                                    ("host", ["mc.yandex.ru"])]
    assert "custom profile (ads, trackers)" in plain
    only_ads = client.get("/api/v1/feeds/custom.txt?security=false&ads=true").text
    assert "mc.yandex.ru" not in only_ads


def test_the_public_api_has_no_admin_adtech(engine, fake_redis, clean, monkeypatch):
    from fastapi.testclient import TestClient

    from tests.integration.test_hardening import build as build_app

    monkeypatch.setattr(get_settings(), "admin_routes", False)
    app = TestClient(build_app(engine, fake_redis))
    assert app.get("/api/v1/admin/adtech/review").status_code == 404
    assert app.get("/api/v1/adtech").status_code == 404  # off by default; the route itself is public
