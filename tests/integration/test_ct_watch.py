from datetime import UTC, datetime

import fakeredis
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from classification.engine import apply_categories
from classification.taxonomy import default_taxonomy
from common.config import Settings
from database.models import AssignmentOrigin, ClassificationStatus, Domain, DomainSourceRecord, ScanJob
from integrations.brand_watch import default_watchlist
from integrations.ct_watch import (
    MIRROR_PRIORITY,
    PRIORITY,
    admit,
    handle,
    scan_mirrors,
    store_mirrors,
)
from integrations.mirror_watch import load_mirror_index
from tests.integration.test_classification import Scripted, make_scan, reviews, run

S = Settings(_env_file=None, ct_watch_max_per_hour=2)


def test_admit_dedupes_and_caps_per_hour():
    r = fakeredis.FakeRedis()
    now = datetime(2026, 11, 9, 10, tzinfo=UTC)
    assert admit(r, "a.example.com", S, now) and not admit(r, "a.example.com", S, now)  # once per 30 days
    assert admit(r, "b.example.com", S, now)
    assert not admit(r, "c.example.com", S, now)                    # third in this hour
    assert admit(r, "c.example.com", S, now.replace(hour=11))       # dropped names may come back later


def test_stream_names_become_scans_and_always_get_a_person(engine, clean):
    names = ["garantibbva-giris.com", "wikipedia.org", "garantibbva.com.tr", "*.ptt-odeme.net", "ptt-odeme.net"]
    queued = handle(names, default_watchlist(), fakeredis.FakeRedis(), S, sessionmaker(bind=engine))
    assert queued == 2
    with Session(engine) as s:
        jobs = {s.get(Domain, j.domain_id).normalized_domain: (str(j.reason), j.priority) for j in s.scalars(select(ScanJob))}
        labels = dict(s.execute(select(Domain.normalized_domain, DomainSourceRecord.source_category)
                                .join(DomainSourceRecord, DomainSourceRecord.domain_id == Domain.id)).all())
    assert jobs == {"garantibbva-giris.com": ("discovery", PRIORITY), "ptt-odeme.net": ("discovery", PRIORITY)}
    assert labels["garantibbva-giris.com"] == "look-alike: Garanti BBVA (bank)"

    # the model is very sure it is a bank: it still goes to a person, nothing is published
    out = run(engine, make_scan(engine, "garantibbva-giris.com"), Scripted(primary_category="banking", confidence=0.99))
    assert (out.action, out.reason) == ("review", "brand_lookalike")
    assert ("brand_lookalike", "open") in reviews(engine)


def test_numbered_mirror_watch_queues_at_routine_priority_and_uses_normal_ai(engine, clean, client, admin):
    client.post("/api/v1/admin/domains", headers=admin, json={"domains": ["betnano741.com"], "scan": "none"})
    with Session(engine) as s, s.begin():
        d = s.scalar(select(Domain).where(Domain.normalized_domain == "betnano741.com"))
        apply_categories(
            s, d, primary="illegal-gambling", secondary=[], confidence=0.95, origin=AssignmentOrigin.AI,
            taxonomy=default_taxonomy(), status=ClassificationStatus.CLASSIFIED,
        )

    with Session(engine) as s:
        mirrors = load_mirror_index(s)
    assert "betnano" in mirrors.stems

    hits = scan_mirrors(["www.betnano742.com", "betnano741.com"], mirrors)
    assert [h[0] for h in hits] == ["betnano742.com"]
    queued = store_mirrors(hits, fakeredis.FakeRedis(), Settings(_env_file=None, ct_mirror_max_per_hour=5),
                           sessionmaker(bind=engine))
    assert queued == 1

    with Session(engine) as s:
        job = s.scalar(
            select(ScanJob).join(Domain, Domain.id == ScanJob.domain_id)
            .where(Domain.normalized_domain == "betnano742.com")
        )
        assert job is not None and job.priority == MIRROR_PRIORITY

    # Unlike ct-brand-watch, ct-mirror-watch lets confident (>=0.90) AI publish illegal-gambling without blocking review
    out = run(engine, make_scan(engine, "betnano742.com"), Scripted(primary_category="illegal-gambling", confidence=0.95))
    assert out.action == "publish"

