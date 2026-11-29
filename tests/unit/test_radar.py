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


def test_radar_query_string_days_and_head_routes():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.app import errors
    from backend.app.api import radar as radar_api

    app = FastAPI()
    errors.install(app)
    app.include_router(radar_api.router)

    # Verify HEAD is allowed on RSS and MISP routes (without duplicate OpenAPI operation IDs)
    methods_by_path: dict[str, set[str]] = {}
    for r in radar_api.router.routes:
        if hasattr(r, "methods"):
            methods_by_path.setdefault(r.path, set()).update(r.methods)
    assert "HEAD" in methods_by_path["/api/v1/feeds/threats.rss"]
    assert "HEAD" in methods_by_path["/api/v1/feeds/misp/manifest.json"]
    assert "HEAD" in methods_by_path["/api/v1/feeds/misp/{event_uuid}.json"]

    # Verify ?days=14 returns 422 invalid_window, and ?days=30 passes FastAPI query parsing (no literal_error!)
    app.dependency_overrides[radar_api.get_redis] = lambda: None
    app.dependency_overrides[radar_api.get_session] = lambda: None
    for dep in radar_api.router.dependencies:
        app.dependency_overrides[dep.dependency] = lambda: None
    client = TestClient(app, raise_server_exceptions=False)
    r_bad = client.get("/api/v1/radar?days=14")
    assert r_bad.status_code == 422 and r_bad.json()["error"]["code"] == "invalid_window"
    # ?days=30 passes query validation and reaches the DB session (500 on None session, NOT 422 literal_error)
    assert client.get("/api/v1/radar?days=30").status_code == 500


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
