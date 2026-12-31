"""``blocked_by`` in the answer about a site: the ready-made lists that hold it, checked against the files themselves."""
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from classification.engine import apply_categories, record_threats
from classification.taxonomy import default_taxonomy
from common.config import get_settings
from database.models import AdtechHost, AssignmentOrigin, ClassificationStatus, Domain
from feeds.builder import Meta, render

PUBLISHED, OPEN = ClassificationStatus.CLASSIFIED, ClassificationStatus.NEEDS_REVIEW
SITES = {
    "haber.example.com": ("news", PUBLISHED), "bahis-ornek.net": ("illegal-gambling", PUBLISHED),
    "film-ornek.net": ("piracy", PUBLISHED), "kararsiz-ornek.net": ("adult-content", OPEN),
    "sahte-ornek.net": ("banking", PUBLISHED), "www.sahte-ornek.net": ("banking", PUBLISHED),
    "adnet-ornek.com.tr": ("business", PUBLISHED), "px.adnet-ornek.com.tr": ("business", PUBLISHED),
}


@pytest.fixture
def sites(engine, clean, client, admin):
    client.post("/api/v1/admin/domains", headers=admin, json={"domains": list(SITES), "scan": "none"})
    with Session(engine) as s, s.begin():
        for name, (category, status) in SITES.items():
            d = s.scalar(select(Domain).where(Domain.normalized_domain == name))
            apply_categories(s, d, primary=category, secondary=[], confidence=0.95, origin=AssignmentOrigin.AI,
                             taxonomy=default_taxonomy(), status=status)
        record_threats(s, s.scalar(select(Domain).where(Domain.normalized_domain == "sahte-ornek.net")), ["phishing"])
        s.add(AdtechHost(name="adnet-ornek.com.tr", registrable="adnet-ornek.com.tr", scope="registrable", kind="ads",
                         status="listed"))


def test_it_says_what_the_files_say(sites, engine, client, monkeypatch):
    monkeypatch.setattr(get_settings(), "adtech_lists", True)
    with Session(engine) as s:
        meta = Meta(version="1", generated_at=datetime.now(UTC), taxonomy_version="1")
        files = render(s, default_taxonomy(), meta, adtech=True)
    rules = {f.name.removesuffix(".adblock"): {ln[2:-1] for ln in f.body.decode().splitlines() if ln.startswith("||")}
             for f in files if f.name.startswith("profile-") and f.name.endswith(".adblock")}
    assert set(rules) == {"profile-security", "profile-family", "profile-business", "profile-dns"}
    said = {}
    for name in SITES:
        said[name] = client.get(f"/api/v1/domain/{name}").json()["blocked_by"]
        parents = {".".join(name.split(".")[i:]) for i in range(name.count("."))}
        assert set(said[name]) == {feed for feed, names in rules.items() if parents & names}, name
    assert said["haber.example.com"] == [] == said["kararsiz-ornek.net"]
    assert said["bahis-ornek.net"] == ["profile-family", "profile-business"] and said["film-ornek.net"] == ["profile-business"]
    assert set(said["www.sahte-ornek.net"]) == set(rules)  # a listed name covers what is under it
    assert said["px.adnet-ornek.com.tr"] == ["profile-dns"]


def test_unpublished_ad_lists_are_not_named(sites, client):
    assert client.get("/api/v1/domain/adnet-ornek.com.tr").json()["blocked_by"] == []
