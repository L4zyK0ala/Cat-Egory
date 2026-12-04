"""Taking back a review decision: the reviewer pressed the wrong key.

A decision records what it changed (``Change``, kept in its ``review.decide`` audit row under ``after["undo"]``):
the category rows it closed and opened, the domain's fields before and after, the threat records it added and the
ones whose state it changed (re-flagged or withdrawn), and the evidence it marked verified. ``undo`` puts all of it
back and opens the task again, but only while nothing else touched the domain since: the same rows are current,
the domain's fields and those threat records are as the decision left them, and no other review of the domain was
opened or decided. It is for the person who decided, within ``UNDO_HOURS``.

Added category and threat rows are deleted, not closed: the decision was a mistake, and a reviewer's threat record
that still exists counts as a person's verdict (the detector's measurement, threats/detector.py ``tally``).
Decisions made before this module existed carry no record and cannot be taken back.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from classification.engine import current_assignments
from database.models import (
    AuditLog,
    ClassificationStatus,
    Domain,
    DomainCategory,
    Evidence,
    ReviewStatus,
    ReviewTask,
    ThreatIntelligence,
)

UNDO_HOURS = 24


def _domain_fields(domain: Domain) -> dict[str, Any]:
    return {"primary": domain.primary_category_id, "secondary": list(domain.secondary_categories or []),
            "confidence": None if domain.confidence is None else str(domain.confidence),
            "status": str(domain.classification_status)}


def _threat_state(row: ThreatIntelligence) -> dict[str, Any]:
    return {"is_active": row.is_active, "last_seen": row.last_seen.isoformat() if row.last_seen else None,
            "deactivated_at": row.deactivated_at.isoformat() if row.deactivated_at else None, "raw": row.raw}


def _threats(session: Session, domain_id: int) -> dict[int, ThreatIntelligence]:
    return {r.id: r for r in session.scalars(select(ThreatIntelligence).where(ThreatIntelligence.domain_id == domain_id))}


@dataclass
class Change:
    """The domain as it was before a decision; ``finish`` adds what the decision changed."""
    domain_id: int
    rows: set[int]
    fields: dict[str, Any]
    threats: dict[int, dict[str, Any]]
    unverified: list[int] = field(default_factory=list)

    @classmethod
    def start(cls, session: Session, domain: Domain, prediction_id: int | None) -> Change:
        unverified = [] if prediction_id is None else list(session.scalars(select(Evidence.id).where(
            Evidence.ai_prediction_id == prediction_id, Evidence.verified.is_not(True))))
        return cls(domain.id, {r.id for r in current_assignments(session, domain.id)}, _domain_fields(domain),
                   {i: _threat_state(r) for i, r in _threats(session, domain.id).items()}, unverified)

    def finish(self, session: Session, domain: Domain, prediction_id: int | None) -> dict[str, Any]:
        session.flush()
        rows = {r.id for r in current_assignments(session, domain.id)}
        now = _threats(session, domain.id)
        changed = {i: s for i, s in self.threats.items() if i in now and _threat_state(now[i]) != s}
        verified = [] if prediction_id is None else [i for i in self.unverified if session.scalar(
            select(Evidence.verified).where(Evidence.id == i))]
        return {
            "closed": sorted(self.rows - rows), "opened": sorted(rows - self.rows), "rows_after": sorted(rows),
            "fields_before": self.fields, "fields_after": _domain_fields(domain),
            "threats_added": sorted(set(now) - set(self.threats)),
            "threats_changed": {str(i): s for i, s in changed.items()},
            "threats_after": {str(i): now[i].is_active for i in [*changed, *(set(now) - set(self.threats))]},
            "evidence_verified": verified,
        }


class UndoRefused(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def _record(session: Session, task: ReviewTask) -> AuditLog | None:
    return session.scalar(select(AuditLog).where(AuditLog.action == "review.decide",
                                                 AuditLog.after["task_id"].as_integer() == task.id)
                          .order_by(AuditLog.id.desc()).limit(1))


def _when(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def undo(session: Session, task: ReviewTask, *, user_id: int | None, now: datetime | None = None) -> dict[str, Any]:
    """Put back what the decision on ``task`` changed and open the task again. Raises ``UndoRefused``."""
    now = now or datetime.now(UTC)
    if task.status != ReviewStatus.DONE or task.decided_at is None:
        raise UndoRefused("not_decided", "only a decided review can be taken back")
    if task.decided_by_id != user_id:
        raise UndoRefused("not_yours", "only the person who decided can take the decision back")
    if task.decided_at < now - timedelta(hours=UNDO_HOURS):
        raise UndoRefused("too_old", f"decisions can be taken back for {UNDO_HOURS} hours")
    row = _record(session, task)
    change = (row.after or {}).get("undo") if row else None
    if not change:
        raise UndoRefused("no_record", "this decision was made before decisions could be taken back")
    domain = session.get(Domain, task.domain_id, with_for_update=True)

    # nothing else may have touched the domain since
    later = session.scalar(select(ReviewTask.id).where(
        ReviewTask.domain_id == domain.id, ReviewTask.id != task.id,
        (ReviewTask.status == ReviewStatus.OPEN) | (ReviewTask.decided_at > task.decided_at)).limit(1))
    rows = {r.id for r in current_assignments(session, domain.id)}
    threats = _threats(session, domain.id)
    if (later is not None or rows != set(change["rows_after"]) or _domain_fields(domain) != change["fields_after"]
            or any(int(i) not in threats or threats[int(i)].is_active != active
                   for i, active in change["threats_after"].items())):
        raise UndoRefused("changed_since", "the domain changed after this decision; correct it with a new decision")

    if change["opened"]:
        session.execute(delete(DomainCategory).where(DomainCategory.id.in_(change["opened"])))
        session.flush()  # the opened rows must leave the partial unique indexes before the closed ones come back
    if change["closed"]:
        session.execute(update(DomainCategory).where(DomainCategory.id.in_(change["closed"])).values(valid_to=None))
    before = change["fields_before"]
    domain.primary_category_id, domain.secondary_categories = before["primary"], before["secondary"]
    domain.confidence = None if before["confidence"] is None else Decimal(before["confidence"])
    domain.classification_status = ClassificationStatus(before["status"])
    domain.updated_at = now
    if change["threats_added"]:
        session.execute(delete(ThreatIntelligence).where(ThreatIntelligence.id.in_(change["threats_added"])))
    for i, s in change["threats_changed"].items():
        t = threats[int(i)]
        t.is_active, t.last_seen, t.deactivated_at, t.raw = (s["is_active"], _when(s["last_seen"]),
                                                             _when(s["deactivated_at"]), s["raw"])
    if change["evidence_verified"]:
        session.execute(update(Evidence).where(Evidence.id.in_(change["evidence_verified"])).values(verified=False))
    task.status, task.decided_by_id, task.decided_at = ReviewStatus.OPEN, None, None
    task.decision_primary_id, task.decision_secondary_ids, task.decision_note = None, [], None
    return {"categories": len(change["opened"]) + len(change["closed"]),
            "threats": len(change["threats_added"]) + len(change["threats_changed"])}
