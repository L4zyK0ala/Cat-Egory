"""Related threats on review cards (threats/campaigns.py): built once per page (RelatedIndex), same answer as the
one-off lookup, never the card's own domain, shared CDN addresses ignored."""
from sqlalchemy.orm import Session

from classification.engine import record_threats
from database.models import Domain, ScanResult
from tests.integration.test_classification import make_scan
from threats.campaigns import RelatedIndex, related_threats


def _scan(engine, name, *, fingerprint=None, ips=(), ns=None, threat=None):
    scan_id = make_scan(engine, name)
    with Session(engine) as s, s.begin():
        scan = s.get(ScanResult, scan_id)
        scan.content_fingerprint = fingerprint
        scan.resolved_ips = list(ips)
        scan.dns = {"ns": ns} if ns else {}
        if threat:
            record_threats(s, s.get(Domain, scan.domain_id), [threat])
    return scan_id


def test_the_index_finds_kit_clones_and_shared_origins_once_for_many_cards(engine, clean):
    _scan(engine, "garanti-giris.com", fingerprint="kit-1", ips=["198.51.100.7"], threat="phishing")
    _scan(engine, "ptt-kargo-odeme.net", ips=["198.51.100.7"], ns=["ns1.bad-dns.example", "ns2.bad-dns.example"],
          threat="phishing")
    _scan(engine, "behind-cloudflare.com", ips=["104.16.0.1"], threat="malware")  # a shared CDN address
    clone = _scan(engine, "garanti-sube.com", fingerprint="kit-1", ips=["104.16.0.1"])
    neighbour = _scan(engine, "kargo-takip.net", ns=["ns2.bad-dns.example", "ns1.bad-dns.example"])
    unrelated = _scan(engine, "news.example.com", fingerprint="other", ips=["203.0.113.9"])
    own = _scan(engine, "phish-itself.com", fingerprint="kit-2", threat="phishing")

    with Session(engine) as s:
        index = RelatedIndex(s)
        got = {sid: index.related(s.get(ScanResult, sid)) for sid in (clone, neighbour, unrelated, own)}
        for sid, related in got.items():  # the one-off lookup agrees with the shared index
            assert related_threats(s, s.get(ScanResult, sid)) == related
    assert [(m["domain"], m["shared_on"]) for m in got[clone]] == [("garanti-giris.com", ["content"])]
    assert [(m["domain"], m["shared_on"], m["types"]) for m in got[neighbour]] == \
        [("ptt-kargo-odeme.net", ["ns"], ["phishing"])]
    assert got[unrelated] == []
    assert got[own] == []  # a threat is not related to itself
