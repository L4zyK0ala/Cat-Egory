"""The dashboard's day follows Türkiye time; stored times stay UTC."""
from datetime import UTC, datetime, timedelta

from sqlalchemy import update
from sqlalchemy.orm import Session

from backend.app.scan_tasks import store_result
from common.timeutil import local_midnight
from database.models import ScanJob
from tests.integration.test_scan_pipeline import S, add, run_precheck, success_result


def test_a_scan_just_after_midnight_counts_for_the_new_turkish_day(client, engine, admin):
    add(client, admin, "ok.com")
    _, job_id = run_precheck(engine, "ok.com")
    with Session(engine) as s, s.begin():
        store_result(s, success_result(job_id), job_id, S)
    midnight = local_midnight(datetime.now(UTC), 3)
    with Session(engine) as s, s.begin():  # 00:01 in Türkiye is still yesterday in UTC
        s.execute(update(ScanJob).values(finished_at=midnight + timedelta(minutes=1)))
    stats = client.get("/api/v1/stats").json()
    assert midnight.date().isoformat() in stats["daily_scans"]
    assert stats["domains_scanned_today"] == 1


def test_the_daily_categorized_count_is_the_first_category_per_turkish_day(client, engine, admin):
    from sqlalchemy import select

    from classification.engine import apply_categories
    from classification.taxonomy import default_taxonomy
    from database.models import AssignmentOrigin, ClassificationStatus, Domain, DomainCategory

    for name in ("one.com", "two.com"):
        add(client, admin, name)
    midnight = local_midnight(datetime.now(UTC), 3)
    with Session(engine) as s, s.begin():
        one, two = (s.scalar(select(Domain).where(Domain.normalized_domain == n)) for n in ("one.com", "two.com"))
        for d in (one, two):
            apply_categories(s, d, primary="news", secondary=[], confidence=0.9, origin=AssignmentOrigin.AI,
                             taxonomy=default_taxonomy(), status=ClassificationStatus.CLASSIFIED)
        s.flush()
        # two.com was first categorized yesterday (00:30 Türkiye time is still the day before in UTC), and changed
        # category today: it counts for yesterday only
        s.execute(update(DomainCategory).where(DomainCategory.domain_id == two.id)
                  .values(valid_from=midnight - timedelta(minutes=30)))
        apply_categories(s, two, primary="sports", secondary=[], confidence=0.9, origin=AssignmentOrigin.AI,
                         taxonomy=default_taxonomy(), status=ClassificationStatus.CLASSIFIED)
    stats = client.get("/api/v1/stats").json()
    yesterday = (midnight - timedelta(days=1)).date().isoformat()
    assert stats["daily_categorized"] == {midnight.date().isoformat(): 1, yesterday: 1}
