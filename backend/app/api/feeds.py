"""Feed download endpoints. Files are pre-built (``category.feeds.build``) and served from the object store."""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from email.utils import format_datetime

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from classification.taxonomy import default_taxonomy
from common.config import get_settings
from crawler.storage import StorageError
from database.models import DataSource, Domain, DomainCategory, FeedRelease, SourceLicense, ThreatIntelligence
from database.publication import OWN_DATA_LICENSE, publishable
from database.session import get_session
from feeds.builder import (
    BUSINESS_CATEGORIES,
    EXACT_FORMATS,
    FAMILY_CATEGORIES,
    FEED_NAME_RE,
    FORMATS,
    MEDIA_TYPES,
    THREAT_LICENSE,
    THREAT_SOURCES,
    Meta,
)
from threats.records import domain_scoped, listed

from .. import demand
from ..demand import record_feed
from ..deps import Principal, get_principal, get_redis, rate_limit
from ..errors import ApiError

router = APIRouter(prefix="/api/v1/feeds", tags=["feeds"], dependencies=[Depends(rate_limit("read"))])
ALIASES = {"rpz": "security.rpz", "all-domains.csv": "all.csv", "all-domains.json": "all.json"}
_MISSING_CODES = frozenset({"NoSuchKey", "404", "NotFound"})


def read_object(store, key: str, *, missing_message: str = "stored object not found") -> bytes:
    """Read an object from storage, turning missing/unavailable objects into clean API errors."""
    try:
        return store.get(key)
    except KeyError as exc:
        raise ApiError(404, "not_found", missing_message) from exc
    except StorageError as exc:
        if exc.code in _MISSING_CODES:
            raise ApiError(404, "not_found", missing_message) from exc
        raise ApiError(503, "storage_unavailable", "object storage is temporarily unavailable") from exc


def get_feed_store():
    from crawler.storage import S3Store

    return S3Store(get_settings())


class FeedOut(BaseModel):
    name: str
    url: str
    version: str
    records: int
    sha256: str
    license: str
    taxonomy_version: str
    generated_at: str


def _latest(session: Session):
    ids = select(func.max(FeedRelease.id)).group_by(FeedRelease.feed)
    return session.scalars(select(FeedRelease).where(FeedRelease.id.in_(ids)).order_by(FeedRelease.feed))


@router.get("", response_model=list[FeedOut], summary="Index of available feeds (latest versions)")
def index(response: Response, session: Session = Depends(get_session)) -> list[FeedOut]:
    response.headers["Cache-Control"] = "public, max-age=300"
    return [FeedOut(name=r.feed, url=f"/api/v1/feeds/{r.feed}", version=r.version, records=r.record_count,
                    sha256=r.sha256, license=r.license, taxonomy_version=r.taxonomy_version,
                    generated_at=r.generated_at.isoformat()) for r in _latest(session)]


_MAX_CUSTOM_CATS = 25


def _active_own_threat_domains(session: Session) -> set[str]:
    return set(
        session.scalars(
            select(Domain.normalized_domain)
            .join(ThreatIntelligence, ThreatIntelligence.domain_id == Domain.id)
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
        ).all()
    )


def _collect_custom_domains(session: Session, cats: str, security: bool, ads: bool = False,
                            trackers: bool = False, exact: bool = False) -> tuple[list[str], list[str], bool]:
    """Validate category ids and return ``(sorted_domains, canonical_requested_cats, has_content_cats)``.
    ``ads`` / ``trackers`` add the Türkiye ad and tracker lists (backend/app/adtech.py) once they are published,
    with every host spelled out for the formats that do not cover subdomains (``exact``)."""
    tax = default_taxonomy()
    valid_content = set(tax.assignable_ids("content"))
    valid_risk = set(tax.assignable_ids("risk"))
    requested = sorted({c.strip().lower() for c in cats.split(",") if c.strip()})
    if len(requested) > _MAX_CUSTOM_CATS:
        raise ApiError(422, "too_many_categories", f"at most {_MAX_CUSTOM_CATS} categories per custom list")
    unknown = [c for c in requested if c not in valid_content and c not in valid_risk]
    if unknown:
        raise ApiError(422, "invalid_category", f"unknown category id(s): {', '.join(unknown)}")
    if not requested and not security and not ads and not trackers:
        raise ApiError(422, "empty_selection", "select at least one category, security, ads or trackers")
    if (ads or trackers) and not get_settings().adtech_lists:
        raise ApiError(422, "not_published", "the ad and tracker lists are not published yet")

    content_cats = [c for c in requested if c in valid_content]
    risk_cats = [c for c in requested if c in valid_risk]
    domains: set[str] = set()
    if security:
        domains |= _active_own_threat_domains(session)
    elif risk_cats:
        domains |= set(
            session.scalars(
                select(Domain.normalized_domain)
                .join(ThreatIntelligence, ThreatIntelligence.domain_id == Domain.id)
                .join(DataSource, DataSource.id == ThreatIntelligence.source_id)
                .join(SourceLicense, SourceLicense.id == DataSource.license_id)
                .where(
                    ThreatIntelligence.is_active,
                    ThreatIntelligence.threat_type.in_(risk_cats),
                    SourceLicense.redistribution_allowed,
                    DataSource.slug.in_(THREAT_SOURCES),
                    domain_scoped(),
                    Domain.is_active,
                    publishable(),
                )
            ).all()
        )
    if content_cats:
        domains |= set(
            session.scalars(
                select(Domain.normalized_domain)
                .join(DomainCategory, DomainCategory.domain_id == Domain.id)
                .where(
                    DomainCategory.valid_to.is_(None),
                    DomainCategory.is_primary,
                    DomainCategory.category_id.in_(content_cats),
                    listed(),
                )
            ).all()
        )
    if ads or trackers:
        from ..adtech import listed_names

        names = listed_names(session, exact=exact)
        domains |= set(names["tr-ads"] if ads else []) | set(names["tr-trackers"] if trackers else [])
    return sorted(domains), requested, bool(content_cats)


