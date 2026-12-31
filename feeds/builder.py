"""Feed generation.

Outputs (per content category and per security-threat category, plus combined files):

* ``<category>.txt``    one domain per line, every domain whose **main** category it is (secondary categories are
                        only in all.csv / all.json)
* ``<category>.hosts``  ``0.0.0.0 domain`` (hosts-file blockers, Pi-hole)
* ``<category>.rpz``    DNS Response Policy Zone (BIND/Unbound/PowerDNS); answers NXDOMAIN for domain + subdomains
* ``all.csv`` / ``all.json``  every published domain with its categories
* ``rpz``               (served name) = ``security.rpz``: every domain with an active domain-scoped threat
  record (single reported URLs are not in domain feeds: blocking them would block the whole host)

* ``threats.csv`` / ``threats.json``  the threat dataset: every domain-scoped threat we confirmed, active or
  expired, with dates and how it was confirmed (withdrawn false positives are left out)

Every file carries title, version, last-modified, taxonomy version, licence and attribution. Only published
domains (see ``backend.app.publication``) are included. Content categories (and the family profile, which mixes
them in) are CC BY 4.0. Our own threat confirmations (a reviewer's, or Octryx's page evidence) are dedicated to
the public domain under CC0 1.0, so block-list tools can take them without attribution terms: the threat lists,
``security.rpz``, ``profile-security`` and the threat dataset. Third-party threat data is never mixed in.

A build writes a new release only for files whose content changed (SHA-256 compared with the latest release).
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import Integer, cast, func, select
from sqlalchemy.orm import Session

from classification.engine import OWN_THREAT_SOURCES, REVIEW_SOURCE
from classification.taxonomy import Taxonomy
from crawler.storage import StorageError
from database.models import DataSource, Domain, DomainCategory, FeedRelease, ThreatIntelligence
from database.publication import OWN_DATA_LICENSE, publishable
from threats.records import domain_scoped, listed

log = logging.getLogger("category.feeds")
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
ATTRIBUTION = "Cat-egory contributors"
THREAT_LICENSE = "CC0-1.0"
LICENSE_URLS = {OWN_DATA_LICENSE: LICENSE_URL, THREAT_LICENSE: "https://creativecommons.org/publicdomain/zero/1.0/"}
FEED_NAME_RE = re.compile(r"^[a-z0-9-]+\.(txt|hosts|rpz|adblock|csv|json)$")
MEDIA_TYPES = {"txt": "text/plain; charset=utf-8", "hosts": "text/plain; charset=utf-8",
               "rpz": "text/dns; charset=utf-8", "adblock": "text/plain; charset=utf-8",
               "csv": "text/csv; charset=utf-8", "json": "application/json"}
# Ready-made lists for routers and DNS filters (the /integrations page). Every profile also blocks all threats.
# Family focuses on child and household safety; Business adds piracy for workplace compliance policies.
FAMILY_CATEGORIES = ("adult-content", "gambling", "illegal-gambling", "illegal-drugs", "violence", "weapons",
                     "hate-and-discrimination", "proxy-services")
BUSINESS_CATEGORIES = (*FAMILY_CATEGORIES, "piracy")
PROFILES = {"profile-security": ("security threats", ()), "profile-family": ("family filter", FAMILY_CATEGORIES),
            "profile-business": ("business filter", BUSINESS_CATEGORIES)}
RPZ_ORIGIN = "rpz.cat-egory."
THREAT_SOURCES = OWN_THREAT_SOURCES  # threat records we may redistribute under our own licence


@dataclass
class FeedFile:
    name: str
    body: bytes
    records: int
    license: str = OWN_DATA_LICENSE

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.body).hexdigest()


@dataclass
class Meta:
    version: str
    generated_at: datetime
    taxonomy_version: str
    homepage: str = "https://cat-egory.org/feeds"

    def comments(self, title: str, records: int, prefix: str = "#", license: str = OWN_DATA_LICENSE) -> str:
        credit = (f"Attribution: {ATTRIBUTION}" if license == OWN_DATA_LICENSE
                  else "Attribution: not required (public domain); a mention of Cat-egory is appreciated")
        return "\n".join(f"{prefix} {line}" for line in (
            f"Title: Cat-egory - {title}", f"Version: {self.version}",
            f"Last-Modified: {self.generated_at.isoformat(timespec='seconds')}",
            # read by AdGuard, uBlock Origin and Pi-hole front ends: where the list lives, how often to fetch it
            f"Homepage: {self.homepage}", "Expires: 1 day",
            f"Taxonomy: {self.taxonomy_version}", f"License: {license} ({LICENSE_URLS[license]})",
            credit, f"Entries: {records}",
        )) + "\n"


# ----------------------------------------------------------------------------- data


def published_rows(session: Session) -> list[tuple[str, str, list[str], float | None, str, datetime]]:
    rows = session.execute(
        select(Domain.normalized_domain, Domain.primary_category_id, Domain.secondary_categories, Domain.confidence,
               Domain.classification_status, Domain.updated_at)
        .where(listed(), Domain.primary_category_id.is_not(None)).order_by(Domain.normalized_domain)
    ).all()
    return [(d, p, list(s or []), float(c) if c is not None else None, str(st), u) for d, p, s, c, st, u in rows]


def category_members(session: Session) -> dict[str, list[str]]:
    """Domains per content category, by their **main** category only. Secondary categories stay in all.csv/all.json
    and the API: in a list they made allow and block rules too blunt (a bank's annual-report page put it in "news",
    a brewer's corporate site in "alcohol", the state arms maker in "weapons")."""
    members: dict[str, list[str]] = {}
    for category_id, domain in session.execute(
        select(DomainCategory.category_id, Domain.normalized_domain)
        .join(Domain, Domain.id == DomainCategory.domain_id)
        .where(DomainCategory.valid_to.is_(None), DomainCategory.is_primary, listed())
        .order_by(Domain.normalized_domain)
    ):
        members.setdefault(category_id, []).append(domain)
    return members


def threat_members(session: Session) -> dict[str, list[str]]:
    members: dict[str, list[str]] = {}
    for threat, domain in session.execute(
        select(ThreatIntelligence.threat_type, Domain.normalized_domain)
        .join(Domain, Domain.id == ThreatIntelligence.domain_id)
        .join(DataSource, DataSource.id == ThreatIntelligence.source_id)
        .where(ThreatIntelligence.is_active, Domain.is_active, publishable(), DataSource.slug.in_(THREAT_SOURCES),
               domain_scoped())  # a phishing page on a hacked site must not block the whole site
        .distinct().order_by(Domain.normalized_domain)
    ):
        members.setdefault(str(threat), []).append(domain)
    return members


def profiles_blocking(session: Session, domain: Domain, *, adtech: bool = False) -> list[str]:
    """The ready-made profiles that block this one site, by the same rules as the files (AdGuard and RPZ: a listed name
    covers its subdomains). The files are up to an hour older."""
    labels, top = domain.normalized_domain.split("."), domain.registrable_domain.count(".") + 1
    names = [".".join(labels[i:]) for i in range(len(labels) - top + 1)] or [domain.normalized_domain]
    threat = session.scalar(
        select(ThreatIntelligence.id).join(Domain, Domain.id == ThreatIntelligence.domain_id)
        .join(DataSource, DataSource.id == ThreatIntelligence.source_id)
        .where(Domain.normalized_domain.in_(names), ThreatIntelligence.is_active, Domain.is_active, publishable(),
               DataSource.slug.in_(THREAT_SOURCES), domain_scoped()).limit(1)) is not None
    content = set(session.scalars(
        select(DomainCategory.category_id).join(Domain, Domain.id == DomainCategory.domain_id)
        .where(Domain.normalized_domain.in_(names), DomainCategory.valid_to.is_(None), DomainCategory.is_primary, listed())))
    out = [name for name, (_, categories) in PROFILES.items() if threat or content & set(categories)]
    if adtech:
        from backend.app.adtech import DNS_PROFILE, blocked_by

        if threat or blocked_by(session, domain.registrable_domain, names):
            out.append(DNS_PROFILE[0])
    return out


DATASET_COLUMNS = ["domain", "threat_type", "status", "first_seen", "last_seen", "ended_at", "ended_reason",
                   "confirmed_by"]


def threat_dataset_rows(session: Session) -> list[dict]:
    """Every domain-scoped threat we confirmed that is still active or expired with its site. Withdrawn records
    (a reviewer's mistake, a cleaned site a person cleared) are left out: a false positive is not threat data.
    ``last_seen`` is a date, so the daily re-scans of live sites do not produce a release every hour."""
    rows = []
    for threat, domain, active, first, last, ended, raw, slug in session.execute(
        select(ThreatIntelligence.threat_type, Domain.normalized_domain, ThreatIntelligence.is_active,
               ThreatIntelligence.first_seen, ThreatIntelligence.last_seen, ThreatIntelligence.deactivated_at,
               ThreatIntelligence.raw, DataSource.slug)
        .join(Domain, Domain.id == ThreatIntelligence.domain_id)
        .join(DataSource, DataSource.id == ThreatIntelligence.source_id)
        .where(Domain.is_active, publishable(), DataSource.slug.in_(THREAT_SOURCES), domain_scoped())
        .order_by(Domain.normalized_domain, ThreatIntelligence.threat_type, ThreatIntelligence.first_seen)
    ):
        raw = raw or {}
        if not active and not raw.get("expired_at"):
            continue  # withdrawn
        rows.append({"domain": domain, "threat_type": str(threat), "status": "active" if active else "expired",
                     "first_seen": first.astimezone(UTC).isoformat(timespec="seconds"),
                     "last_seen": last.astimezone(UTC).date().isoformat(),
                     "ended_at": None if active or ended is None else ended.astimezone(UTC).isoformat(timespec="seconds"),
                     "ended_reason": None if active else raw.get("expired_reason", "unreachable"),
                     "confirmed_by": "person" if slug == REVIEW_SOURCE else "page-analysis"})
    return rows


# ----------------------------------------------------------------------------- formats
# Domains are normalised ASCII (a-z 0-9 - _ .), so they cannot inject CSV formulas, zone directives or
# extra lines. Free text (descriptions, model claims) is never written to feeds.


def txt(meta: Meta, title: str, domains: list[str], license: str = OWN_DATA_LICENSE) -> bytes:
    return (meta.comments(title, len(domains), license=license) + "".join(f"{d}\n" for d in domains)).encode()


def hosts(meta: Meta, title: str, domains: list[str], license: str = OWN_DATA_LICENSE) -> bytes:
    return (meta.comments(title, len(domains), license=license) + "".join(f"0.0.0.0 {d}\n" for d in domains)).encode()


def rpz(meta: Meta, title: str, domains: list[str], license: str = OWN_DATA_LICENSE) -> bytes:
    serial = meta.generated_at.strftime("%Y%m%d") + meta.version.rsplit(".", 1)[-1].zfill(2)[-2:]
    head = (f"$TTL 300\n$ORIGIN {RPZ_ORIGIN}\n"
            f"@ SOA localhost. hostmaster.localhost. ({serial} 3600 600 86400 300)\n@ NS localhost.\n")
    body = "".join(f"{d} CNAME .\n*.{d} CNAME .\n" for d in domains)
    return (meta.comments(title, len(domains), prefix=";", license=license) + head + body).encode()


def adblock(meta: Meta, title: str, domains: list[str], license: str = OWN_DATA_LICENSE) -> bytes:
    """AdGuard Home / uBlock syntax: ``||example.com^`` also covers every subdomain."""
    return (meta.comments(title, len(domains), prefix="!", license=license)
            + "".join(f"||{d}^\n" for d in domains)).encode()


FORMATS = {"txt": txt, "hosts": hosts, "rpz": rpz, "adblock": adblock}
EXACT_FORMATS = frozenset({"txt", "hosts"})  # block only the names they spell, not the subdomains


def list_files(meta: Meta, name: str, title: str, domains: list[str], license: str = OWN_DATA_LICENSE,
               exact: list[str] | None = None) -> list[FeedFile]:
    """The four files of one list. ``exact``: the names for the formats that do not cover subdomains, when they
    differ (backend/app/adtech.py ``blocks``)."""
    files = []
    for ext, fmt in FORMATS.items():
        names = exact if exact is not None and ext in EXACT_FORMATS else domains
        files.append(FeedFile(f"{name}.{ext}", fmt(meta, title, names, license), len(names), license))
    return files


def csv_all(meta: Meta, rows) -> bytes:
    buf = io.StringIO()
    buf.write(meta.comments("all domains", len(rows)))
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["domain", "primary_category", "secondary_categories", "confidence", "status", "last_updated"])
    for d, primary, secondary, confidence, status, updated in rows:
        writer.writerow([d, primary, "|".join(secondary), "" if confidence is None else f"{confidence:.3f}", status,
                         updated.isoformat(timespec="seconds")])
    return buf.getvalue().encode()


