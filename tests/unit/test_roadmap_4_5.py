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
    assert is_shared_ip("216.198.79.131") is True  # Vercel
    assert is_shared_ip("2a05:d014:58f:6200::258") is True  # Netlify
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


def test_sensitive_categories_graduate_only_when_listed_and_under_the_strict_gate() -> None:
    def cat(guessed: int, correct: int) -> dict:
        return {"pages": 500, "guessed": 400, "correct": 390, "alone_guessed": 300, "alone_correct": 300,
                "strict_guessed": guessed, "strict_correct": correct}

    metrics = {"categories": {
        "illegal-gambling": cat(374, 373),   # 99.7 % on 374 -> graduates when listed
        "adult-content": cat(150, 147),      # 98 % < 99 % -> not
        "piracy": cat(60, 60),               # 60 < 100 guesses -> not
        "finance": cat(500, 500),            # sensitive but not listed -> not
    }}
    listed = ["illegal-gambling", "adult-content", "piracy"]
    assert graduated_categories(metrics, sensitive=listed) == {"illegal-gambling"}
    assert graduated_categories(metrics) == set()
    # a model trained before the strict figures existed: nothing sensitive graduates
    old = {"categories": {"illegal-gambling": {"pages": 500, "alone_guessed": 300, "alone_correct": 300}}}
    assert graduated_categories(old, sensitive=listed) == set()


def test_sensitive_answers_keep_legal_gambling_and_licensed_brands_with_evren() -> None:
    from classification.yasmama import SENSITIVE_AUDIT_RATE, licensed_name, sensitive_answer_allowed

    scan_id = next(i for i in range(1, 1000) if not _audit_sample(i, SENSITIVE_AUDIT_RATE))
    audited = next(i for i in range(1, 1000) if _audit_sample(i, SENSITIVE_AUDIT_RATE))
    sure = [("illegal-gambling", 0.995), ("gaming", 0.004)]
    assert sensitive_answer_allowed("illegal-gambling", 0.995, sure, "betxyz742.com", scan_id)
    assert not sensitive_answer_allowed("illegal-gambling", 0.96, sure, "betxyz742.com", scan_id)  # below 0.97
    assert not sensitive_answer_allowed("illegal-gambling", 0.995, sure, "betxyz742.com", audited)  # audit sample
    leaning = [("illegal-gambling", 0.98), ("gambling", 0.015)]
    assert not sensitive_answer_allowed("illegal-gambling", 0.98, leaning, "betxyz742.com", scan_id)
    assert not sensitive_answer_allowed("illegal-gambling", 0.995, sure, "nesine.com", scan_id)
    assert licensed_name("www.bilyoner.com") and licensed_name("misli-giris.net") and not licensed_name("betxyz.com")
    # the legal-gambling checks are for illegal-gambling only
    assert sensitive_answer_allowed("adult-content", 0.99, [("adult-content", 0.99), ("gambling", 0.01)],
                                    "example.xxx", scan_id)
