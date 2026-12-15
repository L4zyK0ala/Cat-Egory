from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from backend import cli
from backend.app.scan_tasks import store_result
from backend.app.third_party import record, summary
from common.config import Settings
from crawler.result import CrawlResult
from database.models import DataSource, Domain, DomainSourceRecord, SourceLicense, ThirdPartyHost
from tests.integration.test_scan_pipeline import ZONE, S, add, run_precheck, success_result

ADS = {"ok.com": ["document"], "img.ok.com": ["image"], "ads.adnet.com.tr": ["script"],
       "pixel.track.example": ["image"], "cdn.jsdelivr.net": ["script"]}
SITES = ZONE | {"haber.com.tr": {"A": ["93.184.215.30"]}, "world.com": {"A": ["93.184.215.31"]}}


def scanned(client, engine, admin, name, hosts, settings=S):
    add(client, admin, name)
    _, job_id = run_precheck(engine, name, SITES)
    result = success_result(job_id, domain=name)
    result.requested_url, result.final_url = f"https://{name}/", f"https://{name}/"
    result.redirect_chain = [{"url": f"https://{name}/", "status": 200}]
    result.request_hosts = hosts
    with Session(engine) as s, s.begin():
        assert store_result(s, result, job_id, settings) == "succeeded"


def test_a_scan_records_outside_hosts_only(client, engine, admin):
    scanned(client, engine, admin, "ok.com", ADS)
    with Session(engine) as s:
        rows = {r.host: (r.registrable, r.kinds) for r in s.scalars(select(ThirdPartyHost))}
    assert rows == {"ads.adnet.com.tr": ("adnet.com.tr", ["script"]), "cdn.jsdelivr.net": ("jsdelivr.net", ["script"])}


def test_switched_off_records_nothing(client, engine, admin):
    scanned(client, engine, admin, "ok.com", ADS, settings=Settings(_env_file=None, third_party_hosts=False))
    with Session(engine) as s:
        assert s.scalar(select(func.count()).select_from(ThirdPartyHost)) == 0


def test_a_failed_measurement_keeps_the_scan(client, engine, admin, monkeypatch):
    import backend.app.third_party as tp

    def boom(*a, **k):
        raise RuntimeError("measurement broke")

    monkeypatch.setattr(tp, "record", boom)
    scanned(client, engine, admin, "ok.com", ADS)
    with Session(engine) as s:
        assert s.scalar(select(Domain.scan_count).where(Domain.normalized_domain == "ok.com")) == 1


def test_rescans_update_and_old_hosts_expire(client, engine, admin):
    scanned(client, engine, admin, "ok.com", ADS)
    now = datetime.now(UTC)
    with Session(engine) as s, s.begin():
        site = s.scalar(select(Domain).where(Domain.normalized_domain == "ok.com"))
        later = CrawlResult(job_id="j", domain="ok.com", requested_url="https://ok.com/", final_url="https://ok.com/",
                            request_hosts={"ads.adnet.com.tr": ["image", "script"]})
        assert record(s, site, later, now=now + timedelta(days=100), keep_days=90) == 1
    with Session(engine) as s:
        rows = {r.host: r.kinds for r in s.scalars(select(ThirdPartyHost))}
    assert rows == {"ads.adnet.com.tr": ["image", "script"]}  # jsdelivr was not seen for 100 days