def _render_custom(session: Session, fmt: str, cats: str, security: bool, ads: bool = False,
                   trackers: bool = False) -> tuple[bytes, str]:
    if fmt not in FORMATS:
        raise ApiError(404, "not_found", "unsupported format (use txt, hosts, rpz or adblock)")
    ordered, requested, has_content = _collect_custom_domains(session, cats, security, ads, trackers,
                                                              exact=fmt in EXACT_FORMATS)
    tax = default_taxonomy()
    now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    parts = (["security"] if security else []) + (["ads"] if ads else []) + (["trackers"] if trackers else []) + requested
    title = f"custom profile ({', '.join(parts)})"
    lic = OWN_DATA_LICENSE if has_content else THREAT_LICENSE
    meta = Meta(version=f"{now.strftime('%Y.%m.%d')}.1", generated_at=now, taxonomy_version=tax.version)
    body = FORMATS[fmt](meta, title, ordered, license=lic)
    etag = f'"{hashlib.sha256(body).hexdigest()}"'
    return body, etag


@router.get("/custom.{fmt}", summary="Dynamic custom block list combining selected categories (txt, hosts, rpz, adblock)")
def custom_feed(
    fmt: str,
    request: Request,
    cats: str = Query("", description="Comma-separated category IDs (e.g. adult-content,gambling,social-media)"),
    security: bool = Query(True, description="Include all confirmed CC0 security threats"),
    ads: bool = Query(False, description="Include the Türkiye ad list (tr-ads, CC0)"),
    trackers: bool = Query(False, description="Include the Türkiye tracker list (tr-trackers, CC0)"),
    session: Session = Depends(get_session),
    principal: Principal = Depends(get_principal),
    client=Depends(get_redis),
) -> Response:
    body, etag = _render_custom(session, fmt, cats, security, ads, trackers)
    record_feed(client, request, principal, f"custom.{fmt}")  # a valid request only (bad ones raised above)
    headers = {
        "ETag": etag,
        "Cache-Control": "public, max-age=900",
        "Content-Disposition": f'inline; filename="cat-egory-custom.{fmt}"',
    }
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(body, media_type=MEDIA_TYPES[fmt], headers=headers)


@router.head("/custom.{fmt}", include_in_schema=False)
def custom_feed_head(
    fmt: str,
    request: Request,
    cats: str = Query(""),
    security: bool = Query(True),
    ads: bool = Query(False),
    trackers: bool = Query(False),
    session: Session = Depends(get_session),
) -> Response:
    _, etag = _render_custom(session, fmt, cats, security, ads, trackers)
    headers = {"ETag": etag, "Cache-Control": "public, max-age=900", "Content-Type": MEDIA_TYPES[fmt]}
    return Response(status_code=304 if request.headers.get("if-none-match") == etag else 200, headers=headers)


_GUARD_PROFILES = {
    "security": (),
    "family": FAMILY_CATEGORIES,
    "business": BUSINESS_CATEGORIES,
}


GUARD_FEED_PREFIX = demand.GUARD_FEED_PREFIX  # the extension's syncs (the infographic keeps them apart)


def guard_label(profile: str, cats: str) -> str:
    return "custom" if cats.strip() else (profile.strip().lower() or "security")


