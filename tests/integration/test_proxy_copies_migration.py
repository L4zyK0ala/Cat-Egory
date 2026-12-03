"""Migration 0019: hosts already catalogued behind Microsoft Defender for Cloud Apps' proxy are hidden, their queued
scans cancelled and open reviews closed; the proxy's own domain and other sites are untouched."""
import importlib.util
import uuid
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models import AuditLog, Domain, JobStatus, ReviewStatus, ReviewTask, ScanJob, ScanReason
from tests.integration.test_classification import domain, make_scan

MIGRATION = next(Path("database/migrations/versions").glob("*_0019_retire_proxy_copies.py"))


def _run_migration(engine):
    spec = importlib.util.spec_from_file_location("m0019", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
        module.upgrade()


def _queue_and_review(engine, name):
    d = domain(engine, name)
    with Session(engine) as s, s.begin():
        s.add(ScanJob(id=uuid.uuid4(), domain_id=d.id, reason=ScanReason.DISCOVERY, status=JobStatus.QUEUED))
        s.add(ReviewTask(domain_id=d.id, reason="brand_lookalike", status=ReviewStatus.OPEN))


def test_copies_are_hidden_and_their_work_closed(engine, clean):
    for name in ("ziraatbank.com.tr.mcas.ms", "thy.com.admin-mcas-gov.ms", "mcas.ms", "ziraatbank-giris.com"):
        make_scan(engine, name)
        _queue_and_review(engine, name)
    _run_migration(engine)

    with Session(engine) as s:
        state = {d.normalized_domain: d.is_active for d in s.scalars(select(Domain))}
        jobs = {d: str(st) for d, st in s.execute(select(Domain.normalized_domain, ScanJob.status)
                                                  .join(Domain, Domain.id == ScanJob.domain_id)
                                                  .where(ScanJob.reason == ScanReason.DISCOVERY))}
        tasks = {d: str(st) for d, st in s.execute(select(Domain.normalized_domain, ReviewTask.status)
                                                   .join(Domain, Domain.id == ReviewTask.domain_id))}
        audit = s.scalar(select(AuditLog).where(AuditLog.action == "domains.retire_proxy_copies"))
    assert state == {"ziraatbank.com.tr.mcas.ms": False, "thy.com.admin-mcas-gov.ms": False,
                     "mcas.ms": True, "ziraatbank-giris.com": True}
    assert jobs["ziraatbank.com.tr.mcas.ms"] == "cancelled" and jobs["mcas.ms"] == "queued"
    assert tasks["thy.com.admin-mcas-gov.ms"] == "skipped" and tasks["ziraatbank-giris.com"] == "open"
    assert audit.after == {"domains": 2}
