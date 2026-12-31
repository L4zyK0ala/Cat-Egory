"""Dangers to phones (threats/mobile.py): broken-into sites, fake apps, spreading names and the list."""
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.app.scan_tasks import store_result
from classification.engine import record_threats
from classification.taxonomy import default_taxonomy
from crawler.storage import MemoryStore
from database.models import (
    AuditLog,
    DataSource,
    Domain,
    MobileSighting,
    SpreadingHost,
    ThirdPartyHost,
    ThreatFeedEntry,
    UsomReport,
)
from feeds.builder import build, threat_members
from tests.integration.test_scan_pipeline import ZONE, S, add, run_precheck, success_result
from tests.integration.test_usom_reports import mail_settings, sent_tasks  # noqa: F401 - fixtures
from threats import mobile, usom

NOW = datetime.now(UTC)
SITE = "gazete.com.tr"
HOSTS = ZONE | {n: {"A": ["93.184.215.40"]} for n in (SITE, "sahte-banka.com.tr")}
TRACE = {"kind": "trace", "mark": "t1", "family": "Coruna", "detail": "gazete.com.tr/planted/loader.html"}
APP = {"kind": "app", "mark": "sahte-banka.com.tr", "family": None, "detail": "sahte-banka.com.tr/bank.apk"}


def scanned(client, engine, admin, name, found, now=None):
    add(client, admin, name)
    _, job_id = run_precheck(engine, name, HOSTS)
    result = success_result(job_id, domain=name)
    result.requested_url = result.final_url = f"https://{name}/"
    result.mobile = found
    with Session(engine) as s, s.begin():
        assert store_result(s, result, job_id, S) == "succeeded"


def again(engine, name, found, now):
    with Session(engine) as s, s.begin():
        mobile.record(s, s.scalar(select(Domain).where(Domain.normalized_domain == name)), found, now=now)


def sighting(engine):
    with Session(engine) as s:
        return s.scalar(select(MobileSighting))


def page(client, admin):
    return client.get("/api/v1/admin/mobile", headers=admin).json()


def test_a_broken_into_site_is_watched_told_and_closed_never_listed(client, engine, admin):
    scanned(client, engine, admin, SITE, [TRACE])
    with Session(engine) as s:
        domain = s.scalar(select(Domain).where(Domain.normalized_domain == SITE))
        assert domain.next_scan <= datetime.now(UTC) + timedelta(days=1)      # daily until it is clean
        assert mobile.mobile_rows(s) == [] and threat_members(s) == {} and mobile.waiting(s) == 1
    out = page(client, admin)
    assert out["counts"] == {"waiting": 1, "live": 1, "cleaned": 0, "spreading": 0, "listed": 0}
    one = out["sites"][0]
    assert (one["domain"], one["status"], one["gone_at"]) == (SITE, "open", None)
    assert SITE in one["notice"] and "planted/loader.html" in one["notice"]
    assert client.get("/api/v1/admin/overview", headers=admin).json()["mobile_waiting"] == 1

    assert client.post("/api/v1/admin/mobile/sites", headers=admin,
                       json={"domain": SITE, "status": "notified"}).status_code == 200
    assert page(client, admin)["counts"]["waiting"] == 0
    again(engine, SITE, [], NOW + timedelta(days=2))
    assert sighting(engine).gone_at is None                                    # one clean visit proves little
    again(engine, SITE, [], NOW + timedelta(days=4))
    assert sighting(engine).gone_at is not None and page(client, admin)["counts"]["cleaned"] == 1
    again(engine, SITE, [TRACE], NOW + timedelta(days=9))                       # broken into again
    assert (sighting(engine).status, sighting(engine).gone_at) == ("open", None)


