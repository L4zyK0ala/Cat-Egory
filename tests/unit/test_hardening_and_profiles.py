"""Unit tests for profile separation, Redis fail-closed hardening, and DNS updater --require-initial-feed."""
from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import redis
from fastapi import Response

from backend.app.deps import Principal, consume_quota, rate_limit
from backend.app.errors import ApiError
from feeds.builder import BUSINESS_CATEGORIES, FAMILY_CATEGORIES

REPO_ROOT = Path(__file__).resolve().parents[2]
UPDATER = REPO_ROOT / "dns" / "updater" / "cat-egory-dns-update"


class _BrokenRedis:
    """Stub Redis client that always fails with ConnectionError."""

    def pipeline(self):
        raise redis.ConnectionError("redis down")

    def get(self, _name: str):
        raise redis.ConnectionError("redis down")


class _FailOnQuotaRedis:
    """Stub Redis client where the first pipeline (rate limit) succeeds and the second (daily quota) fails."""

    def __init__(self) -> None:
        self._calls = 0

    def pipeline(self):
        self._calls += 1
        if self._calls == 1:
            return _OkPipeline()
        raise redis.ConnectionError("redis down during quota check")


class _OkPipeline:
    def incr(self, _key: str):
        return self

    def expire(self, _key: str, _ttl: int):
        return self

    def execute(self):
        return [1, True]


def test_family_and_business_profiles_are_distinct() -> None:
    assert "piracy" not in FAMILY_CATEGORIES
    assert "piracy" in BUSINESS_CATEGORIES
    assert set(FAMILY_CATEGORIES) < set(BUSINESS_CATEGORIES)
    assert set(BUSINESS_CATEGORIES) - set(FAMILY_CATEGORIES) == {"piracy"}


def test_read_rate_limit_fails_open_when_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "backend.app.deps.get_settings",
        lambda: SimpleNamespace(
            public_rate_limit_per_minute=60,
            anonymous_write_limit_per_minute=10,
            api_key_rate_limit_per_minute=300,
            rate_limit_fail_open=True,
        ),
    )
    dep = rate_limit("read")
    resp = Response()
    principal = Principal(client_ip="198.51.100.1", fingerprint="fp")
    dep(response=resp, principal=principal, client=_BrokenRedis())


def test_write_rate_limit_fails_closed_even_when_fail_open_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "backend.app.deps.get_settings",
        lambda: SimpleNamespace(
            public_rate_limit_per_minute=60,
            anonymous_write_limit_per_minute=10,
            api_key_rate_limit_per_minute=300,
            rate_limit_fail_open=True,
        ),
    )
    dep = rate_limit("write")
    resp = Response()
    principal = Principal(client_ip="198.51.100.1", fingerprint="fp")
    with pytest.raises(ApiError) as exc:
        dep(response=resp, principal=principal, client=_BrokenRedis())
    assert exc.value.status == 503
    assert exc.value.code == "unavailable"


def test_daily_quota_fails_closed_on_redis_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "backend.app.deps.get_settings",
        lambda: SimpleNamespace(
            public_rate_limit_per_minute=60,
            anonymous_write_limit_per_minute=10,
            api_key_rate_limit_per_minute=300,
            rate_limit_fail_open=True,
        ),
    )
    dep = rate_limit("read")
    resp = Response()
    principal = Principal(
        client_ip="198.51.100.1",
        fingerprint="fp",
        api_key_id=42,
        rate_limit=300,
        daily_quota=5000,
    )
    with pytest.raises(ApiError) as exc:
        dep(response=resp, principal=principal, client=_FailOnQuotaRedis())
    assert exc.value.status == 503
    assert exc.value.code == "unavailable"


def test_consume_quota_fails_closed_on_redis_error() -> None:
    principal = Principal(client_ip="198.51.100.1", fingerprint="fp", api_key_id=42, daily_quota=5000)
    with pytest.raises(ApiError) as exc:
        consume_quota(_BrokenRedis(), principal, 25)  # type: ignore[arg-type]
    assert exc.value.status == 503
    assert exc.value.code == "unavailable"