def test_summary_counts_sites_and_turkish_sites(client, engine, admin, monkeypatch):
    import backend.app.third_party as tp

    monkeypatch.setattr(tp, "TURKISH_SOURCE", "test-crux-tr")  # the real source is imported, not seeded
    scanned(client, engine, admin, "ok.com", ADS)
    scanned(client, engine, admin, "haber.com.tr", {"a.adnet.com.tr": ["script"], "b.adnet.com.tr": ["image"]})
    scanned(client, engine, admin, "world.com", {"ads.adnet.com.tr": ["iframe"]})
    with Session(engine) as s, s.begin():  # world.com is opened in Türkiye (CrUX TR)
        lic = s.scalar(select(SourceLicense).limit(1))
        src = DataSource(slug="test-crux-tr", name="CrUX TR", kind="dataset", license_id=lic.id, enabled=True)
        s.add(src)
        s.flush()
        world = s.scalar(select(Domain.id).where(Domain.normalized_domain == "world.com"))
        s.add(DomainSourceRecord(domain_id=world, source_id=src.id, source_rank=1))
    now = datetime.now(UTC)
    with Session(engine) as s:
        totals, rows = summary(s, now=now, min_sites=1)
        assert totals == {"sites": 3, "turkish_sites": 2, "names": 2}
        top = rows[0]
        assert (top.registrable, top.sites, top.turkish_sites, top.hosts) == ("adnet.com.tr", 3, 2, 3)
        assert top.kinds == ["iframe", "image", "script"] and top.examples[0] == "a.adnet.com.tr"
        assert [r.registrable for r in summary(s, now=now, min_sites=2)[1]] == ["adnet.com.tr"]
        totals, rows = summary(s, now=now, min_sites=1, turkish_only=True)
        assert totals["sites"] == 2 and [r.registrable for r in rows] == ["adnet.com.tr"]
        assert summary(s, now=now + timedelta(days=31), min_sites=1)[1] == []


def test_cli_prints_the_table(client, engine, admin, monkeypatch, capsys):
    scanned(client, engine, admin, "ok.com", ADS)
    monkeypatch.setattr(cli, "session_factory", lambda: sessionmaker(bind=engine))
    assert cli.main(["third-party-hosts", "--min-sites", "1"]) == 0
    out = capsys.readouterr().out
    assert "1 sites measured" in out and "adnet.com.tr" in out and "ok.com " not in out
    assert cli.main(["third-party-hosts", "--min-sites", "1", "--tsv"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("name\tsites") and any(line.startswith("adnet.com.tr\t1\t0\t1\t") for line in lines)


def test_admin_tab_api(client, engine, admin, make_key, monkeypatch):
    scanned(client, engine, admin, "ok.com", ADS)
    scanned(client, engine, admin, "haber.com.tr", {"a.adnet.com.tr": ["script"]})
    body = client.get("/api/v1/admin/trends/outside-hosts?min_sites=1", headers=admin).json()
    assert (body["sites"], body["turkish_sites"], body["names"], body["turkish_only"]) == (2, 1, 2, False)
    assert body["rows"][0] == {"name": "adnet.com.tr", "sites": 2, "turkish_sites": 1, "hosts": 2,
                               "kinds": ["script"], "examples": ["a.adnet.com.tr", "ads.adnet.com.tr"]}
    only_tr = client.get("/api/v1/admin/trends/outside-hosts?min_sites=1&turkish=true", headers=admin).json()
    assert only_tr["sites"] == 1 and [r["name"] for r in only_tr["rows"]] == ["adnet.com.tr"]
    assert client.get("/api/v1/admin/trends/outside-hosts", headers=admin).json()["rows"] == []  # default >= 3 sites
    assert client.get("/api/v1/admin/trends/outside-hosts?days=91", headers=admin).status_code == 422

    contributor, _ = make_key("contributor")
    assert client.get("/api/v1/admin/trends/outside-hosts", headers=contributor).status_code == 403
    assert client.get("/api/v1/admin/trends/outside-hosts").status_code == 401


def test_the_public_api_has_no_outside_hosts(engine, fake_redis, clean, monkeypatch):
    from fastapi.testclient import TestClient

    from common.config import get_settings
    from tests.integration.test_hardening import build

    monkeypatch.setattr(get_settings(), "admin_routes", False)
    assert TestClient(build(engine, fake_redis)).get("/api/v1/admin/trends/outside-hosts").status_code == 404
