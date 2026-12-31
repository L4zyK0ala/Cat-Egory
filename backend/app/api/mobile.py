"""Dangers to phones on the admin instance (threats/mobile.py): sites that were broken into, outside names that spread
suddenly, and what is on the mobile threat list. The mails to a site's owner and to the national CERT leave from our own
address once a person has read them and pressed send (threats/usom.py, the worker)."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from common.config import get_settings
from common.domains import DomainError
from database.models import Domain, LearnedTrace, MobileSighting, SpreadingHost, ThreatReport, UsomMail
from database.session import get_session
from threats import mobile, mobile_traces, reports, usom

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
    subject: str
    owner_mail: Literal["queued", "sent", "failed"] | None  # the latest mail to the owner sent from here
    owner_mail_to: str | None
    owner_mail_at: datetime | None
    usom: Literal["queued", "sent", "failed"] | None  # the mail to the national CERT about it
    usom_at: datetime | None
    warned_at: datetime | None   # the site's public page warns visitors since
    may_warn_at: datetime | None  # from when a person may switch that on; None: one trace, or the owner was not told


class ReportOut(BaseModel):
    """A research article the project learned from."""
    feed: str
    title: str
    url: str
    published_at: datetime
    family: str | None
    platforms: list[str]
    learned: int  # hosts every scan looks for because of it
    refused: int  # hosts it named that are popular, or common on scanned sites


class UsomLetter(BaseModel):
    """The mail about the sites the national CERT has not been told of. ``domains`` is empty when there is none."""
    ready: bool  # sender and mail service are set up
    sender: str | None
    reply_to: str | None  # where the owner of a site answers
    recipient: str
    domains: list[str]
    subject: str
    body: str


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
    letter: UsomLetter
    reports: list[ReportOut]
    reports_waiting: int  # articles the model has not read yet


class LetterIn(BaseModel):
    domains: list[str] = Field(min_length=1, max_length=100)
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=60000)


class SiteIn(BaseModel):
    domain: str = Field(max_length=253)
    status: Literal["open", "notified", "false_alarm"]


class OwnerMailIn(BaseModel):
    domain: str = Field(max_length=253)
    # one plain address, as the site publishes it
    recipient: str = Field(max_length=254, pattern=r"^[A-Za-z0-9._%+'-]+@([A-Za-z0-9-]+\.)+[A-Za-z]{2,}$")
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=60000)


class WarnIn(BaseModel):
    domain: str = Field(max_length=253)
    warn: bool


class SpreadingIn(BaseModel):
    status: Literal["open", "attacker", "harmless"]
    confirm_protected: bool = False


class AttackerIn(BaseModel):
    domain: str = Field(max_length=253)
    family: str | None = Field(default=None, max_length=40)
    confirm_protected: bool = False


def _sources(session: Session) -> dict[str, str | None]:
    """trace id -> where it was published, of the files' traces and the learned ones."""
    learned = {f"{reports.MARK}{i}": url for i, url in session.execute(
        select(LearnedTrace.id, ThreatReport.url).outerjoin(ThreatReport, ThreatReport.id == LearnedTrace.report_id)
        .where(LearnedTrace.refused.is_(None)))}
    try:
        return learned | {t.id: t.source for t in mobile_traces.default_traces()}
    except (ValueError, KeyError):  # a broken trace file must not take the page down
        return learned


def _reports(session: Session) -> list[ReportOut]:
    names = {f.id: f.name for f in reports.feeds()}
    used = func.count(LearnedTrace.id).filter(LearnedTrace.refused.is_(None))
    refused = func.count(LearnedTrace.id).filter(LearnedTrace.refused.is_not(None))
    return [ReportOut(feed=names.get(r.feed, r.feed), title=r.title, url=r.url, published_at=r.published_at, family=r.family,
                      platforms=r.platforms, learned=a, refused=b)
            for r, a, b in session.execute(
                select(ThreatReport, used, refused).outerjoin(LearnedTrace, LearnedTrace.report_id == ThreatReport.id)
                .where(ThreatReport.status == "read").group_by(ThreatReport.id)
                .order_by(ThreatReport.published_at.desc()).limit(20))]


