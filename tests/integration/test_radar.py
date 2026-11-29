"""Public Threat Radar (/api/v1/radar), RSS 2.0 (/api/v1/feeds/threats.rss) and MISP feed."""
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from classification.engine import DETECTOR_SOURCE, REVIEW_SOURCE, apply_categories, record_threats
from classification.taxonomy import default_taxonomy
from database.models import (
    AssignmentOrigin,
    ClassificationStatus,
    DataSource,
    Domain,
    DomainSourceRecord,
    ThreatIntelligence,
    ThreatType,
)


def _seed_radar_data(engine, client, admin):
    now = datetime.now(UTC)
    two_days_ago = now - timedelta(days=2)
    five_days_ago = now - timedelta(days=5)
    client.post(
        "/api/v1/admin/domains",
        headers=admin,
        json={
            "domains": [
                "ziraatbank-giris.com",
                "ptt-kargo-odeme.xyz",
                "expired-scam.net",
                "withdrawn-fp.org",
                "haber.com.tr",
                "private-only.com",
            ],
            "scan": "none",
        },
    )
    with Session(engine) as s, s.begin():
        for name, cat, status in [
            ("ziraatbank-giris.com", "banking", ClassificationStatus.CLASSIFIED),
            ("ptt-kargo-odeme.xyz", "business", ClassificationStatus.CLASSIFIED),
            ("expired-scam.net", "shopping", ClassificationStatus.CLASSIFIED),
            ("withdrawn-fp.org", "business", ClassificationStatus.CLASSIFIED),
            ("haber.com.tr", "news", ClassificationStatus.VERIFIED),
            ("private-only.com", "business", ClassificationStatus.CLASSIFIED),
        ]:
            d = s.scalar(select(Domain).where(Domain.normalized_domain == name))
            apply_categories(
                s, d, primary=cat, secondary=[], confidence=0.95, origin=AssignmentOrigin.AI,
                taxonomy=default_taxonomy(), status=status,
            )

        # Make private-only.com come solely from private file-import so it must never appear publicly
        priv = s.scalar(select(Domain).where(Domain.normalized_domain == "private-only.com"))
        file_src = s.scalar(select(DataSource).where(DataSource.slug == "file-import"))
        s.execute(update(DomainSourceRecord).where(DomainSourceRecord.domain_id == priv.id).values(source_id=file_src.id))
        record_threats(s, priv, ["phishing"], source_slug=REVIEW_SOURCE)

        # Active own threats
        ziraat = s.scalar(select(Domain).where(Domain.normalized_domain == "ziraatbank-giris.com"))
        record_threats(s, ziraat, ["phishing"], source_slug=REVIEW_SOURCE)

        ptt = s.scalar(select(Domain).where(Domain.normalized_domain == "ptt-kargo-odeme.xyz"))
        record_threats(s, ptt, ["scam"], source_slug=DETECTOR_SOURCE)

        # URL-scoped threat on haber.com.tr must never leak into domain-scoped radar/RSS/MISP
        haber = s.scalar(select(Domain).where(Domain.normalized_domain == "haber.com.tr"))
        review_src = s.scalar(select(DataSource).where(DataSource.slug == REVIEW_SOURCE))
        s.add(
            ThreatIntelligence(
                domain_id=haber.id,
                source_id=review_src.id,
                threat_type=ThreatType.PHISHING,
                url_path="/login/fake",
                is_active=True,
                first_seen=two_days_ago,
                last_seen=two_days_ago,
            )
        )

        # Expired own threat (4-day lifetime)
        expired = s.scalar(select(Domain).where(Domain.normalized_domain == "expired-scam.net"))
        record_threats(s, expired, ["scam"], source_slug=REVIEW_SOURCE)
        s.flush()
        s.execute(
            update(ThreatIntelligence)
            .where(ThreatIntelligence.domain_id == expired.id)
            .values(
                is_active=False,
                first_seen=five_days_ago,
                deactivated_at=now - timedelta(days=1),
                raw={"expired_at": now.isoformat()},
            )
        )

        # Withdrawn false positive must never appear
        fp = s.scalar(select(Domain).where(Domain.normalized_domain == "withdrawn-fp.org"))
        record_threats(s, fp, ["phishing"], source_slug=REVIEW_SOURCE)
        s.flush()
        s.execute(
            update(ThreatIntelligence)
            .where(ThreatIntelligence.domain_id == fp.id)
            .values(is_active=False, deactivated_at=now, raw={"withdrawn_at": now.isoformat()})
        )