def test_the_national_cert_is_told_by_mail_from_our_own_address(client, engine, admin, mail_settings, sent_tasks):  # noqa: F811
    code = {"kind": "trace", "mark": "t2", "family": None, "detail":
            '<script>if(document.getElementById("x"))return;var b="https://kit.example.net/planted/loader.html",r=1;'
            + "y" * 30 + '"https://www.googleads.example.com/half'}
    scanned(client, engine, admin, SITE, [TRACE, code])
    letter = page(client, admin)["letter"]
    assert letter["ready"] and letter["sender"] == "Cat-Egory <ihbar@cat-egory.org>" and letter["domains"] == [SITE]
    assert "gazete[.]com[.]tr" in letter["body"] and "- kit[.]example[.]net" in letter["body"]
    assert "hxxps://kit[.]example[.]net/planted/loader.html" in letter["body"]
    assert "googleads" not in letter["body"] and "https://kit" not in letter["body"]

    def send(domains=(SITE,)):
        return client.post("/api/v1/admin/mobile/usom", headers=admin, json={
            "domains": list(domains), "subject": letter["subject"], "body": letter["body"]})

    assert send(["baska.com.tr"]).status_code == 422
    r = send()
    assert r.status_code == 202, r.text
    assert sent_tasks == [("category.threats.usom_mail", [r.json()["id"]])]
    assert send().status_code == 409                                            # not twice
    posted = []

    def service(request):
        posted.append(json.loads(request.content))
        return httpx.Response(200, json={"id": "m1"})

    with Session(engine) as s, httpx.Client(transport=httpx.MockTransport(service)) as http:
        assert usom.deliver(s, r.json()["id"], http, mail_settings) == "sent"
        assert s.scalars(select(UsomReport)).all() == []                        # no request to list the victim
    assert posted[0]["from"] == "Cat-Egory <ihbar@cat-egory.org>" and posted[0]["to"] == ["ihbar@siberguvenlik.gov.tr"]
    out = page(client, admin)
    assert out["sites"][0]["usom"] == "sent" and out["sites"][0]["status"] == "open"   # the owner still has to hear of it
    assert out["letter"]["domains"] == [] and out["letter"]["body"] == ""


def test_a_failed_mail_can_be_sent_again(client, engine, admin, mail_settings, sent_tasks):  # noqa: F811
    scanned(client, engine, admin, SITE, [TRACE])
    body = {"domains": [SITE], "subject": "Konu", "body": "Metin"}
    first = client.post("/api/v1/admin/mobile/usom", headers=admin, json=body).json()["id"]
    with Session(engine) as s, httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500))) as http:
        assert usom.deliver(s, first, http, mail_settings) == "failed"
    out = page(client, admin)
    assert out["sites"][0]["usom"] == "failed" and out["letter"]["domains"] == [SITE]
    assert client.post("/api/v1/admin/mobile/usom", headers=admin, json=body).status_code == 202


