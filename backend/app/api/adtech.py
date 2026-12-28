"""The Türkiye ad and tracker lists (backend/app/adtech.py, backend/app/adtech_auto.py).

Admin (``/api/v1/admin/adtech``, the "Dış alan adları" tab): the outside names Türkiye's sites load with the
decisions under them and the latest automatic judgement, the decisions themselves, and the weekly audit of the
automatic ones. Public (``/api/v1/adtech``, once ``adtech_lists`` is on): every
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

from .. import adtech, adtech_auto
from ..deps import Principal, rate_limit, require
from ..errors import ApiError

router = APIRouter(prefix="/api/v1/admin/adtech", tags=["admin"], dependencies=[Depends(rate_limit("write"))])
public = APIRouter(prefix="/api/v1/adtech", tags=["feeds"], dependencies=[Depends(rate_limit("read"))])

Kind = Literal["ads", "popunder", "tracking", "infrastructure", "ignore"]


class DecisionOut(BaseModel):
    name: str
    scope: Literal["registrable", "host", "hosts"] = Field(
        description="registrable: the name and every subdomain; host: one host; hosts: those under it that sites load")
    kind: Kind
    status: Literal["listed", "rejected", "withdrawn"]
    decided_at: datetime
    note: str | None = None
    origin: Literal["person", "auto"] = "person"
    confidence: float | None = None
    audit_verdict: Literal["right", "wrong"] | None = None
    blocks: list[str] = Field(default_factory=list, description="for a listed name: the names the lists write for it, "
                                                                "each with its subdomains")


class JudgementOut(BaseModel):
    status: Literal["probing", "judged", "failed"]
    created_at: datetime
    outcome: Literal["listed", "rejected", "held", "skipped"] | None = None
    breakage: Literal["ok", "broken", "inconclusive"] | None = None
    ads_txt_sites: int | None = None
    ai_kind: str | None = None
    ai_confidence: float | None = None
    ai_reason: str | None = None
    error: str | None = None
    sites: list[dict] = Field(default_factory=list, description="per-site breakage: text_kept, links_kept, result")


def _judgement(j) -> JudgementOut | None:
    if j is None:
        return None
    return JudgementOut(status=j.status, created_at=j.created_at, outcome=j.outcome, breakage=j.breakage,
                        ads_txt_sites=j.ads_txt_sites, ai_kind=j.ai_kind,
                        ai_confidence=None if j.ai_confidence is None else float(j.ai_confidence),
                        ai_reason=j.ai_reason, error=j.error, sites=list((j.probe or {}).get("breakage") or []))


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
    judgement: JudgementOut | None = Field(default=None, description="the newest automatic judgement")


class ReviewOut(BaseModel):
    days: int
    since: str
    turkish_only: bool
    min_sites: int
    sites: int
    turkish_sites: int
    names: int
    candidates: int
    decided: dict[str, int] = Field(description="every decision by where it put the name: ads (pop-unders included), "
                                                "tracking, never (infrastructure, ignored) and withdrawn")
    lists_published: bool
    auto: bool = Field(description="the automatic pipeline is on (CATEGORY_ADTECH_AUTO)")
    audit_left: int = Field(description="automatic decisions still to audit this week")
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


class AuditRow(FullDecisionOut):
    judgement: JudgementOut | None = None


class AuditOut(BaseModel):
    weekly: int
    done_this_week: int
    automatic: int
    audited: int
    right: int
    wrong: int
    rows: list[AuditRow]


class AuditIn(BaseModel):
    name: str = Field(min_length=1, max_length=253)
    verdict: Literal["right", "wrong"]
    kind: Kind | None = Field(default=None, description="when wrong: the right kind; none withdraws a listed name")


def _error(exc: adtech.AdtechError) -> ApiError:
    status = 404 if exc.code in {"not_listed", "not_decided", "not_automatic"} else 422
    return ApiError(status, exc.code, str(exc))


def _out(h: AdtechHost) -> FullDecisionOut:
    return FullDecisionOut(name=h.name, scope=h.scope, kind=h.kind, status=h.status, decided_at=h.decided_at,
                           note=h.note, origin=h.origin, audit_verdict=h.audit_verdict,
                           confidence=None if h.confidence is None else float(h.confidence), evidence=h.evidence or {})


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
    judged = adtech_auto.latest(session, [r.row.registrable for r in picked])
    done, left = adtech_auto.audit_sample(session, now=now)
    blocks = adtech.blocks(session, [d for r in picked for d in r.decisions if d.status == "listed"], now=now)
    return ReviewOut(
        days=days, since=(now - timedelta(days=days)).date().isoformat(), turkish_only=turkish, min_sites=floor,
        sites=totals["sites"], turkish_sites=totals["turkish_sites"], names=totals["names"],
        candidates=sum(r.candidate for r in rows), decided=adtech.decided_counts(session),
        lists_published=settings.adtech_lists, auto=settings.adtech_auto,
        audit_left=len(left),
        rows=[ReviewRow(name=r.row.registrable, sites=r.row.sites, turkish_sites=r.row.turkish_sites,
                        hosts=r.row.hosts, kinds=r.row.kinds, examples=r.row.examples, candidate=r.candidate,
                        reason=r.reason,
                        decisions=[DecisionOut(**d.__dict__, blocks=blocks.get(d.name, [])) for d in r.decisions],
                        judgement=_judgement(judged.get(r.row.registrable)))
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


@router.get("/audit", response_model=AuditOut,
            summary="This week's random sample of automatic decisions to audit, and the audit so far")
def audit_list(_: Principal = Depends(require("scans:read")), session: Session = Depends(get_session)) -> AuditOut:
    done, rows = adtech_auto.audit_sample(session, now=datetime.now(UTC))
    judged = adtech_auto.latest(session, [h.registrable for h in rows])
    names = adtech.blocks(session, [h for h in rows if h.status == "listed"])
    return AuditOut(weekly=adtech_auto.AUDIT_WEEKLY, done_this_week=done, **adtech_auto.audit_stats(session),
                    rows=[AuditRow(**{**_out(h).model_dump(), "blocks": names.get(h.name, [])},
                                   judgement=_judgement(judged.get(h.registrable)))
                          for h in rows])


@router.post("/audit", response_model=FullDecisionOut,
             summary="A person's verdict on an automatic decision; wrong takes it over (kind) or withdraws it")
def audit_verdict(body: AuditIn, request: Request, principal: Principal = Depends(require("reviews:write")),
                  session: Session = Depends(get_session)) -> FullDecisionOut:
    try:
        row = adtech_auto.record_audit(session, body.name, body.verdict, kind=body.kind, now=datetime.now(UTC),
                                       principal=principal, request_id=getattr(request.state, "request_id", None))
    except adtech.AdtechError as exc:
        raise _error(exc) from exc
    out = _out(row)
    session.commit()
    return out


class PublicEntry(BaseModel):
    name: str
    scope: Literal["registrable", "host", "hosts"] = Field(
        description="registrable: the name and every subdomain; host: one host; hosts: only the hosts under it that "
                    "sites load, because the name itself is a site people visit")
    blocks: list[str] = Field(description="the names the lists write for it, each with its subdomains (the txt and "
                                          "hosts files spell out the hosts seen)")
    list: Literal["tr-ads", "tr-trackers"]
    kind: Literal["ads", "popunder", "tracking"]
    listed_at: datetime
    turkish_sites: int = Field(description="Turkish sites that loaded it in the 30 days before it was listed")
    request_types: list[str]
    decided_by: Literal["person", "auto"] = Field(description="auto: a model's judgement that a breakage test "
                                                              "confirmed; person: a person's decision")
    confidence: float | None = Field(default=None, description="the model's confidence, for automatic entries")
    audited: Literal["right", "wrong"] | None = Field(default=None, description="a person's audit verdict")


class AuditSummary(BaseModel):
    automatic: int
    audited: int
    right: int
    wrong: int


class PublicOut(BaseModel):
    decided_by: str = ("a model's judgement on the measured evidence, listed only when opening real sites without "
                       "the name broke none of them, or a person; a person audits random samples every week")
    license: str = "CC0-1.0"
    audit: AuditSummary
    entries: list[PublicEntry]


@public.get("", response_model=PublicOut, summary="Every name on the Türkiye ad and tracker lists, and why",
            responses={404: {"description": "The lists are not published yet"}})
def public_list(session: Session = Depends(get_session)) -> PublicOut:
    if not get_settings().adtech_lists:
        raise ApiError(404, "not_found", "the ad and tracker lists are not published yet")
    entries = []
    rows = adtech.public_rows(session)
    names = adtech.blocks(session, rows)
    for h in rows:
        ev = h.evidence or {}
        entries.append(PublicEntry(name=h.name, scope=h.scope, blocks=names[h.name],
                                   list="tr-trackers" if h.kind == "tracking" else "tr-ads",
                                   kind=h.kind, listed_at=h.decided_at, turkish_sites=int(ev.get("turkish_sites") or 0),
                                   request_types=list(ev.get("kinds") or []), decided_by=h.origin,
                                   confidence=None if h.confidence is None else float(h.confidence),
                                   audited=h.audit_verdict))
    return PublicOut(audit=AuditSummary(**adtech_auto.audit_stats(session)), entries=entries)
