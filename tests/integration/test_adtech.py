from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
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
        return adtech.decide(s, name, kind, now=datetime.now(UTC), **kw).status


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
    assert dns == ["adnet.com.tr", "mc.yandex.ru"]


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
    decided = client.get("/api/v1/admin/adtech/review?view=decided", headers=admin).json()["rows"]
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
    assert body["license"] == "CC0-1.0" and "no model" in body["decided_by"]
    assert [(e["name"], e["list"], e["turkish_sites"]) for e in body["entries"]] == [
        ("adnet.com.tr", "tr-ads", 5), ("mc.yandex.ru", "tr-trackers", 5)]
    text = client.get("/api/v1/feeds/custom.txt?security=false&ads=true&trackers=true").text
    assert [ln for ln in text.splitlines() if not ln.startswith("#")] == ["adnet.com.tr", "mc.yandex.ru"]
    assert "custom profile (ads, trackers)" in text
    only_ads = client.get("/api/v1/feeds/custom.txt?security=false&ads=true").text
    assert "mc.yandex.ru" not in only_ads


def test_the_public_api_has_no_admin_adtech(engine, fake_redis, clean, monkeypatch):
    from fastapi.testclient import TestClient

    from tests.integration.test_hardening import build as build_app

    monkeypatch.setattr(get_settings(), "admin_routes", False)
    app = TestClient(build_app(engine, fake_redis))
    assert app.get("/api/v1/admin/adtech/review").status_code == 404
    assert app.get("/api/v1/adtech").status_code == 404  # off by default; the route itself is public
