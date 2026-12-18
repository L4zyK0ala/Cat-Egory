"""The Türkiye ad and tracker lists (backend/app/adtech.py).

Admin (``/api/v1/admin/adtech``, the "Dış alan adları" tab): the outside names Türkiye's sites load with the
decisions under them, and the decisions themselves. Public (``/api/v1/adtech``, once ``adtech_lists`` is on): every
listed name with the measurement it was listed on, so anyone can see why a name is blocked and report a mistake.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from common.config import get_settings
from database.models import AdtechHost
from database.session import get_session

from .. import adtech
from ..deps import Principal, rate_limit, require
from ..errors import ApiError

router = APIRouter(prefix="/api/v1/admin/adtech", tags=["admin"], dependencies=[Depends(rate_limit("write"))])
public = APIRouter(prefix="/api/v1/adtech", tags=["feeds"], dependencies=[Depends(rate_limit("read"))])

Kind = Literal["ads", "popunder", "tracking", "infrastructure", "ignore"]


class DecisionOut(BaseModel):
    name: str
    scope: Literal["registrable", "host"]
    kind: Kind
    status: Literal["listed", "rejected", "withdrawn"]
    decided_at: datetime
    note: str | None = None


class ReviewRow(BaseModel):
    name: str
    sites: int
    turkish_sites: int
    hosts: int
    kinds: list[str]
    examples: list[str]
    candidate: bool
    reason: Literal["decided", "never_list", "infrastructure", "quiet"] | None = Field(
        description="why it is not a candidate")
    decisions: list[DecisionOut]


class ReviewOut(BaseModel):
    days: int
    since: str
    turkish_only: bool
    min_sites: int
    sites: int
    turkish_sites: int
    names: int
    candidates: int
    lists_published: bool
    rows: list[ReviewRow]


class DecideIn(BaseModel):
    name: str = Field(min_length=1, max_length=253, description="the registrable name, or one host under it")
    kind: Kind
    note: str | None = Field(default=None, max_length=500)


class WithdrawIn(BaseModel):
    name: str = Field(min_length=1, max_length=253)
    note: str | None = Field(default=None, max_length=500)


class FullDecisionOut(DecisionOut):
    evidence: dict


def _error(exc: adtech.AdtechError) -> ApiError:
    status = 404 if exc.code in {"not_listed", "not_decided"} else 422
    return ApiError(status, exc.code, str(exc))


def _out(h: AdtechHost) -> FullDecisionOut:
    return FullDecisionOut(name=h.name, scope=h.scope, kind=h.kind, status=h.status, decided_at=h.decided_at,
                           note=h.note, evidence=h.evidence or {})


@router.get("/review", response_model=ReviewOut,
            summary="Outside names Türkiye's sites load, with the decisions on them and which are candidates")
def review(days: int = Query(30, ge=1, le=90), min_sites: int | None = Query(None, ge=1, le=100_000),
           limit: int = Query(500, ge=1, le=5000), turkish: bool = Query(True),
           view: Literal["all", "candidates", "decided"] = Query("all"),
           _: Principal = Depends(require("scans:read")), session: Session = Depends(get_session)) -> ReviewOut:
    settings = get_settings()
    now = datetime.now(UTC)
    floor = min_sites or settings.adtech_min_turkish_sites
    totals, rows = adtech.review_rows(session, now=now, min_sites=floor, days=days, limit=limit, turkish_only=turkish)
    picked = [r for r in rows if view == "all" or (view == "candidates" and r.candidate)
              or (view == "decided" and r.decisions)]
    return ReviewOut(
        days=days, since=(now - timedelta(days=days)).date().isoformat(), turkish_only=turkish, min_sites=floor,
        sites=totals["sites"], turkish_sites=totals["turkish_sites"], names=totals["names"],
        candidates=sum(r.candidate for r in rows), lists_published=settings.adtech_lists,
        rows=[ReviewRow(name=r.row.registrable, sites=r.row.sites, turkish_sites=r.row.turkish_sites,
                        hosts=r.row.hosts, kinds=r.row.kinds, examples=r.row.examples, candidate=r.candidate,
                        reason=r.reason, decisions=[DecisionOut(**d.__dict__) for d in r.decisions])
              for r in picked])


@router.get("/decisions", response_model=list[FullDecisionOut], summary="Every decision, newest first")
def decisions(status: Literal["listed", "rejected", "withdrawn"] | None = None,
              _: Principal = Depends(require("scans:read")),
              session: Session = Depends(get_session)) -> list[FullDecisionOut]:
    q = select(AdtechHost).order_by(AdtechHost.decided_at.desc(), AdtechHost.name)
    if status:
        q = q.where(AdtechHost.status == status)
    return [_out(h) for h in session.scalars(q)]


@router.post("/decide", response_model=FullDecisionOut,
             summary="Decide on a name: ads, popunder or tracking lists it; infrastructure or ignore never does")
def decide(body: DecideIn, request: Request, principal: Principal = Depends(require("reviews:write")),
           session: Session = Depends(get_session)) -> FullDecisionOut:
    try:
        row = adtech.decide(session, body.name, body.kind, now=datetime.now(UTC), principal=principal,
                            note=body.note, request_id=getattr(request.state, "request_id", None))
    except adtech.AdtechError as exc:
        raise _error(exc) from exc
    out = _out(row)
    session.commit()
    return out


@router.post("/withdraw", response_model=FullDecisionOut, summary="Take a listed name off the lists")
def withdraw(body: WithdrawIn, request: Request, principal: Principal = Depends(require("reviews:write")),
             session: Session = Depends(get_session)) -> FullDecisionOut:
    try:
        row = adtech.withdraw(session, body.name, now=datetime.now(UTC), principal=principal, note=body.note,
                              request_id=getattr(request.state, "request_id", None))
    except adtech.AdtechError as exc:
        raise _error(exc) from exc
    out = _out(row)
    session.commit()
    return out


@router.post("/undecide", status_code=204, summary="Forget a decision made by mistake")
def undecide(body: WithdrawIn, request: Request, principal: Principal = Depends(require("reviews:write")),
             session: Session = Depends(get_session)) -> None:
    try:
        adtech.undecide(session, body.name, principal=principal,
                        request_id=getattr(request.state, "request_id", None))
    except adtech.AdtechError as exc:
        raise _error(exc) from exc
    session.commit()


class PublicEntry(BaseModel):
    name: str
    scope: Literal["registrable", "host"] = Field(description="registrable: the name and every subdomain")
    list: Literal["tr-ads", "tr-trackers"]
    kind: Literal["ads", "popunder", "tracking"]
    listed_at: datetime
    turkish_sites: int = Field(description="Turkish sites that loaded it in the 30 days before it was listed")
    request_types: list[str]


class PublicOut(BaseModel):
    decided_by: str = "a person; no model decides what is listed"
    license: str = "CC0-1.0"
    entries: list[PublicEntry]


@public.get("", response_model=PublicOut, summary="Every name on the Türkiye ad and tracker lists, and why",
            responses={404: {"description": "The lists are not published yet"}})
def public_list(session: Session = Depends(get_session)) -> PublicOut:
    if not get_settings().adtech_lists:
        raise ApiError(404, "not_found", "the ad and tracker lists are not published yet")
    entries = []
    for h in adtech.public_rows(session):
        ev = h.evidence or {}
        entries.append(PublicEntry(name=h.name, scope=h.scope, list="tr-trackers" if h.kind == "tracking" else "tr-ads",
                                   kind=h.kind, listed_at=h.decided_at, turkish_sites=int(ev.get("turkish_sites") or 0),
                                   request_types=list(ev.get("kinds") or [])))
    return PublicOut(entries=entries)
