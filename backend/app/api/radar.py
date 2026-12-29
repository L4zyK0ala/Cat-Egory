"""Public Threat Radar (/api/v1/radar), RSS 2.0 threat feed (/api/v1/feeds/threats.rss)
and MISP feed (/api/v1/feeds/misp/manifest.json, /api/v1/feeds/misp/{event_uuid}.json).

Privacy and licence rules:
* Only publishable domains (database/publication.py) and our own confirmed domain-scoped threats
  (feeds.builder.THREAT_SOURCES, CC0 1.0) are included.
* Never exposes private imports, non-redistributable feeds (USOM/SGB, VirusTotal), URL texts or visitor data.
* Withdrawn false positives are excluded.
"""
from __future__ import annotations

import hashlib
import json
import uuid
import xml.etree.ElementTree as ET
from datetime import UTC, date, datetime, timedelta
from email.utils import format_datetime
from typing import Literal

import redis
from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from classification.engine import REVIEW_SOURCE
from common.config import get_settings
from common.timeutil import local_midnight
from database.models import (
    ClassificationStatus,
    DataSource,
    DetectorVerdict,
    Domain,
    SourceLicense,
    ThreatIntelligence,
    ThreatType,
)
from database.publication import publishable
from database.session import get_session
from feeds.builder import THREAT_SOURCES
from threats import mobile, reports
from threats.records import domain_scoped, listed
from threats.usom import brand_of, defang

from ..deps import get_redis, rate_limit
from ..errors import ApiError

router = APIRouter(prefix="/api/v1", tags=["radar"], dependencies=[Depends(rate_limit("read"))])

PUBLISHED = (ClassificationStatus.CLASSIFIED, ClassificationStatus.VERIFIED)
MISP_ORG_NAME = "Cat-Egory"
MISP_ORG_UUID = str(uuid.uuid5(uuid.NAMESPACE_DNS, "cat-egory.org:misp:org"))
MISP_DAYS = 30
MISP_TAGS = [
    {"name": "tlp:clear", "colour": "#ffffff", "exportable": True},
    {"name": "cat-egory:license=\"CC0-1.0\"", "colour": "#2a1e1a", "exportable": True},
]


# ----------------------------------------------------------------------------- schemas


class RadarCount(BaseModel):
    key: str
    count: int


class RadarDay(BaseModel):
    day: str
    count: int


class RadarThreatItem(BaseModel):
    domain: str
    defanged: str
    types: list[str]
    brand: str | None
    first_seen: datetime
    confirmed_by: Literal["person", "page-analysis"]


class RadarSummary(BaseModel):
    new_threats: int
    active_threats: int
    expired_threats: int
    median_lifetime_days: float | None
    published_domains: int
    verified_domains: int
    tr_published_domains: int


class RadarReport(BaseModel):
    source: str
    title: str
    url: str
    published_at: datetime
    family: str | None
    platforms: list[str]


class RadarMobile(BaseModel):
    """Attacks on phones through ordinary websites (threats/mobile.py): numbers and the research we follow, no names."""
    sites: int   # scanned sites that ever showed a published trace of a kit
    live: int    # ... that show one now
    told: int    # ... whose owner was told
    clean: int   # ... that are clean again
    traces: int  # signs every scan looks for
    listed: int  # names on the mobile-threats list
    reports: list[RadarReport]


class RadarOut(BaseModel):
    days: int
    generated_at: datetime
    summary: RadarSummary
    threats_by_type: list[RadarCount]
    top_brands: list[RadarCount]
    top_suffixes: list[RadarCount]
    daily_threats: list[RadarDay]
    top_categories_tr: list[RadarCount]
    recent_threats: list[RadarThreatItem]
    mobile: RadarMobile | None = None  # once the mobile-threats list is published


# ----------------------------------------------------------------------------- helpers


