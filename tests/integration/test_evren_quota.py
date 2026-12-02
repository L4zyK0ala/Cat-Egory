"""EVREN's daily token limit: the classify path stops asking, and the held-back scans are queued after the reset."""
from datetime import UTC, datetime, timedelta

import fakeredis
from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_providers.base import ProviderError
from backend.app import classify_tasks
from backend.app.classify_tasks import queue_quota_deferred, quota_deferred_scans
from common.config import Settings
from database.models import AIPrediction, Domain, ValidationStatus
from tests.integration.test_classification import Scripted, make_scan, run

S = Settings(_env_file=None)


class OverQuota(Scripted):
    def _complete(self, system, user, image, data):
        self.calls += 1
        raise ProviderError("quota", "Günlük token limitiniz aşıldı (tüm API anahtarlarınızın toplamı).", 429)


def stored_error(engine, scan_id, error):
    """A prediction row as an older build left it (before the quota kind existed)."""
    with Session(engine) as s, s.begin():
        d = s.scalar(select(Domain.id).join(AIPrediction, AIPrediction.domain_id == Domain.id, isouter=True)
                     .where(Domain.id == select(classify_tasks.ScanResult.domain_id)
                            .where(classify_tasks.ScanResult.id == scan_id).scalar_subquery()))
        s.add(AIPrediction(domain_id=d, scan_result_id=scan_id, provider="evren", model="m", prompt_version="1",
                           taxonomy_version="1", validation_status=ValidationStatus.PROVIDER_ERROR,
                           validation_errors=[error]))


def test_scans_held_back_by_the_daily_limit_are_found_once_nothing_newer_happened(engine, clean):
    held = make_scan(engine, "held.example.com")
    out = run(engine, held, OverQuota())
    assert out.action == "retry" and out.reason.startswith("quota:")

    legacy = make_scan(engine, "legacy.example.com")
    stored_error(engine, legacy, "rate: Günlük token limitiniz aşıldı (tüm API anahtarlarınızın toplamı).")
    busy = make_scan(engine, "busy.example.com")  # the concurrency limit: the task's own retries handle it
    stored_error(engine, busy, "rate: Model şu an yoğun; hesabınız bu modelde en fazla 1 eşzamanlı istek açabilir.")
    answered = make_scan(engine, "answered.example.com")  # refused, then answered later
    run(engine, answered, OverQuota())
    run(engine, answered, Scripted())
    rescanned = make_scan(engine, "rescanned.example.com")  # refused, then scanned again: that scan goes its own way
    run(engine, rescanned, OverQuota())
    make_scan(engine, "rescanned.example.com")
    old = make_scan(engine, "old.example.com")
    run(engine, old, OverQuota())
    with Session(engine) as s, s.begin():
        s.execute(AIPrediction.__table__.update().where(AIPrediction.scan_result_id == old)
                  .values(created_at=datetime.now(UTC) - timedelta(days=8)))

    with Session(engine) as s:
        assert sorted(quota_deferred_scans(s)) == sorted([held, legacy])


def test_the_held_back_scans_are_queued_once_and_not_during_the_pause(engine, clean, monkeypatch, quota_gate):
    held = make_scan(engine, "held.example.com")
    run(engine, held, OverQuota())
    sent = []
    monkeypatch.setattr(classify_tasks.classify, "delay", lambda scan_id: sent.append(scan_id))
    fake = fakeredis.FakeRedis()
    monkeypatch.setattr(classify_tasks.redis.Redis, "from_url", lambda *a, **kw: fake)

    quota_gate.pause(datetime.now(UTC) + timedelta(hours=2))
    with Session(engine) as s:
        assert queue_quota_deferred(s, S) == 0 and sent == []  # still refused: wait for the reset
    quota_gate.until = None
    with Session(engine) as s:
        assert queue_quota_deferred(s, S, dry_run=True) == 1 and sent == []
        assert queue_quota_deferred(s, S) == 1 and sent == [held]
        assert queue_quota_deferred(s, S) == 0 and sent == [held]  # already queued today


def test_an_unknown_prediction_error_is_not_a_quota_one(engine, clean):
    scan = make_scan(engine)
    out = run(engine, scan, Scripted(fail=True))
    assert out.action == "retry" and not out.reason.startswith("quota")
    with Session(engine) as s:
        assert quota_deferred_scans(s) == []
