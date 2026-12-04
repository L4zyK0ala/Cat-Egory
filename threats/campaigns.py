"""Infrastructure pivoting and phishing-campaign clustering (4B).

Groups confirmed threats (and checks review candidates against confirmed threats) using signals already
recorded by the crawler on ``scan_results``:
- ``content_fingerprint`` (identical normalised page text — catches clones of the same phishing kit),
- non-CDN ``resolved_ips`` (shared origin server),
- non-shared DNS ``ns`` hostnames (dedicated bulletproof/actor nameservers).

Shared CDN IP ranges and mass-market registrar/DNS nameservers are excluded so unrelated domains never merge.
"""
from __future__ import annotations

import ipaddress
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from classification.engine import OWN_THREAT_SOURCES
from database.models import DataSource, DetectorVerdict, Domain, ScanResult, ThreatIntelligence
from threats.records import domain_scoped
from threats.usom import brand_of, defang

# Major shared CDN / PaaS IP ranges that host thousands of unrelated sites.
_SHARED_IP_NETS = tuple(
    ipaddress.ip_network(cidr)
    for cidr in (
        "104.16.0.0/12",     # Cloudflare
        "172.64.0.0/13",     # Cloudflare
        "188.114.96.0/20",   # Cloudflare
        "162.158.0.0/15",    # Cloudflare
        "108.162.192.0/18",  # Cloudflare
        "141.101.64.0/18",   # Cloudflare
        "190.93.240.0/20",   # Cloudflare
        "197.234.240.0/22",  # Cloudflare
        "198.41.128.0/17",   # Cloudflare
        "151.101.0.0/16",    # Fastly
        "185.199.108.0/22",  # GitHub Pages
        "76.76.21.0/24",     # Vercel
        "13.32.0.0/15",      # CloudFront
        "18.64.0.0/14",      # CloudFront
        "52.84.0.0/15",      # CloudFront
        "54.182.0.0/16",     # CloudFront
        "99.84.0.0/16",      # CloudFront
        "143.204.0.0/16",    # CloudFront
        "2606:4700::/32",    # Cloudflare IPv6
        "2a04:4e42::/32",    # Fastly IPv6
    )
)

# Mass-market DNS / registrar nameserver substrings that do not imply a shared operator.
_SHARED_NS_SUBSTRINGS = (
    "cloudflare.com",
    "domaincontrol.com",
    "registrar-servers.com",
    "dns-parking.com",
    "googledomains.com",
    "awsdns-",
    "azure-dns.",
    "nsone.net",
    "name-services.com",
    "hostinger.com",
    "wixdns.net",
    "wordpress.com",
    "squarespacedns.com",
    "shopify.com",
    "vercel-dns.com",
    "netlify.com",
    "digitalocean.com",
    "linode.com",
    "hetzner.com",
    "ovh.net",
    "gandi.net",
    "turkticaret.net",
    "natrohost.com",
    "guzel.net.tr",
    "isimtescil.net",
)


def is_shared_ip(raw: str) -> bool:
    try:
        addr = ipaddress.ip_address(str(raw).split("/")[0].strip())
    except ValueError:
        return True
    if not addr.is_global:
        return True
    return any(addr in net for net in _SHARED_IP_NETS)


def extract_ns_key(dns: dict | None) -> str | None:
    """Canonical sorted nameserver key if the domain uses dedicated (non-shared) nameservers."""
    if not isinstance(dns, dict):
        return None
    raw_ns = dns.get("ns") or dns.get("NS") or []
    if not isinstance(raw_ns, list):
        return None
    cleaned = sorted({str(x).strip().lower().rstrip(".") for x in raw_ns if x})
    if not cleaned:
        return None
    if any(any(sub in ns for sub in _SHARED_NS_SUBSTRINGS) for ns in cleaned):
        return None
    return ",".join(cleaned[:2])


def _pivot_keys(scan) -> list[tuple[str, str]]:
    """Return ``(kind, key)`` infrastructure/content pivot keys for a scan (a ScanResult, or a row with its
    content_fingerprint, resolved_ips and dns)."""
    keys: list[tuple[str, str]] = []
    if scan.content_fingerprint:
        keys.append(("content", scan.content_fingerprint))
    for raw_ip in scan.resolved_ips or []:
        ip_str = str(raw_ip).split("/")[0].strip()
        if ip_str and not is_shared_ip(ip_str):
            keys.append(("ip", ip_str))
    if ns_key := extract_ns_key(scan.dns):
        keys.append(("ns", ns_key))
    return keys