def _mobile(session: Session, now: datetime) -> RadarMobile:
    names = {f.id: f.name for f in reports.feeds()}
    figures = mobile.public_figures(session, now=now)
    return RadarMobile(**{**figures, "reports": [
        RadarReport(source=names.get(r.feed, r.feed), title=r.title, url=r.url, published_at=r.published_at, family=r.family,
                    platforms=r.platforms) for r in figures["reports"]]})


def _etag(raw: bytes) -> str:
    return f'W/"{hashlib.sha256(raw).hexdigest()[:20]}"'


def _top(pairs, limit: int) -> list[RadarCount]:
    ordered = sorted(((str(k), int(v)) for k, v in pairs if k and v), key=lambda kv: (-kv[1], kv[0]))
    return [RadarCount(key=k, count=v) for k, v in ordered[:limit]]


def _public_own_threats():
    """Active or expired (never withdrawn) domain-scoped threats from our own CC0 sources."""
    return (
        select(
            ThreatIntelligence.domain_id,
            Domain.normalized_domain,
            Domain.public_suffix,
            ThreatIntelligence.threat_type,
            ThreatIntelligence.first_seen,
            ThreatIntelligence.last_seen,
            ThreatIntelligence.is_active,
            ThreatIntelligence.deactivated_at,
            DataSource.slug,
        )
        .join(Domain, Domain.id == ThreatIntelligence.domain_id)
        .join(DataSource, DataSource.id == ThreatIntelligence.source_id)
        .join(SourceLicense, SourceLicense.id == DataSource.license_id)
        .where(
            SourceLicense.redistribution_allowed,
            DataSource.slug.in_(THREAT_SOURCES),
            domain_scoped(),
            Domain.is_active,
            publishable(),
            ThreatIntelligence.is_active | ThreatIntelligence.raw.has_key("expired_at"),
        )
    )


def _claimed_brands(session: Session, domain_ids: set[int]) -> dict[int, str]:
    if not domain_ids:
        return {}
    return dict(
        session.execute(
            select(DetectorVerdict.domain_id, DetectorVerdict.signals["brand"].astext)
            .where(DetectorVerdict.domain_id.in_(domain_ids), DetectorVerdict.positive)
            .order_by(DetectorVerdict.id)
        ).all()
    )


def _confirmed_by(slugs: set[str]) -> Literal["person", "page-analysis"]:
    return "person" if REVIEW_SOURCE in slugs else "page-analysis"


def _misp_event_uuid(day_str: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"cat-egory.org:misp:event:{day_str}"))


def _misp_attr_uuid(day_str: str, domain: str, threat_type: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"cat-egory.org:misp:attr:{day_str}:{domain}:{threat_type}"))


# ----------------------------------------------------------------------------- /api/v1/radar


