"""Dangers to phones on the admin instance (threats/mobile.py): sites that were broken into, outside names that spread
suddenly, and what is on the mobile threat list. Nothing here writes to anybody; a person sends the notice."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from common.config import get_settings
from common.domains import DomainError
from database.models import Domain, MobileSighting, SpreadingHost
from database.session import get_session
from threats import mobile, mobile_traces

from .. import audit
from ..deps import Principal, rate_limit, require
from ..errors import ApiError
from .reviews import guard_protected

router = APIRouter(prefix="/api/v1/admin/mobile", tags=["threats"], dependencies=[Depends(rate_limit("write"))])


class TraceOut(BaseModel):
    trace: str
    family: str | None
    detail: str | None
    source: str | None  # where the trace was published


class SiteOut(BaseModel):
    domain: str
    status: Literal["open", "notified", "false_alarm"]
    traces: list[TraceOut]
    first_seen: datetime
    last_seen: datetime
    gone_at: datetime | None  # when the last trace was gone
    notice: str


class SpreadingOut(BaseModel):
    id: int
    name: str
    gained: int
    sites: int
    examples: list[str]
    corroborated: str | None
    status: Literal["open", "attacker", "harmless"]
    first_seen: datetime


class ListedOut(BaseModel):
    domain: str
    danger: Literal["fake-app", "exploit-delivery"]
    family: str | None
    first_seen: str
    last_seen: str


class MobileOut(BaseModel):
    published: bool        # the list is switched on (CATEGORY_MOBILE_THREATS_LIST)
    traces_known: int
    counts: dict[str, int]  # waiting, live, cleaned, spreading, listed
    sites: list[SiteOut]
    spreading: list[SpreadingOut]
    listed: list[ListedOut]


class SiteIn(BaseModel):
    domain: str = Field(max_length=253)
    status: Literal["open", "notified", "false_alarm"]


class SpreadingIn(BaseModel):
    status: Literal["open", "attacker", "harmless"]
    confirm_protected: bool = False


class AttackerIn(BaseModel):
    domain: str = Field(max_length=253)
    family: str | None = Field(default=None, max_length=40)
    confirm_protected: bool = False


def _sources() -> dict[str, str | None]:
    try:
        return {t.id: t.source for t in mobile_traces.default_traces()}
    except (ValueError, KeyError):  # a broken trace file must not take the page down
        return {}


def _site(name: str, rows: list[MobileSighting], sources: dict[str, str | None]) -> SiteOut:
    live = [r for r in rows if r.gone_at is None]
    statuses = {r.status for r in live or rows}
    status = "open" if "open" in statuses else "notified" if "notified" in statuses else "false_alarm"
    seen = max(r.last_seen for r in rows)
    details = [r.detail or r.mark for r in live or rows]
    return SiteOut(domain=name, status=status, first_seen=min(r.first_seen for r in rows), last_seen=seen,
                   gone_at=None if live else max(r.gone_at for r in rows if r.gone_at),
                   traces=[TraceOut(trace=r.mark, family=r.family, detail=r.detail, source=sources.get(r.mark)) for r in rows],
                   notice=mobile.notice(name, details, seen, page=get_settings().public_site_url.rstrip("/")))


@router.get("", response_model=MobileOut, summary="Dangers to phones: broken-into sites, spreading names, the list")
def overview(limit: int = Query(200, ge=1, le=1000), _: Principal = Depends(require("reviews:write")),
             session: Session = Depends(get_session)) -> MobileOut:
    by_site: dict[str, list[MobileSighting]] = {}
    for row, name in session.execute(
            select(MobileSighting, Domain.normalized_domain).join(Domain, Domain.id == MobileSighting.domain_id)
            .where(MobileSighting.kind == "trace").order_by(MobileSighting.last_seen.desc(), MobileSighting.id)
            .limit(limit * 5)):
        by_site.setdefault(name, []).append(row)
    sources = _sources()
    order = {"open": 0, "notified": 1, "false_alarm": 2}
    sites = sorted((_site(n, rows, sources) for n, rows in by_site.items()),
                   key=lambda s: (s.gone_at is not None, order[s.status], s.domain))
    spreading = session.scalars(select(SpreadingHost).order_by(
        SpreadingHost.status != "open", SpreadingHost.corroborated.is_(None), SpreadingHost.gained.desc(),
        SpreadingHost.registrable).limit(limit)).all()
    listed = mobile.mobile_rows(session)
    real = [s for s in sites if s.status != "false_alarm"]
    counts = {"waiting": mobile.waiting(session), "live": sum(s.gone_at is None for s in real),
              "cleaned": sum(s.gone_at is not None for s in real), "listed": len(listed),
              "spreading": session.scalar(select(func.count(SpreadingHost.id)).where(SpreadingHost.status == "open")) or 0}
    return MobileOut(
        published=get_settings().mobile_threats_list, traces_known=len(sources), counts=counts, sites=sites[:limit],
        spreading=[SpreadingOut(id=h.id, name=h.registrable, gained=h.gained, sites=h.sites, examples=h.examples,
                                corroborated=h.corroborated, status=h.status, first_seen=h.first_seen) for h in spreading],
        listed=[ListedOut(**r) for r in listed[:limit]])


@router.post("/sites", summary="The owner was told, or it is a false alarm")
def decide_site(body: SiteIn, request: Request, principal: Principal = Depends(require("reviews:write")),
                session: Session = Depends(get_session)) -> dict:
    rows = session.scalars(select(MobileSighting).join(Domain, Domain.id == MobileSighting.domain_id).where(
        Domain.normalized_domain == body.domain, MobileSighting.kind == "trace").with_for_update(of=MobileSighting)).all()
    if not rows:
        raise ApiError(404, "not_found", "no kit trace is recorded for this site")
    before = sorted({r.status for r in rows})
    for r in rows:
        r.status, r.decided_at, r.decided_by_id = body.status, datetime.now(UTC), principal.user_id
    audit.record(session, action="mobile.site", target_type="domain", target_id=body.domain, before={"status": before},
                 after={"status": body.status, "traces": [r.mark for r in rows]}, principal=principal,
                 request_id=getattr(request.state, "request_id", None))
    session.commit()
    return {"domain": body.domain, "status": body.status}


def _flag(session: Session, name: str, family: str | None, confirm: bool, request: Request, principal: Principal) -> str:
    if not confirm:
        guard_protected(session, name)
    try:
        domain = mobile.flag_attacker(session, name, now=datetime.now(UTC), family=family, user_id=principal.user_id)
    except DomainError as exc:
        raise ApiError(422, "invalid_domain", str(exc)) from exc
    audit.record(session, action="mobile.attacker", target_type="domain", target_id=domain.normalized_domain,
                 after={"types": ["malware"], "family": family}, principal=principal,
                 request_id=getattr(request.state, "request_id", None))
    return domain.normalized_domain


@router.post("/spreading/{host_id}", summary="A spreading name is the attacker's, or harmless")
def decide_spreading(host_id: int, body: SpreadingIn, request: Request,
                     principal: Principal = Depends(require("reviews:write")),
                     session: Session = Depends(get_session)) -> dict:
    row = session.get(SpreadingHost, host_id, with_for_update=True)
    if row is None:
        raise ApiError(404, "not_found", "no such name")
    if row.status == "attacker" and body.status != "attacker":
        raise ApiError(409, "already_flagged", "it has a malware record: withdraw that on the threats page")
    if body.status == "attacker":
        _flag(session, row.registrable, None, body.confirm_protected, request, principal)
    else:
        audit.record(session, action="mobile.spreading", target_type="outside_host", target_id=row.registrable,
                     before={"status": row.status}, after={"status": body.status}, principal=principal,
                     request_id=getattr(request.state, "request_id", None))
        row.status, row.decided_at, row.decided_by_id = body.status, datetime.now(UTC), principal.user_id
    session.commit()
    return {"name": row.registrable, "status": body.status}


@router.post("/attackers", status_code=201, summary="Put a name that delivers a kit on the list")
def add_attacker(body: AttackerIn, request: Request, principal: Principal = Depends(require("reviews:write")),
                 session: Session = Depends(get_session)) -> dict:
    name = _flag(session, body.domain.strip().lower(), body.family or None, body.confirm_protected, request, principal)
    session.commit()
    return {"domain": name}
