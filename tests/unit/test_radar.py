import uuid
from pathlib import Path

import yaml

from backend.app.api.radar import _confirmed_by, _etag, _misp_attr_uuid, _misp_event_uuid, _top
from classification.engine import DETECTOR_SOURCE, REVIEW_SOURCE

ROOT = Path(__file__).parents[2]


def test_misp_uuids_are_deterministic_and_valid():
    u1 = _misp_event_uuid("2026-11-29")
    u2 = _misp_event_uuid("2026-11-29")
    u3 = _misp_event_uuid("2026-11-28")
    assert u1 == u2 and u1 != u3
    assert uuid.UUID(u1).version == 5

    a1 = _misp_attr_uuid("2026-11-29", "evil.example", "phishing")
    a2 = _misp_attr_uuid("2026-11-29", "evil.example", "phishing")
    a3 = _misp_attr_uuid("2026-11-29", "evil.example", "scam")
    assert a1 == a2 and a1 != a3
    assert uuid.UUID(a1).version == 5


def test_radar_helpers():
    assert _confirmed_by({REVIEW_SOURCE, DETECTOR_SOURCE}) == "person"
    assert _confirmed_by({DETECTOR_SOURCE}) == "page-analysis"
    assert _etag(b"hello") == _etag(b"hello")
    assert _etag(b"hello") != _etag(b"world")
    top = _top([("b", 2), ("a", 2), ("c", 5), ("", 10), ("zero", 0)], limit=2)
    assert [(x.key, x.count) for x in top] == [("c", 5), ("a", 2)]


def test_github_workflows_include_dns_image():
    ci = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())
    matrix = ci["jobs"]["images"]["strategy"]["matrix"]["include"]
    assert any(item["name"] == "dns" and item["file"] == "dns/image/Dockerfile" for item in matrix)

    release = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())
    assert "dns-image" in release["jobs"]
    steps = release["jobs"]["dns-image"]["steps"]
    build_step = next(s for s in steps if str(s.get("uses", "")).startswith("docker/build-push-action"))
    assert "linux/amd64" in build_step["with"]["platforms"]
    assert "linux/arm64" in build_step["with"]["platforms"]