def test_the_owner_is_told_by_mail_and_counts_as_told_once_it_left(client, engine, admin, mail_settings, sent_tasks,  # noqa: F811
                                                                  monkeypatch):
    monkeypatch.setattr(mail_settings, "contact_email", "iletisim@cat-egory.org")
    code = {"kind": "trace", "mark": "t2", "family": None, "detail": 'src="https://kit.example.net/planted/loader.html"'}
    scanned(client, engine, admin, SITE, [TRACE, code])
    one = page(client, admin)["sites"][0]
    assert SITE in one["subject"] and one["owner_mail"] is None
    assert "hxxps://kit[.]example[.]net/planted/loader.html" in one["notice"] and "https://kit" not in one["notice"]
    assert "gazete[.]com[.]tr/planted/loader.html" in one["notice"]

    def send(to="bilgi@gazete.com.tr", domain=SITE):
        return client.post("/api/v1/admin/mobile/sites/mail", headers=admin, json={
            "domain": domain, "recipient": to, "subject": one["subject"], "body": one["notice"]})

    for wrong in ("bilgi", "a@b.com, c@d.com", "Ad <a@b.com>", "a@b.com\nBcc: c@d.com", "a@b"):
        assert send(wrong).status_code == 422, wrong
    assert send(domain="baska.com.tr").status_code == 404
    first = send()
    assert first.status_code == 202, first.text
    assert sent_tasks == [("category.threats.usom_mail", [first.json()["id"]])] and send().status_code == 409
    waiting = page(client, admin)["sites"][0]
    assert (waiting["status"], waiting["owner_mail"]) == ("open", "queued")     # not told before it left

    def deliver(mail_id, status=200):
        posted = []

        def service(request):
            posted.append(json.loads(request.content))
            return httpx.Response(status, json={"id": "m1"})
        with Session(engine) as s, httpx.Client(transport=httpx.MockTransport(service)) as http:
            return usom.deliver(s, mail_id, http, mail_settings), posted[0]

    assert deliver(first.json()["id"], 500)[0] == "failed"
    out = page(client, admin)["sites"][0]
    assert (out["status"], out["owner_mail"]) == ("open", "failed")
    result, posted = deliver(send().json()["id"])
    assert result == "sent" and posted["to"] == ["bilgi@gazete.com.tr"] and posted["reply_to"] == "iletisim@cat-egory.org"
    told = page(client, admin)
    out = told["sites"][0]
    assert (out["status"], out["owner_mail"], out["owner_mail_to"]) == ("notified", "sent", "bilgi@gazete.com.tr")
    assert told["counts"]["waiting"] == 0 and told["letter"]["domains"] == [SITE]  # USOM still has to hear of it
    with Session(engine) as s:
        since = s.scalar(select(MobileSighting.decided_at).limit(1))
        assert "bilgi@" not in str(s.scalars(select(AuditLog.after).where(AuditLog.action == "mobile.owner_mail")).all())
    assert deliver(send("yazi@gazete.com.tr").json()["id"])[0] == "sent"        # a reminder
    with Session(engine) as s:
        assert s.scalar(select(MobileSighting.decided_at).limit(1)) == since    # does not start the days again


def test_a_false_alarm_stays_one(client, engine, admin):
    scanned(client, engine, admin, SITE, [TRACE])
    client.post("/api/v1/admin/mobile/sites", headers=admin, json={"domain": SITE, "status": "false_alarm"})
    again(engine, SITE, [TRACE], NOW + timedelta(days=1))
    with Session(engine) as s:
        assert mobile.waiting(s) == 0
        assert not mobile.watched(s, s.scalar(select(Domain.id).where(Domain.normalized_domain == SITE)))
    assert client.post("/api/v1/admin/mobile/sites", headers=admin,
                       json={"domain": "baska.com.tr", "status": "notified"}).status_code == 404


def test_an_older_crawler_that_did_not_look_changes_nothing(client, engine, admin):
    scanned(client, engine, admin, SITE, None)
    assert sighting(engine) is None


def test_apps_count_only_on_confirmed_threats(client, engine, admin):
    name = "sahte-banka.com.tr"
    scanned(client, engine, admin, name, [APP])
    assert sighting(engine) is None                                            # plenty of sites hand out apps
    with Session(engine) as s, s.begin():
        record_threats(s, s.scalar(select(Domain).where(Domain.normalized_domain == name)), ["phishing"])
    again(engine, name, [APP], NOW)
    with Session(engine) as s:
        assert mobile.mobile_rows(s) == [{"domain": name, "danger": "fake-app", "family": None,
                                          "first_seen": NOW.date().isoformat(), "last_seen": NOW.date().isoformat()}]
    client.post("/api/v1/admin/threats/withdraw", headers=admin, json={"domain": name, "reason": "test: not a threat"})
    with Session(engine) as s:
        assert mobile.mobile_rows(s) == []