def _site(name: str, rows: list[MobileSighting], sources: dict[str, str | None], mails: dict[int, UsomMail]) -> SiteOut:
    mail = max((mails[r.usom_mail_id] for r in rows if r.usom_mail_id in mails), key=lambda m: m.id, default=None)
    owner = max((mails[r.owner_mail_id] for r in rows if r.owner_mail_id in mails), key=lambda m: m.id, default=None)
    live = [r for r in rows if r.gone_at is None]
    statuses = {r.status for r in live or rows}
    status = "open" if "open" in statuses else "notified" if "notified" in statuses else "false_alarm"
    seen = max(r.last_seen for r in rows)
    details = [r.detail or r.mark for r in live or rows]
    return SiteOut(domain=name, status=status, first_seen=min(r.first_seen for r in rows), last_seen=seen,
                   gone_at=None if live else max(r.gone_at for r in rows if r.gone_at),
                   traces=[TraceOut(trace=r.mark, family=r.family, detail=r.detail, source=sources.get(r.mark)) for r in rows],
                   subject=mobile.notice_subject(name), owner_mail=owner.status if owner else None,
                   owner_mail_to=owner.recipient if owner else None, owner_mail_at=owner.sent_at if owner else None,
                   usom=mail.status if mail else None, usom_at=mail.sent_at if mail else None,
                   warned_at=min((r.warned_at for r in live if r.warned_at), default=None),
                   may_warn_at=mobile.may_warn(rows, now=datetime.now(UTC), after_days=get_settings().mobile_warn_after_days),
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
    sources = _sources(session)
    order = {"open": 0, "notified": 1, "false_alarm": 2}
    mail_ids = {i for rows in by_site.values() for r in rows for i in (r.usom_mail_id, r.owner_mail_id) if i}
    mails = {m.id: m for m in session.scalars(select(UsomMail).where(UsomMail.id.in_(mail_ids)))} if mail_ids else {}
    sites = sorted((_site(n, rows, sources, mails) for n, rows in by_site.items()),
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
        listed=[ListedOut(**r) for r in listed[:limit]], letter=_letter(by_site, sites, sources),
        reports=_reports(session), reports_waiting=session.scalar(
            select(func.count(ThreatReport.id)).where(ThreatReport.status == "new")) or 0)


def _letter(by_site: dict[str, list[MobileSighting]], sites: list[SiteOut], sources: dict[str, str | None]) -> UsomLetter:
    settings = get_settings()
    untold = {s.domain: [r for r in by_site[s.domain] if r.gone_at is None] for s in sites
              if s.gone_at is None and s.status != "false_alarm" and s.usom not in ("queued", "sent")}
    subject, body = mobile.usom_letter(untold, sources, page=settings.public_site_url.rstrip("/")) if untold else ("", "")
    return UsomLetter(ready=usom.mail_ready(settings), sender=settings.usom_mail_from.strip() or None,
                      reply_to=usom.owner_reply_to(settings) or None, recipient=settings.usom_mail_to.strip(),
                      domains=sorted(untold), subject=subject, body=body)


@router.post("/usom", status_code=202, summary="Send the national CERT a mail about broken-into sites")
def send_letter(body: LetterIn, request: Request, principal: Principal = Depends(require("reviews:write")),
                session: Session = Depends(get_session)) -> dict:
    from ..worker import celery_app

    settings = get_settings()
    if not usom.mail_ready(settings):
        raise ApiError(409, "mail_not_configured", "set CATEGORY_USOM_MAIL_FROM and CATEGORY_RESEND_API_KEY first")
    rows = session.execute(select(MobileSighting, Domain.normalized_domain).join(Domain, Domain.id == MobileSighting.domain_id)
                           .where(Domain.normalized_domain.in_(body.domains), mobile.live_trace())
                           .with_for_update(of=MobileSighting)).all()
    if missing := sorted(set(body.domains) - {name for _, name in rows}):
        raise ApiError(422, "validation_error", f"no live kit trace on: {', '.join(missing[:5])}")
    told = {m for (m,) in session.execute(select(UsomMail.id).where(
        UsomMail.id.in_({r.usom_mail_id for r, _ in rows if r.usom_mail_id}), UsomMail.status != "failed"))}
    if again := sorted({name for r, name in rows if r.usom_mail_id in told}):
        raise ApiError(409, "already_sent", f"already told, or being sent: {', '.join(again[:5])}")
    try:
        mail = usom.queue_letter(session, body.subject, body.body, recipient=settings.usom_mail_to, user_id=principal.user_id)
    except ValueError as exc:
        raise ApiError(422, "validation_error", str(exc)) from exc
    for r, _ in rows:
        r.usom_mail_id = mail.id
    audit.record(session, action="mobile.usom_mail", target_type="usom_mail", target_id=mail.id,
                 after={"domains": sorted(set(body.domains)), "recipient": mail.recipient, "subject": mail.subject},
                 principal=principal, request_id=getattr(request.state, "request_id", None))
    session.commit()
    celery_app.send_task("category.threats.usom_mail", args=[mail.id])
    return {"id": mail.id, "status": mail.status, "recipient": mail.recipient}


@router.post("/sites/mail", status_code=202, summary="Send the owner of a broken-into site the notice")
def mail_owner(body: OwnerMailIn, request: Request, principal: Principal = Depends(require("reviews:write")),
               session: Session = Depends(get_session)) -> dict:
    """The worker sends it; the site counts as told only once the mail service took it. A second mail is a reminder."""
    from ..worker import celery_app

    if not usom.mail_ready(get_settings()):
        raise ApiError(409, "mail_not_configured", "set CATEGORY_USOM_MAIL_FROM and CATEGORY_RESEND_API_KEY first")
    rows = session.scalars(select(MobileSighting).join(Domain, Domain.id == MobileSighting.domain_id).where(
        Domain.normalized_domain == body.domain, mobile.live_trace(), MobileSighting.status != "false_alarm")
        .with_for_update(of=MobileSighting)).all()
    if not rows:
        raise ApiError(404, "not_found", "no kit trace is on this site now")
    if session.scalar(select(UsomMail.id).where(UsomMail.id.in_({r.owner_mail_id for r in rows if r.owner_mail_id}),
                                                UsomMail.status == "queued")):
        raise ApiError(409, "already_sent", "a mail to this owner is being sent")
    try:
        mail = usom.queue_letter(session, body.subject, body.body, recipient=body.recipient, user_id=principal.user_id)
    except ValueError as exc:
        raise ApiError(422, "validation_error", str(exc)) from exc
    for r in rows:
        r.owner_mail_id = mail.id
    # the address is a person's: it stays on the mail and out of the audit log
    audit.record(session, action="mobile.owner_mail", target_type="domain", target_id=body.domain,
                 after={"mail_id": mail.id, "subject": mail.subject}, principal=principal,
                 request_id=getattr(request.state, "request_id", None))
    session.commit()
    celery_app.send_task("category.threats.usom_mail", args=[mail.id])
    return {"id": mail.id, "status": mail.status, "recipient": mail.recipient}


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


@router.post("/sites/warn", summary="Let the site's public page warn its visitors, or stop it")
def warn_visitors(body: WarnIn, request: Request, principal: Principal = Depends(require("reviews:write")),
                  session: Session = Depends(get_session)) -> dict:
    now, days = datetime.now(UTC), get_settings().mobile_warn_after_days
    rows = session.scalars(select(MobileSighting).join(Domain, Domain.id == MobileSighting.domain_id).where(
        Domain.normalized_domain == body.domain, mobile.live_trace()).with_for_update(of=MobileSighting)).all()
    if not rows:
        raise ApiError(404, "not_found", "no kit trace is on this site now")
    if body.warn:
        since = mobile.may_warn(rows, now=now, after_days=days)
        if since is None:
            raise ApiError(409, "not_enough", "the owner has to be told first, and at least two traces must be there")
        if since > now:
            raise ApiError(409, "too_early", f"the owner has {days} days: possible from {since:%d.%m.%Y}")
    for r in rows:
        r.warned_at = now if body.warn else None
    audit.record(session, action="mobile.warn", target_type="domain", target_id=body.domain, after={"warn": body.warn},
                 principal=principal, request_id=getattr(request.state, "request_id", None))
    session.commit()
    return {"domain": body.domain, "warn": body.warn}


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