def json_all(meta: Meta, rows) -> bytes:
    doc = {
        "meta": {"title": "Cat-egory - all domains", "version": meta.version,
                 "last_modified": meta.generated_at.isoformat(timespec="seconds"),
                 "taxonomy_version": meta.taxonomy_version, "license": OWN_DATA_LICENSE, "license_url": LICENSE_URL,
                 "attribution": ATTRIBUTION, "entries": len(rows)},
        "domains": [{"domain": d, "primary_category": p, "secondary_categories": s, "confidence": c, "status": st,
                     "last_updated": u.isoformat(timespec="seconds")} for d, p, s, c, st, u in rows],
    }
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode()


# ----------------------------------------------------------------------------- build


def csv_threats(meta: Meta, rows: list[dict]) -> bytes:
    buf = io.StringIO()
    buf.write(meta.comments("threat dataset", len(rows), license=THREAT_LICENSE))
    writer = csv.DictWriter(buf, fieldnames=DATASET_COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows({k: ("" if v is None else v) for k, v in r.items()} for r in rows)
    return buf.getvalue().encode()


def json_threats(meta: Meta, rows: list[dict]) -> bytes:
    doc = {"meta": {"title": "Cat-egory - threat dataset", "version": meta.version,
                    "last_modified": meta.generated_at.isoformat(timespec="seconds"), "license": THREAT_LICENSE,
                    "license_url": LICENSE_URLS[THREAT_LICENSE], "entries": len(rows),
                    "notes": "Domain-scoped threats confirmed by a Cat-egory reviewer (confirmed_by=person) or proven on "
                             "the page by Octryx or our page-proof detector (page-analysis). status=expired: the site was "
                             "gone or taken down for 14 days. Withdrawn false positives are not included."},
           "threats": rows}
    return json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode()


def next_version(session: Session, now: datetime) -> str:
    prefix = now.strftime("%Y.%m.%d")
    # as numbers: compared as text, ".9" sorts after ".10" and the eleventh release of a day collides with the tenth
    latest = session.scalar(select(func.max(cast(func.split_part(FeedRelease.version, ".", 4), Integer)))
                            .where(FeedRelease.version.like(f"{prefix}.%")))
    return f"{prefix}.{(latest or 0) + 1}"


def adtech_files(session: Session, meta: Meta, every_threat: list[str]) -> list[FeedFile]:
    """The Türkiye ad and tracker lists (backend/app/adtech.py): names the automatic pipeline (adtech_auto.py) or a
    person listed, CC0 like the threat lists. ``profile-dns`` adds the security threats, so one subscription blocks
    ads, trackers and threats. The txt and hosts files spell out every host sites load; the other two need only the
    names above them."""
    from backend.app.adtech import DNS_PROFILE, FEEDS, listed_names

    names, exact = listed_names(session), listed_names(session, exact=True)
    files = []
    for feed, (title, _) in FEEDS.items():
        files += list_files(meta, feed, title, names[feed], THREAT_LICENSE, exact[feed])
    dns_name, dns_title = DNS_PROFILE
    together, together_exact = (sorted(set(every_threat).union(*n.values())) for n in (names, exact))
    return files + list_files(meta, dns_name, dns_title, together, THREAT_LICENSE, together_exact)


def mobile_files(session: Session, meta: Meta) -> list[FeedFile]:
    """Dangers to phones (threats/mobile.py): confirmed threats that hand out an Android app, and names that deliver an
    exploit kit. Sites that were only broken into are not in it."""
    from threats.mobile import LIST_NAME, mobile_rows

    rows = mobile_rows(session)
    buf = io.StringIO()
    buf.write(meta.comments("mobile threats", len(rows), license=THREAT_LICENSE))
    writer = csv.DictWriter(buf, fieldnames=["domain", "danger", "family", "first_seen", "last_seen"], lineterminator="\n")
    writer.writeheader()
    writer.writerows({k: v or "" for k, v in r.items()} for r in rows)
    return [*list_files(meta, LIST_NAME, "mobile threats", [r["domain"] for r in rows], THREAT_LICENSE),
            FeedFile(f"{LIST_NAME}.csv", buf.getvalue().encode(), len(rows), THREAT_LICENSE)]


def render(session: Session, taxonomy: Taxonomy, meta: Meta, *, adtech: bool = False,
           mobile: bool = False) -> list[FeedFile]:
    rows = published_rows(session)
    files = [FeedFile("all.csv", csv_all(meta, rows), len(rows)), FeedFile("all.json", json_all(meta, rows), len(rows))]
    members = category_members(session)
    for cid in taxonomy.assignable_ids("content"):
        domains = members.get(cid, [])
        title = taxonomy.get(cid).name
        files += list_files(meta, cid, title, domains)
    threats = threat_members(session)
    every_threat = sorted({d for ds in threats.values() for d in ds})
    for cid in taxonomy.assignable_ids("risk"):
        domains = threats.get(cid, [])
        title = taxonomy.get(cid).name
        files += list_files(meta, cid, title, domains, THREAT_LICENSE)
    files.append(FeedFile("security.rpz", rpz(meta, "security threats", every_threat, THREAT_LICENSE),
                          len(every_threat), THREAT_LICENSE))
    for name, (title, categories) in PROFILES.items():
        domains = sorted(set(every_threat).union(*(members.get(c, []) for c in categories)))
        files += list_files(meta, name, title, domains, THREAT_LICENSE if not categories else OWN_DATA_LICENSE)
    if adtech:
        files += adtech_files(session, meta, every_threat)
    if mobile:
        files += mobile_files(session, meta)
    dataset = threat_dataset_rows(session)
    files += [FeedFile("threats.csv", csv_threats(meta, dataset), len(dataset), THREAT_LICENSE),
              FeedFile("threats.json", json_threats(meta, dataset), len(dataset), THREAT_LICENSE)]
    return files


def _content_hash(body: bytes) -> str:
    """Hash without the metadata header, so an unchanged domain list does not produce a new release. The licence
    line stays in: a licence change must reach the published files."""
    lines = [ln for ln in body.split(b"\n")
             if not ln.startswith((b"#", b";", b"!", b"@ SOA")) or b" License: " in ln]
    if body.startswith(b"{"):
        doc = json.loads(body)
        doc["meta"] = {"license": (doc.get("meta") or {}).get("license")}
        return hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()
    return hashlib.sha256(b"\n".join(lines)).hexdigest()


def build(session: Session, store, taxonomy: Taxonomy, *, now: datetime | None = None, adtech: bool = False,
          mobile: bool = False,
          homepage: str | None = None) -> list[FeedRelease]:
    """Render all feeds and store the ones whose domain content changed. Returns the new releases. ``adtech`` adds
    the Türkiye ad and tracker lists (setting ``adtech_lists``), ``mobile`` the mobile threats (``mobile_threats_list``)."""
    now = now or datetime.now(UTC)
    meta = Meta(version=next_version(session, now), generated_at=now, taxonomy_version=taxonomy.version)
    if homepage:
        meta.homepage = homepage
    latest = {r.feed: r for r in session.scalars(
        select(FeedRelease).where(FeedRelease.id.in_(select(func.max(FeedRelease.id)).group_by(FeedRelease.feed))))}
    previous_hashes: dict[str, str] = {}
    for name, release in latest.items():
        if release.content_sha256:
            previous_hashes[name] = release.content_sha256
            continue
        try:
            previous_hashes[name] = _content_hash(store.get(release.object_key))
        except Exception:  # noqa: BLE001 - missing object -> rebuild that feed
            log.warning("previous feed object unreadable", extra={"feed": name, "key": release.object_key})
    created = []
    for f in render(session, taxonomy, meta, adtech=adtech, mobile=mobile):
        digest = _content_hash(f.body)
        if previous_hashes.get(f.name) == digest:
            continue
        key = f"feeds/{meta.version}/{f.name}"
        store.put(key, f.body, MEDIA_TYPES[f.name.rsplit(".", 1)[-1]])
        release = FeedRelease(feed=f.name, version=meta.version, license=f.license,
                              taxonomy_version=taxonomy.version, record_count=f.records, sha256=f.sha256,
                              content_sha256=digest, object_key=key, generated_at=now)
        session.add(release)
        created.append(release)
    session.flush()
    return created


def purge_old_feeds(session: Session, store, *, older_than_days: int = 90, now: datetime | None = None,
                    limit: int = 500) -> int:
    """Delete feed releases older than ``older_than_days`` (objects first, then rows), always keeping the latest
    release of every feed. Returns how many rows were removed."""
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(days=older_than_days)
    latest_ids = select(func.max(FeedRelease.id)).group_by(FeedRelease.feed)
    old = session.scalars(
        select(FeedRelease)
        .where(FeedRelease.generated_at < cutoff, FeedRelease.id.not_in(latest_ids))
        .order_by(FeedRelease.generated_at)
        .limit(limit)
    ).all()
    purged = 0
    for release in old:
        try:
            store.delete(release.object_key)
        except KeyError:
            pass
        except StorageError as exc:
            if exc.code not in ("NoSuchKey", "404", "NotFound"):
                raise
        session.delete(release)
        purged += 1
    return purged
