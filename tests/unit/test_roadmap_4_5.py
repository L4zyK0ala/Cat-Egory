"""Unit tests for 4A (Yaş Mama Faz 3 cascade), 4B (campaigns), 5A (custom feeds), and 5C (guard extension)."""
from __future__ import annotations

import json
from pathlib import Path

from classification.yasmama import _audit_sample, graduated_categories
from threats.campaigns import extract_ns_key, is_shared_ip

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_graduated_categories_respects_sensitive_and_thresholds() -> None:
    metrics = {
        "categories": {
            # Ordinary, high precision, enough samples -> GRADUATED
            "news": {"pages": 100, "guessed": 95, "correct": 90, "alone_guessed": 85, "alone_correct": 85},
            "e-commerce": {"pages": 250, "guessed": 240, "correct": 235, "alone_guessed": 239, "alone_correct": 236},
            # Sensitive -> NEVER graduated even at 100% precision
            "adult-content": {"pages": 200, "guessed": 200, "correct": 200, "alone_guessed": 180, "alone_correct": 180},
            "government": {"pages": 100, "guessed": 90, "correct": 88, "alone_guessed": 43, "alone_correct": 43},
            # Below precision gate (96% < 97%) -> NOT graduated
            "education": {"pages": 150, "guessed": 120, "correct": 110, "alone_guessed": 100, "alone_correct": 96},
            # Below min_samples (10 < 25) -> NOT graduated
            "blogs": {"pages": 20, "guessed": 15, "correct": 15, "alone_guessed": 10, "alone_correct": 10},
        }
    }
    grad = graduated_categories(metrics, min_precision=0.97, min_samples=25)
    assert grad == {"news", "e-commerce"}


def test_cascade_audit_sample_bounds() -> None:
    assert not any(_audit_sample(i, 0.0) for i in range(1, 50))
    assert all(_audit_sample(i, 1.0) for i in range(1, 50))
    # Deterministic per scan_id
    assert _audit_sample(12345, 0.5) == _audit_sample(12345, 0.5)


def test_campaign_shared_ip_and_ns_filtering() -> None:
    # Shared CDN / private IPs excluded
    assert is_shared_ip("104.21.10.5") is True
    assert is_shared_ip("151.101.1.69") is True
    assert is_shared_ip("127.0.0.1") is True
    assert is_shared_ip("10.0.0.5") is True
    # Dedicated public origin IP allowed
    assert is_shared_ip("185.198.201.42") is False

    # Shared registrar/CDN nameservers excluded
    assert extract_ns_key({"ns": ["amy.ns.cloudflare.com", "bob.ns.cloudflare.com"]}) is None
    assert extract_ns_key({"ns": ["ns1.domaincontrol.com", "ns2.domaincontrol.com"]}) is None
    # Dedicated actor nameservers kept canonically sorted
    assert extract_ns_key({"ns": ["NS2.BULLETPROOF-HOST.XYZ.", "ns1.bulletproof-host.xyz"]}) == (
        "ns1.bulletproof-host.xyz,ns2.bulletproof-host.xyz"
    )


def test_extension_manifest_is_valid_mv3() -> None:
    manifest = json.loads((REPO_ROOT / "extension" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["manifest_version"] == 3
    assert manifest["host_permissions"] == ["https://api.cat-egory.org/*"]
    assert "webNavigation" in manifest["permissions"]
    assert "storage" in manifest["permissions"]