def test_the_list_is_built_only_when_switched_on(client, engine, admin):
    r = client.post("/api/v1/admin/mobile/attackers", headers=admin, json={"domain": "Kit.example.net", "family": "DarkSword"})
    assert r.status_code == 201, r.text
    store = MemoryStore()
    with Session(engine) as s, s.begin():
        assert not any(f.feed.startswith("mobile") for f in build(s, store, default_taxonomy()))
        files = {f.feed: f.object_key for f in build(s, store, default_taxonomy(), mobile=True)}
        assert set(files) == {f"mobile-threats.{e}" for e in ("txt", "hosts", "rpz", "adblock", "csv")}
        text = store.get(files["mobile-threats.csv"]).decode()
        assert "kit.example.net,exploit-delivery,DarkSword," in text and "CC0-1.0" in text
        assert threat_members(s)["malware"] == ["kit.example.net"]             # an ordinary malware record too
        assert s.scalar(select(AuditLog.after).where(AuditLog.action == "mobile.attacker"))["family"] == "DarkSword"
    assert client.post("/api/v1/admin/mobile/attackers", headers=admin, json={"domain": "not a name"}).status_code == 422


@pytest.fixture
def spreading(client, engine, admin):
    """Five sites measured for a month; four of them began to load kit-cdn.example.net this week, all have always
    loaded old.example.org, and new-site.com.tr was first measured this week."""
    with Session(engine) as s, s.begin():
        src = s.scalar(select(DataSource.id).where(DataSource.slug == "manual"))
        names = [*(f"yer-{i}.com.tr" for i in "abcde"), "new-site.com.tr", *(f"bahis{i}.com" for i in range(9))]
        for i, name in enumerate(names):
            d = Domain(domain=name, normalized_domain=name, registrable_domain=name, public_suffix="com.tr", source_id=src)
            s.add(d)
            s.flush()
            start = NOW - timedelta(days=30 if i < 5 or "bahis" in name else 2)
            seen = [("old.example.org", start, ["script"]), ("img.example.com", NOW - timedelta(days=2), ["image"])]
            if "bahis" in name:                       # mirrors of one brand, one CDN: not "unrelated sites"
                seen.append(("s.bahis-cdn.net", NOW - timedelta(days=3), ["script"]))
            elif i != 4:
                seen.append(("a.kit-cdn.net", max(start, NOW - timedelta(days=2 + i)), ["script"]))
            for host, first, kinds in seen:
                s.add(ThirdPartyHost(domain_id=d.id, host=host, registrable=host.split(".", 1)[1], kinds=kinds,
                                     first_seen=first, last_seen=NOW))


def test_names_that_spread_wait_only_with_something_against_them(spreading, client, engine, admin):
    with Session(engine) as s, s.begin():
        assert mobile.find_spreading(s, now=NOW) == 0
        rows = s.scalars(select(SpreadingHost)).all()
        # not the old name, not the images, and new-site.com.tr did not "begin" to load anything
        assert [(r.registrable, r.gained, r.sites) for r in rows] == [("kit-cdn.net", 4, 5)]
        assert mobile.waiting(s) == 0
        s.add(ThreatFeedEntry(source_id=s.scalar(select(DataSource.id).where(DataSource.slug == "manual")),
                              host="x.kit-cdn.net", relevance=0))
    with Session(engine) as s, s.begin():
        assert mobile.find_spreading(s, now=NOW) == 1 and mobile.waiting(s) == 1
    host = page(client, admin)["spreading"][0]
    assert host["corroborated"].startswith("list:") and len(host["examples"]) == 4

    r = client.post(f"/api/v1/admin/mobile/spreading/{host['id']}", headers=admin, json={"status": "attacker"})
    assert r.status_code == 200, r.text
    assert [x["domain"] for x in page(client, admin)["listed"]] == ["kit-cdn.net"]
    assert client.post(f"/api/v1/admin/mobile/spreading/{host['id']}", headers=admin,
                       json={"status": "harmless"}).status_code == 409


def test_an_uninteresting_name_leaves_when_it_stops_spreading(spreading, engine):
    with Session(engine) as s, s.begin():
        mobile.find_spreading(s, now=NOW)
        s.execute(update(ThirdPartyHost).values(first_seen=NOW - timedelta(days=60)))
        mobile.find_spreading(s, now=NOW)
        assert s.scalars(select(SpreadingHost)).all() == []


def test_the_public_api_has_none_of_it(client):
    assert client.get("/api/v1/admin/mobile").status_code == 401