@router.get("/radar", response_model=RadarOut, summary="Public live Threat Radar summary (7 / 30 / 90 days)")
def radar(
    response: Response,
    days: int = Query(30, description="Lookback window in days (7, 30 or 90)"),
    client: redis.Redis = Depends(get_redis),
    session: Session = Depends(get_session),
) -> RadarOut:
    if days not in (7, 30, 90):
        raise ApiError(422, "invalid_window", "days must be 7, 30 or 90")
    settings = get_settings()
    response.headers["Cache-Control"] = "public, max-age=300"
    cache_key = f"category:cache:radar:{days}"
    if settings.stats_cache_seconds > 0:
        try:
            cached = client.get(cache_key)
            if cached:
                return RadarOut.model_validate_json(cached)
        except (redis.RedisError, ValueError):
            pass

    now = datetime.now(UTC)
    offset = timedelta(hours=settings.app_utc_offset_hours)
    today_midnight = local_midnight(now, settings.app_utc_offset_hours)
    start = today_midnight - timedelta(days=days - 1)

    rows = session.execute(_public_own_threats().where(ThreatIntelligence.first_seen >= start)).all()
    domain_ids = {r.domain_id for r in rows}
    claimed = _claimed_brands(session, domain_ids)

    by_type: dict[str, set[int]] = {}
    by_domain: dict[int, dict] = {}
    for r in rows:
        by_type.setdefault(str(r.threat_type), set()).add(r.domain_id)
        entry = by_domain.setdefault(
            r.domain_id,
            {"domain": r.normalized_domain, "suffix": r.public_suffix, "first_seen": r.first_seen, "types": set()},
        )
        entry["types"].add(str(r.threat_type))
        if r.first_seen < entry["first_seen"]:
            entry["first_seen"] = r.first_seen

    brands: dict[str, int] = {}
    suffixes: dict[str, int] = {}
    daily_counts: dict[str, int] = {
        ((start + offset).date() + timedelta(days=i)).isoformat(): 0 for i in range(days)
    }
    for did, info in by_domain.items():
        if brand := brand_of(info["domain"], claimed.get(did), types=info["types"]):
            brands[brand] = brands.get(brand, 0) + 1
        suffix_key = "." + info["suffix"]
        suffixes[suffix_key] = suffixes.get(suffix_key, 0) + 1
        day_key = (info["first_seen"] + offset).date().isoformat()
        if day_key in daily_counts:
            daily_counts[day_key] += 1

    active_threats = (
        session.scalar(
            select(func.count(func.distinct(ThreatIntelligence.domain_id)))
            .join(Domain, Domain.id == ThreatIntelligence.domain_id)
            .join(DataSource, DataSource.id == ThreatIntelligence.source_id)
            .join(SourceLicense, SourceLicense.id == DataSource.license_id)
            .where(
                ThreatIntelligence.is_active,
                SourceLicense.redistribution_allowed,
                DataSource.slug.in_(THREAT_SOURCES),
                domain_scoped(),
                Domain.is_active,
                publishable(),
            )
        )
        or 0
    )

    expired_rows = session.execute(
        select(ThreatIntelligence.domain_id, func.min(ThreatIntelligence.first_seen), func.max(ThreatIntelligence.deactivated_at))
        .join(Domain, Domain.id == ThreatIntelligence.domain_id)
        .join(DataSource, DataSource.id == ThreatIntelligence.source_id)
        .join(SourceLicense, SourceLicense.id == DataSource.license_id)
        .where(
            ThreatIntelligence.is_active.is_(False),
            ThreatIntelligence.raw.has_key("expired_at"),
            ThreatIntelligence.deactivated_at >= start,
            SourceLicense.redistribution_allowed,
            DataSource.slug.in_(THREAT_SOURCES),
            domain_scoped(),
            Domain.is_active,
            publishable(),
        )
        .group_by(ThreatIntelligence.domain_id)
    ).all()
    lifetimes = sorted(
        max(0.0, (ended - first).total_seconds() / 86400)
        for _, first, ended in expired_rows
        if first is not None and ended is not None
    )
    median_lifetime = round(lifetimes[len(lifetimes) // 2], 1) if lifetimes else None

    tr = (Domain.public_suffix == "tr") | Domain.public_suffix.like("%.tr")
    pub_cond = (Domain.is_active, Domain.classification_status.in_(PUBLISHED), publishable())
    published_domains = session.scalar(select(func.count(Domain.id)).where(*pub_cond)) or 0
    verified_domains = (
        session.scalar(
            select(func.count(Domain.id)).where(*pub_cond, Domain.classification_status == ClassificationStatus.VERIFIED)
        )
        or 0
    )
    tr_published_domains = session.scalar(select(func.count(Domain.id)).where(*pub_cond, tr)) or 0
    tr_categories = session.execute(
        select(Domain.primary_category_id, func.count(Domain.id))
        .where(listed(), tr, Domain.primary_category_id.is_not(None))
        .group_by(Domain.primary_category_id)
    ).all()

    recent_rows = session.execute(
        _public_own_threats()
        .where(ThreatIntelligence.is_active)
        .order_by(ThreatIntelligence.first_seen.desc())
        .limit(80)
    ).all()
    recent_grouped: dict[int, dict] = {}
    for r in recent_rows:
        g = recent_grouped.setdefault(
            r.domain_id,
            {"domain": r.normalized_domain, "types": set(), "slugs": set(), "first_seen": r.first_seen},
        )
        g["types"].add(str(r.threat_type))
        g["slugs"].add(r.slug)
        if r.first_seen > g["first_seen"]:
            g["first_seen"] = r.first_seen
    recent_ordered = sorted(recent_grouped.items(), key=lambda kv: kv[1]["first_seen"], reverse=True)[:15]
    recent_claimed = _claimed_brands(session, {did for did, _ in recent_ordered})
    recent_items = [
        RadarThreatItem(
            domain=g["domain"],
            defanged=defang(g["domain"]),
            types=sorted(g["types"]),
            brand=brand_of(g["domain"], recent_claimed.get(did), types=g["types"]),
            first_seen=g["first_seen"],
            confirmed_by=_confirmed_by(g["slugs"]),
        )
        for did, g in recent_ordered
    ]

    out = RadarOut(
        days=days,
        generated_at=now,
        summary=RadarSummary(
            new_threats=len(by_domain),
            active_threats=active_threats,
            expired_threats=len(expired_rows),
            median_lifetime_days=median_lifetime,
            published_domains=published_domains,
            verified_domains=verified_domains,
            tr_published_domains=tr_published_domains,
        ),
        threats_by_type=_top(((k, len(v)) for k, v in by_type.items()), limit=10),
        top_brands=_top(brands.items(), limit=10),
        top_suffixes=_top(suffixes.items(), limit=8),
        daily_threats=[RadarDay(day=d, count=c) for d, c in sorted(daily_counts.items())],
        top_categories_tr=_top(tr_categories, limit=10),
        recent_threats=recent_items,
        mobile=_mobile(session, now) if settings.mobile_threats_list else None,
    )
    if settings.stats_cache_seconds > 0:
        try:
            client.setex(cache_key, max(settings.stats_cache_seconds, 60), out.model_dump_json())
        except redis.RedisError:
            pass
    return out


# ----------------------------------------------------------------------------- RSS 2.0 threat feed


@router.get(
    "/feeds/threats.rss",
    tags=["feeds"],
    summary="RSS 2.0 feed of confirmed domain threats (CC0 1.0, filterable by type or brand)",
    responses={200: {"content": {"application/rss+xml": {}}}},
)
@router.head("/feeds/threats.rss", include_in_schema=False)
def threats_rss(
    request: Request,
    type: str | None = Query(None, description="filter by threat type, e.g. phishing, scam, malware"),
    brand: str | None = Query(None, max_length=80, description="filter by imitated brand name (substring)"),
    limit: int = Query(100, ge=1, le=200),
    session: Session = Depends(get_session),
) -> Response:
    if type is not None:
        valid_types = {t.value for t in ThreatType}
        if type not in valid_types:
            raise ApiError(422, "invalid_category", f"unknown threat type: {type}")
    stmt = _public_own_threats().where(ThreatIntelligence.is_active)
    if type is not None:
        stmt = stmt.where(ThreatIntelligence.threat_type == ThreatType(type))
    rows = session.execute(stmt.order_by(ThreatIntelligence.first_seen.desc()).limit(limit * 4)).all()

    grouped: dict[int, dict] = {}
    for r in rows:
        g = grouped.setdefault(
            r.domain_id,
            {"domain": r.normalized_domain, "types": set(), "slugs": set(), "first_seen": r.first_seen},
        )
        g["types"].add(str(r.threat_type))
        g["slugs"].add(r.slug)
        if r.first_seen > g["first_seen"]:
            g["first_seen"] = r.first_seen

    claimed = _claimed_brands(session, set(grouped))
    brand_needle = (brand or "").strip().casefold()
    items = []
    for did, g in sorted(grouped.items(), key=lambda kv: kv[1]["first_seen"], reverse=True):
        matched_brand = brand_of(g["domain"], claimed.get(did), types=g["types"])
        if brand_needle and (not matched_brand or brand_needle not in matched_brand.casefold()):
            continue
        items.append((g["domain"], sorted(g["types"]), matched_brand, g["first_seen"], _confirmed_by(g["slugs"])))
        if len(items) >= limit:
            break

    site = get_settings().public_site_url.rstrip("/")
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    title_parts = ["Cat-Egory — Confirmed Threats"]
    if type:
        title_parts.append(type)
    if brand_needle:
        title_parts.append(f"brand: {brand.strip()}")
    ET.SubElement(channel, "title").text = " · ".join(title_parts)
    ET.SubElement(channel, "link").text = f"{site}/radar"
    ET.SubElement(channel, "description").text = (
        "Confirmed domain-scoped security threats from Cat-Egory (CC0 1.0 public domain). "
        "Addresses are defanged in titles; links point to Cat-Egory warning pages."
    )
    ET.SubElement(channel, "language").text = "en"
    if items:
        ET.SubElement(channel, "lastBuildDate").text = format_datetime(items[0][3].astimezone(UTC), usegmt=True)

    for domain, types, matched_brand, first_seen, confirmed_by in items:
        item = ET.SubElement(channel, "item")
        safe_name = defang(domain)
        label = ", ".join(types)
        brand_note = f" ({matched_brand})" if matched_brand else ""
        ET.SubElement(item, "title").text = f"{safe_name} — {label}{brand_note}"
        ET.SubElement(item, "link").text = f"{site}/domain/{domain}"
        guid = ET.SubElement(item, "guid", isPermaLink="false")
        guid.text = f"cat-egory:threat:{domain}:{int(first_seen.timestamp())}"
        ET.SubElement(item, "pubDate").text = format_datetime(first_seen.astimezone(UTC), usegmt=True)
        ET.SubElement(item, "description").text = (
            f"Confirmed threat on {safe_name}: {label}{brand_note}. "
            f"Confirmed by: {confirmed_by}. License: CC0 1.0."
        )
        for t in types:
            ET.SubElement(item, "category").text = t

    xml_bytes = b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(rss, encoding="utf-8") + b"\n"
    etag = _etag(xml_bytes)
    headers = {"ETag": etag, "Cache-Control": "public, max-age=300"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    body = b"" if request.method == "HEAD" else xml_bytes
    return Response(body, media_type="application/rss+xml; charset=utf-8", headers=headers)


# ----------------------------------------------------------------------------- MISP feed


def _misp_days(session: Session, now: datetime) -> dict[str, list]:
    """Group the last MISP_DAYS days of public own threats by UTC calendar date (YYYY-MM-DD)."""
    cutoff = (now - timedelta(days=MISP_DAYS)).replace(hour=0, minute=0, second=0, microsecond=0)
    rows = session.execute(
        _public_own_threats()
        .where(ThreatIntelligence.first_seen >= cutoff)
        .order_by(ThreatIntelligence.first_seen.desc(), Domain.normalized_domain, ThreatIntelligence.threat_type)
    ).all()
    by_day: dict[str, list] = {}
    for r in rows:
        day_str = r.first_seen.astimezone(UTC).date().isoformat()
        by_day.setdefault(day_str, []).append(r)
    return by_day


def _misp_event_meta(day_str: str, rows: list) -> dict:
    latest = max((r.last_seen or r.first_seen for r in rows), default=datetime.now(UTC))
    return {
        "Orgc": {"name": MISP_ORG_NAME, "uuid": MISP_ORG_UUID},
        "Tag": MISP_TAGS,
        "info": f"Cat-Egory confirmed domain threats ({day_str})",
        "date": day_str,
        "timestamp": str(int(latest.astimezone(UTC).timestamp())),
        "threat_level_id": "2",
        "analysis": "2",
        "attribute_count": len({(r.normalized_domain, str(r.threat_type)) for r in rows}),
    }


@router.get(
    "/feeds/misp/manifest.json",
    tags=["feeds"],
    summary="MISP feed manifest (last 30 days of confirmed threats, CC0 1.0)",
)
@router.head("/feeds/misp/manifest.json", include_in_schema=False)
def misp_manifest(request: Request, session: Session = Depends(get_session)) -> Response:
    by_day = _misp_days(session, datetime.now(UTC))
    manifest = {
        _misp_event_uuid(day_str): _misp_event_meta(day_str, rows)
        for day_str, rows in sorted(by_day.items(), reverse=True)
    }
    body = json.dumps(manifest, ensure_ascii=False, separators=(",", ":")).encode()
    etag = _etag(body)
    headers = {"ETag": etag, "Cache-Control": "public, max-age=900"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(b"" if request.method == "HEAD" else body, media_type="application/json", headers=headers)


@router.get(
    "/feeds/misp/{event_uuid}.json",
    tags=["feeds"],
    summary="One MISP feed event (one day of confirmed threats, CC0 1.0)",
)
@router.head("/feeds/misp/{event_uuid}.json", include_in_schema=False)
def misp_event(event_uuid: str, request: Request, session: Session = Depends(get_session)) -> Response:
    try:
        normalized_uuid = str(uuid.UUID(event_uuid))
    except ValueError as exc:
        raise ApiError(404, "not_found", "unknown MISP event") from exc

    now = datetime.now(UTC)
    today = now.date()
    matched_day: date | None = None
    for delta in range(MISP_DAYS + 1):
        candidate = today - timedelta(days=delta)
        if _misp_event_uuid(candidate.isoformat()) == normalized_uuid:
            matched_day = candidate
            break
    if matched_day is None:
        raise ApiError(404, "not_found", "unknown or expired MISP event")

    day_start = datetime(matched_day.year, matched_day.month, matched_day.day, tzinfo=UTC)
    day_end = day_start + timedelta(days=1)
    rows = session.execute(
        _public_own_threats()
        .where(ThreatIntelligence.first_seen >= day_start, ThreatIntelligence.first_seen < day_end)
        .order_by(Domain.normalized_domain, ThreatIntelligence.threat_type)
    ).all()
    if not rows:
        raise ApiError(404, "not_found", "no confirmed threats for this MISP event")

    day_str = matched_day.isoformat()
    meta = _misp_event_meta(day_str, rows)
    claimed = _claimed_brands(session, {r.domain_id for r in rows})
    types_by_domain: dict[int, set[str]] = {}
    for r in rows:
        types_by_domain.setdefault(r.domain_id, set()).add(str(r.threat_type))
    seen_attrs: set[tuple[str, str]] = set()
    attributes = []
    for r in rows:
        key = (r.normalized_domain, str(r.threat_type))
        if key in seen_attrs:
            continue
        seen_attrs.add(key)
        brand = brand_of(r.normalized_domain, claimed.get(r.domain_id), types=types_by_domain[r.domain_id])
        by = "person" if r.slug == REVIEW_SOURCE else "page-analysis"
        comment = f"{r.threat_type} ({by})" + (f" — brand: {brand}" if brand else "")
        attributes.append(
            {
                "uuid": _misp_attr_uuid(day_str, r.normalized_domain, str(r.threat_type)),
                "type": "domain",
                "category": "Network activity",
                "value": r.normalized_domain,
                "to_ids": bool(r.is_active),
                "timestamp": str(int(r.first_seen.astimezone(UTC).timestamp())),
                "comment": comment,
                "Tag": [{"name": f"cat-egory:threat={r.threat_type}"}],
            }
        )

    event_doc = {
        "Event": {
            "uuid": normalized_uuid,
            "info": meta["info"],
            "date": day_str,
            "timestamp": meta["timestamp"],
            "published": True,
            "threat_level_id": meta["threat_level_id"],
            "analysis": meta["analysis"],
            "Orgc": meta["Orgc"],
            "Tag": meta["Tag"],
            "Attribute": attributes,
        }
    }
    body = json.dumps(event_doc, ensure_ascii=False, separators=(",", ":")).encode()
    etag = _etag(body)
    headers = {"ETag": etag, "Cache-Control": "public, max-age=900"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(b"" if request.method == "HEAD" else body, media_type="application/json", headers=headers)