def _latest_scans(session: Session, domain_ids: set[int]) -> dict[int, ScanResult]:
    if not domain_ids:
        return {}
    sub = (
        select(ScanResult.domain_id, func.max(ScanResult.id).label("max_id"))
        .where(ScanResult.domain_id.in_(domain_ids), ScanResult.url_id.is_(None))
        .group_by(ScanResult.domain_id)
        .subquery()
    )
    rows = session.scalars(select(ScanResult).join(sub, ScanResult.id == sub.c.max_id)).all()
    return {s.domain_id: s for s in rows}


def _own_threats(session: Session, since: datetime, until: datetime | None = None):
    """(domain_id, name, type, first_seen) of active confirmed own threats first seen in [since, until)."""
    return session.execute(
        select(
            ThreatIntelligence.domain_id,
            Domain.normalized_domain,
            ThreatIntelligence.threat_type,
            ThreatIntelligence.first_seen,
        )
        .join(Domain, Domain.id == ThreatIntelligence.domain_id)
        .join(DataSource, DataSource.id == ThreatIntelligence.source_id)
        .where(
            ThreatIntelligence.is_active,
            ThreatIntelligence.first_seen >= since,
            *((ThreatIntelligence.first_seen < until,) if until else ()),
            DataSource.slug.in_(OWN_THREAT_SOURCES),
            domain_scoped(),
            Domain.is_active,
        )
    ).all()


def campaign_groups(session: Session, since: datetime, until: datetime, *, min_size: int = 2) -> list[set[int]]:
    """The threats first seen in [since, until) merged into separate groups: two domains are in one group when
    any chain of shared page text, origin IP or dedicated name servers links them (``threat_campaigns`` lists each
    shared key apart, so one domain can appear in several). Largest first; for counts such as the infographic's."""
    dids = {r[0] for r in _own_threats(session, since, until)}
    if not dids:
        return []
    parent = {d: d for d in dids}

    def root(d: int) -> int:
        while parent[d] != d:
            parent[d] = parent[parent[d]]
            d = parent[d]
        return d

    clusters: dict[tuple[str, str], list[int]] = {}
    for did, scan in _latest_scans(session, dids).items():
        for pk in _pivot_keys(scan):
            clusters.setdefault(pk, []).append(did)
    for members in clusters.values():
        for other in members[1:]:
            parent[root(other)] = root(members[0])
    groups: dict[int, set[int]] = {}
    for d in dids:
        groups.setdefault(root(d), set()).add(d)
    return sorted((g for g in groups.values() if len(g) >= min_size), key=len, reverse=True)


def threat_campaigns(
    session: Session,
    *,
    days: int = 30,
    min_size: int = 2,
    limit: int = 30,
) -> list[dict[str, Any]]:
    """Cluster active confirmed own threats sharing content fingerprint, origin IP, or dedicated NS."""
    rows = _own_threats(session, datetime.now(UTC) - timedelta(days=days))
    if not rows:
        return []

    by_domain: dict[int, dict[str, Any]] = {}
    for did, name, ttype, first_seen in rows:
        g = by_domain.setdefault(did, {"domain": name, "types": set(), "first_seen": first_seen})
        g["types"].add(str(ttype))
        if first_seen < g["first_seen"]:
            g["first_seen"] = first_seen

    dids = set(by_domain)
    scans = _latest_scans(session, dids)
    claimed = dict(
        session.execute(
            select(DetectorVerdict.domain_id, DetectorVerdict.signals["brand"].astext)
            .where(DetectorVerdict.domain_id.in_(dids), DetectorVerdict.positive)
            .order_by(DetectorVerdict.id)
        ).all()
    )

    clusters: dict[tuple[str, str], set[int]] = {}
    for did, scan in scans.items():
        for pk in _pivot_keys(scan):
            clusters.setdefault(pk, set()).add(did)

    out: list[dict[str, Any]] = []
    for (kind, key), members in clusters.items():
        if len(members) < min_size:
            continue
        brands = sorted(
            {
                b
                for did in members
                if (b := brand_of(by_domain[did]["domain"], claimed.get(did), types=by_domain[did]["types"]))
            }
        )
        types = sorted({t for did in members for t in by_domain[did]["types"]})
        ordered_members = sorted(members, key=lambda d: by_domain[d]["first_seen"], reverse=True)
        out.append(
            {
                "kind": kind,
                "key": key[:16] if kind == "content" else key,
                "size": len(members),
                "brands": brands,
                "types": types,
                "domains": [
                    {
                        "domain": by_domain[d]["domain"],
                        "defanged": defang(by_domain[d]["domain"]),
                        "types": sorted(by_domain[d]["types"]),
                        "first_seen": by_domain[d]["first_seen"].isoformat(),
                    }
                    for d in ordered_members[:25]
                ],
            }
        )

    priority = {"content": 0, "ip": 1, "ns": 2}
    out.sort(key=lambda c: (-c["size"], priority.get(c["kind"], 9), c["key"]))
    return out[:limit]