def _render_guard(session: Session, profile: str = "security", cats: str = "", security: bool = True,
                  fmt: str = "prefixes") -> tuple[bytes, str]:
    """The extension's list. ``prefixes``: sorted 16-hex SHA-256 prefixes (Guard 0.2.x hashes each visited name);
    ``domains``: the names themselves, for Guard 0.3+, which hands them to the browser's own blocker
    (declarativeNetRequest) so a listed site is stopped before any request leaves. Both are the same public list
    (CC0 / CC BY 4.0); neither tells us what anyone visits."""
    if cats.strip():
        domains, _, has_content = _collect_custom_domains(session, cats, security)
        label = "custom"
        lic = OWN_DATA_LICENSE if has_content else THREAT_LICENSE
    else:
        p = profile.strip().lower() or "security"
        if p not in _GUARD_PROFILES:
            raise ApiError(422, "invalid_profile", "profile must be security, family or business")
        prof_cats = _GUARD_PROFILES[p]
        if prof_cats:
            domains, _, _ = _collect_custom_domains(session, ",".join(prof_cats), True)
            lic = OWN_DATA_LICENSE
        else:
            domains = sorted(_active_own_threat_domains(session))
            lic = THREAT_LICENSE
        label = p

    now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    payload = {"version": now.isoformat().replace("+00:00", "Z"), "profile": label, "license": lic}
    if fmt == "domains":
        names = sorted(set(domains))
        payload |= {"count": len(names), "domains": names}
    else:
        prefixes = sorted({hashlib.sha256(d.encode("ascii")).hexdigest()[:16] for d in domains})
        payload |= {"prefix_hex_len": 16, "count": len(prefixes), "prefixes": prefixes}
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    etag = f'"{hashlib.sha256(body).hexdigest()}"'
    return body, etag


@router.get("/guard.json", summary="Compact SHA-256 prefix index for zero-tracking browser extensions (supports profile/cats)")
def guard_index(
    request: Request,
    profile: str = Query("security", description="Built-in profile: security (default), family, or business"),
    cats: str = Query("", description="Optional comma-separated custom categories (overrides profile)"),
    security: bool = Query(True, description="Include all confirmed CC0 security threats when cats is set"),
    format: str = Query("prefixes", pattern="^(prefixes|domains)$",
                        description="prefixes: SHA-256 prefixes (Guard 0.2); domains: the names (Guard 0.3+)"),
    session: Session = Depends(get_session),
    principal: Principal = Depends(get_principal),
    client=Depends(get_redis),
) -> Response:
    body, etag = _render_guard(session, profile=profile, cats=cats, security=security, fmt=format)
    # The extension's hourly sync, counted like any list download (daily totals, never who): guard-<profile>.json
    record_feed(client, request, principal, f"guard-{guard_label(profile, cats)}.json")
    headers = {"ETag": etag, "Cache-Control": "public, max-age=900"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)


@router.head("/guard.json", include_in_schema=False)
def guard_index_head(
    request: Request,
    profile: str = Query("security"),
    cats: str = Query(""),
    security: bool = Query(True),
    format: str = Query("prefixes", pattern="^(prefixes|domains)$"),
    session: Session = Depends(get_session),
) -> Response:
    _, etag = _render_guard(session, profile=profile, cats=cats, security=security, fmt=format)
    headers = {"ETag": etag, "Cache-Control": "public, max-age=900", "Content-Type": "application/json"}
    return Response(status_code=304 if request.headers.get("if-none-match") == etag else 200, headers=headers)


@router.get("/{name}", summary="Download a feed (txt, hosts, rpz, csv, json). `rpz` = all security threats.",
            responses={200: {"content": {"text/plain": {}, "text/csv": {}, "application/json": {}}}})
def download(name: str, request: Request, session: Session = Depends(get_session),
             store=Depends(get_feed_store), principal: Principal = Depends(get_principal),
             client=Depends(get_redis)) -> Response:
    name = ALIASES.get(name, name)
    if not FEED_NAME_RE.match(name):
        raise ApiError(404, "not_found", "unknown feed name")
    release = session.scalar(select(FeedRelease).where(FeedRelease.feed == name).order_by(FeedRelease.id.desc()).limit(1))
    if release is None:
        raise ApiError(404, "not_found", "feed not built yet (or unknown category)")
    record_feed(client, request, principal, name)  # a real feed only (unknown names are 404 above)
    etag = f'"{release.sha256}"'
    headers = {"ETag": etag, "Cache-Control": "public, max-age=900", "X-Feed-Version": release.version,
               "Last-Modified": format_datetime(release.generated_at.astimezone(UTC), usegmt=True),
               "Content-Disposition": f'inline; filename="cat-egory-{name}"'}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    body = read_object(store, release.object_key, missing_message="feed file not found in storage")
    return Response(body, media_type=MEDIA_TYPES[name.rsplit(".", 1)[-1]], headers=headers)


@router.head("/{name}", include_in_schema=False)
def head(name: str, request: Request, session: Session = Depends(get_session)) -> Response:
    """Link checkers and uptime monitors ask with HEAD first: the same headers as a download, no body, not counted."""
    name = ALIASES.get(name, name)
    release = (session.scalar(select(FeedRelease).where(FeedRelease.feed == name).order_by(FeedRelease.id.desc()).limit(1))
               if FEED_NAME_RE.match(name) else None)
    if release is None:
        return Response(status_code=404)
    etag = f'"{release.sha256}"'
    headers = {"ETag": etag, "Cache-Control": "public, max-age=900", "X-Feed-Version": release.version,
               "Last-Modified": format_datetime(release.generated_at.astimezone(UTC), usegmt=True),
               "Content-Type": MEDIA_TYPES[name.rsplit(".", 1)[-1]]}
    return Response(status_code=304 if request.headers.get("if-none-match") == etag else 200, headers=headers)