def test_radar_endpoint_filters_and_aggregates(engine, clean, client, admin):
    _seed_radar_data(engine, client, admin)
    r = client.get("/api/v1/radar", params={"days": 7})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["days"] == 7
    assert len(j["daily_threats"]) == 7
    assert j["summary"]["active_threats"] == 2
    assert j["summary"]["expired_threats"] == 1
    assert j["summary"]["new_threats"] == 3  # ziraat + ptt + expired (no private, no withdrawn, no URL-scoped)
    assert j["summary"]["median_lifetime_days"] == 4.0
    assert j["summary"]["tr_published_domains"] == 1
    assert j["top_categories_tr"] == [{"key": "news", "count": 1}]

    recent_domains = {item["domain"] for item in j["recent_threats"]}
    assert recent_domains == {"ziraatbank-giris.com", "ptt-kargo-odeme.xyz"}
    assert "private-only.com" not in r.text
    assert "withdrawn-fp.org" not in r.text
    assert "/login/fake" not in r.text
    assert all("[.]" in item["defanged"] for item in j["recent_threats"])

    # Invalid window is rejected
    assert client.get("/api/v1/radar", params={"days": 14}).status_code == 422


def test_threats_rss_feed_filtering_and_etag(engine, clean, client, admin):
    _seed_radar_data(engine, client, admin)
    r = client.get("/api/v1/feeds/threats.rss")
    assert r.status_code == 200
    assert "application/rss+xml" in r.headers["content-type"]
    root = ET.fromstring(r.content)
    items = root.findall("./channel/item")
    assert len(items) == 2
    titles = [it.findtext("title") for it in items]
    links = [it.findtext("link") for it in items]
    assert any("ziraatbank-giris[.]com" in t for t in titles)
    assert all("/domain/" in lk for lk in links)
    assert "private-only" not in r.text

    # Conditional 304 ETag
    r304 = client.get("/api/v1/feeds/threats.rss", headers={"If-None-Match": r.headers["etag"]})
    assert r304.status_code == 304

    # Type & brand filters
    r_type = client.get("/api/v1/feeds/threats.rss", params={"type": "phishing"})
    assert len(ET.fromstring(r_type.content).findall("./channel/item")) == 1
    r_brand = client.get("/api/v1/feeds/threats.rss", params={"brand": "ziraat"})
    assert len(ET.fromstring(r_brand.content).findall("./channel/item")) == 1
    assert client.get("/api/v1/feeds/threats.rss", params={"type": "not-a-type"}).status_code == 422


def test_misp_manifest_and_event_endpoints(engine, clean, client, admin):
    _seed_radar_data(engine, client, admin)
    m = client.get("/api/v1/feeds/misp/manifest.json")
    assert m.status_code == 200
    manifest = m.json()
    assert len(manifest) >= 1
    assert client.get("/api/v1/feeds/misp/manifest.json", headers={"If-None-Match": m.headers["etag"]}).status_code == 304

    all_values = set()
    to_ids_by_domain = {}
    for event_uuid in manifest:
        ev = client.get(f"/api/v1/feeds/misp/{event_uuid}.json")
        assert ev.status_code == 200
        body = ev.json()["Event"]
        assert body["uuid"] == event_uuid and body["published"] is True
        for attr in body["Attribute"]:
            assert attr["type"] == "domain"
            all_values.add(attr["value"])
            to_ids_by_domain[attr["value"]] = attr["to_ids"]

    assert all_values == {"ziraatbank-giris.com", "ptt-kargo-odeme.xyz", "expired-scam.net"}
    assert to_ids_by_domain["ziraatbank-giris.com"] is True
    assert to_ids_by_domain["expired-scam.net"] is False

    assert client.get("/api/v1/feeds/misp/not-a-uuid.json").status_code == 404
    assert client.get("/api/v1/feeds/misp/00000000-0000-0000-0000-000000000000.json").status_code == 404