def _failing_curl_env(tmp_path: Path) -> dict[str, str]:
    import os

    fake_bin = tmp_path / "bin"
    fake_bin.mkdir(exist_ok=True)
    curl = fake_bin / "curl"
    curl.write_text("#!/bin/sh\nexit 7\n", encoding="utf-8")
    curl.chmod(0o755)
    return {**os.environ, "PATH": f"{fake_bin}:{os.environ.get('PATH', '')}"}


def test_dns_updater_require_initial_feed_refuses_empty_list(tmp_path: Path) -> None:
    out = tmp_path / "profile-business.rpz"
    res = subprocess.run(
        [
            "sh",
            str(UPDATER),
            "--init",
            "--require-initial-feed",
            "--base",
            "http://127.0.0.1:1",
            "--feed",
            "profile-business.rpz",
            "--out",
            str(out),
        ],
        env=_failing_curl_env(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode != 0
    assert not out.exists()
    assert "--require-initial-feed" in res.stdout


def test_dns_updater_init_without_require_warns_degraded(tmp_path: Path) -> None:
    out = tmp_path / "profile-business.rpz"
    res = subprocess.run(
        [
            "sh",
            str(UPDATER),
            "--init",
            "--base",
            "http://127.0.0.1:1",
            "--feed",
            "profile-business.rpz",
            "--out",
            str(out),
        ],
        env=_failing_curl_env(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode != 0
    assert out.exists()
    assert "DEGRADED/UNPROTECTED" in res.stdout


def test_brand_of_requires_phishing_or_lookalike_type() -> None:
    from threats.usom import brand_of

    # Non-impersonation threat types must NOT be attributed to a target brand
    assert brand_of("gib-team-8998.chatgpt-team.site", types={"suspicious"}) is None
    assert brand_of("vinhomesgreenparadise.net", types={"malware", "suspicious"}) is None
    assert brand_of("apf.sgk.temporary.site", types={"malicious-downloads", "malware"}) is None
    assert brand_of("git.amerisbanking.com", types={"suspicious"}) is None

    # Impersonation / phishing threat types ARE attributed
    assert brand_of("gib-odeme-dogrulama.com", types={"lookalike-domain", "phishing"}) == "Gelir İdaresi"
    assert brand_of("random-phish.com", claimed="Ziraat Bankası", types={"phishing"}) == "Ziraat Bankası"


@pytest.mark.parametrize("name, brand", [
    # the letters are there, the brand is not
    ("mobiletyres.example.com", None), ("mobile-70.example.com", None), ("tmobile-tw.example.com", None),
    ("shop-bilet.example.com", None),
    ("axisbank.example.com", None), ("dlt-handelsbank.example.com", None), ("www.royalsbanks.example.com", None),
    ("ls-bank.example.com", None), ("www.isbankopentomorrow.example.com", None), ("withconfigdashboard.example.com", None),
    ("details-7eb.pages.dev", None), ("senparacare.example.com", None), ("paparazzigrill.example.com", None),
    ("tren-dy-oil.example.com", None),
    # ... and another brand's is
    ("mobile-telegram-app.example.com", "Telegram"), ("login.paypal-mobiletopup.example.com", "PayPal"),
    # the brand as a word, glued to a lure, or with hyphens
    ("isbankasi.example.com", "İş Bankası"), ("giris-isbank.example.com", "İş Bankası"), ("obilet.example.com", "Obilet"),
    ("obilet-kampanya.example.com", "Obilet"), ("akbankbasvuru.example.com", "Akbank"), ("e-devlet-tr.example.com", "e-Devlet"),
    ("servis-yurtici-kargo.example.com", "Yurtiçi Kargo"), ("xn--nstagram-skb.example.com", "Instagram"),
])
def test_a_brand_is_counted_only_when_the_name_names_it(name, brand):
    from threats.usom import brand_of

    assert brand_of(name, types={"phishing"}) == brand


def test_vodafone_is_shown_without_the_country():
    from threats.usom import brand_of

    assert brand_of("vodafone-offerte.example.com", types={"phishing"}) == "Vodafone"
    assert brand_of("odeme.example.com", claimed="Vodafone TR", types={"phishing"}) == "Vodafone"


def test_pure_numeric_token_does_not_match_brand_token() -> None:
    from integrations.brand_watch import default_watchlist

    wl = default_watchlist()
    assert wl.match("manga-738.pages.dev") is None
    m = wl.match("t3b-giris.com")
    assert m is not None and m.brand.name == "TEB"
