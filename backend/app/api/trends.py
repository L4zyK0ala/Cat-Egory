"""Trends (admin "Yönelim" tab): what visitors look up and which lists they download, from the daily totals of
backend/app/demand.py. Totals only; nothing here says who asked.

Also the outside hosts scanned home pages load (admin "Dış alan adları" tab, backend/app/third_party.py): a
measurement towards a Türkiye ad and tracker list. Read-only."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from common.config import get_settings
from database.models import DemandDaily, Domain, FeedDownloadDaily, UsageDaily
from database.session import get_session

from ..demand import local_day
from ..deps import Principal, rate_limit, require

router = APIRouter(prefix="/api/v1/admin/trends", tags=["admin"], dependencies=[Depends(rate_limit("write"))])


class DomainDemand(BaseModel):
    domain: str
    lookups: int
    callers: int  # sum of the daily distinct-visitor counts (a visitor on two days counts twice)
    days: int     # days it was looked up on
    known: bool   # in the database now
    classification_status: str | None
    primary: str | None


class FeedDemand(BaseModel):
    feed: str
    downloads: int  # requests, including "not modified" checks of polling clients
    callers: int


class DayTotal(BaseModel):
    day: str
    lookups: int
    domains: int


class UsageDay(BaseModel):
    day: str
    people: int          # distinct visitors of the site, known crawlers left out (approximate)
    views: int
    lookups: int         # domain pages they opened
    list_networks: int   # distinct networks that took any list
    guard_browsers: int


class TrendsOut(BaseModel):
    days: int
    since: str
    known: list[DomainDemand]
    unknown: list[DomainDemand]
    feeds: list[FeedDemand]
    daily: list[DayTotal]
    usage: list[UsageDay]  # from the day counting began (January 2027)
    min_callers: int  # an unknown name joins discovery with at least this many visitors on one day


@router.get("", response_model=TrendsOut, summary="Most looked-up domains and most downloaded lists (finished days)")
def trends(days: int = Query(30, ge=1, le=90), limit: int = Query(50, ge=1, le=500),
           _: Principal = Depends(require("scans:read")), session: Session = Depends(get_session)) -> TrendsOut:
    settings = get_settings()
    since = local_day(datetime.now(UTC), settings) - timedelta(days=days)
    in_window = DemandDaily.day >= since
    lookups, callers = func.sum(DemandDaily.lookups), func.sum(DemandDaily.callers)
    totals = (select(DemandDaily.domain, lookups.label("lookups"), callers.label("callers"),
                     func.count().label("days"), Domain.classification_status, Domain.primary_category_id)
              .outerjoin(Domain, Domain.normalized_domain == DemandDaily.domain).where(in_window)
              .group_by(DemandDaily.domain, Domain.id)
              .order_by(callers.desc(), lookups.desc(), DemandDaily.domain).limit(limit))

    def listed(known: bool) -> list[DomainDemand]:
        rows = session.execute(totals.where(Domain.id.is_not(None) if known else Domain.id.is_(None))).all()
        return [DomainDemand(domain=r.domain, lookups=int(r.lookups), callers=int(r.callers), days=int(r.days),
                             known=known, classification_status=str(r.classification_status) if known else None,
                             primary=r.primary_category_id) for r in rows]

    known, unknown = listed(True), listed(False)
    feed_rows = session.execute(
        select(FeedDownloadDaily.feed, func.sum(FeedDownloadDaily.downloads), func.sum(FeedDownloadDaily.callers))
        .where(FeedDownloadDaily.day >= since).group_by(FeedDownloadDaily.feed)
        .order_by(func.sum(FeedDownloadDaily.callers).desc(), FeedDownloadDaily.feed)).all()
    daily = session.execute(select(DemandDaily.day, lookups, func.count()).where(in_window)
                            .group_by(DemandDaily.day).order_by(DemandDaily.day)).all()
    usage = session.scalars(select(UsageDaily).where(UsageDaily.day >= since).order_by(UsageDaily.day))
    return TrendsOut(days=days, since=since.isoformat(), known=known, unknown=unknown,
                     feeds=[FeedDemand(feed=f, downloads=int(n), callers=int(c)) for f, n, c in feed_rows],
                     daily=[DayTotal(day=d.isoformat(), lookups=int(n), domains=int(k)) for d, n, k in daily],
                     usage=[UsageDay(day=u.day.isoformat(), people=u.people, views=u.views, lookups=u.lookups,
                                     list_networks=u.list_networks, guard_browsers=u.guard_browsers) for u in usage],
                     min_callers=settings.demand_min_callers)


class OutsideName(BaseModel):
    name: str             # registrable name, e.g. adnet.com.tr
    sites: int            # sites that loaded it in the period
    turkish_sites: int    # of those, Turkish ones (.tr or the CrUX Türkiye list)
    hosts: int            # distinct host names under it
    kinds: list[str]      # request types: script, image, iframe, xhr ...
    examples: list[str]   # up to three host names


class OutsideHostsOut(BaseModel):
    days: int
    since: str
    turkish_only: bool
    min_sites: int
    sites: int            # sites measured in the period
    turkish_sites: int
    names: int            # distinct outside names in the period
    rows: list[OutsideName]


@router.get("/outside-hosts", response_model=OutsideHostsOut,
            summary="Outside names (ad networks, trackers, CDNs) scanned home pages load, by number of sites")
def outside_hosts(days: int = Query(30, ge=1, le=90), min_sites: int = Query(3, ge=1, le=100_000),
                  limit: int = Query(200, ge=1, le=5000), turkish: bool = Query(False),
                  _: Principal = Depends(require("scans:read")),
                  session: Session = Depends(get_session)) -> OutsideHostsOut:
    from ..third_party import summary

    now = datetime.now(UTC)
    totals, rows = summary(session, now=now, days=days, min_sites=min_sites, limit=limit, turkish_only=turkish)
    return OutsideHostsOut(
        days=days, since=(now - timedelta(days=days)).date().isoformat(), turkish_only=turkish, min_sites=min_sites,
        sites=totals["sites"], turkish_sites=totals["turkish_sites"], names=totals["names"],
        rows=[OutsideName(name=r.registrable, sites=r.sites, turkish_sites=r.turkish_sites, hosts=r.hosts,
                          kinds=r.kinds, examples=r.examples) for r in rows])