class RelatedIndex:
    """Recent active own threats keyed by their pivots (content fingerprint, origin IP, dedicated NS), loaded once.

    The review queue shows related threats on every card; building this per card read the same threat domains and
    their full scan rows again for each one (20 cards: ~45 s). Build it once per request and look cards up in it.
    Only the pivot columns of the scans are read."""

    def __init__(self, session: Session, *, days: int = 90) -> None:
        since = datetime.now(UTC) - timedelta(days=days)
        rows = session.execute(
            select(ThreatIntelligence.domain_id, Domain.normalized_domain, ThreatIntelligence.threat_type)
            .join(Domain, Domain.id == ThreatIntelligence.domain_id)
            .join(DataSource, DataSource.id == ThreatIntelligence.source_id)
            .where(
                ThreatIntelligence.is_active,
                ThreatIntelligence.first_seen >= since,
                DataSource.slug.in_(OWN_THREAT_SOURCES),
                domain_scoped(),
                Domain.is_active,
            )
        ).all()
        self.domains: dict[int, dict[str, Any]] = {}
        for did, name, ttype in rows:
            self.domains.setdefault(did, {"domain": name, "types": set()})["types"].add(str(ttype))
        self.by_key: dict[tuple[str, str], set[int]] = {}
        if not self.domains:
            return
        latest = (
            select(func.max(ScanResult.id))
            .where(ScanResult.domain_id.in_(self.domains), ScanResult.url_id.is_(None))
            .group_by(ScanResult.domain_id)
        )
        pivots = session.execute(
            select(ScanResult.domain_id, ScanResult.content_fingerprint, ScanResult.resolved_ips, ScanResult.dns)
            .where(ScanResult.id.in_(latest))
        ).all()
        for row in pivots:
            for key in _pivot_keys(row):
                self.by_key.setdefault(key, set()).add(row.domain_id)

    def related(self, scan: ScanResult | None, *, limit: int = 8) -> list[dict[str, Any]]:
        if scan is None:
            return []
        shared: dict[int, set[str]] = {}
        for kind, key in _pivot_keys(scan):
            for did in self.by_key.get((kind, key), ()):
                if did != scan.domain_id:
                    shared.setdefault(did, set()).add(kind)
        matches = [
            {
                "domain": self.domains[did]["domain"],
                "defanged": defang(self.domains[did]["domain"]),
                "types": sorted(self.domains[did]["types"]),
                "shared_on": sorted(kinds),
            }
            for did, kinds in shared.items()
        ]
        matches.sort(key=lambda m: (0 if "content" in m["shared_on"] else 1, m["domain"]))
        return matches[:limit]


def related_threats(session: Session, scan: ScanResult | None, *, limit: int = 8,
                    index: RelatedIndex | None = None) -> list[dict[str, Any]]:
    """Confirmed active threat domains sharing content fingerprint, origin IP, or dedicated NS with ``scan``.
    Pass ``index`` when checking many scans in one go."""
    if scan is None or not _pivot_keys(scan):
        return []
    return (index or RelatedIndex(session)).related(scan, limit=limit)
