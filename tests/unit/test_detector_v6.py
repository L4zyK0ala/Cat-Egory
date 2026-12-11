"""page_proven_v6: a page that only its name makes suspect needs a stronger brand claim (threats/detector.py)."""
from datetime import UTC, datetime, timedelta

from threats import detector

NOW = datetime(2026, 12, 11, tzinfo=UTC)
LOGIN = "<form><input type='text' name='user'><input type='password' name='p'></form>"


def _page(host, title="Login", *, text="Please sign in", language="en", fresh=True, **kw):
    return detector.Page(host=host, title=title, description=kw.pop("description", None), text=text, html=LOGIN,
                         cert_valid_from=(NOW - timedelta(days=5)).timestamp() if fresh else None, scanned_at=NOW,
                         language=language, **kw)


def _judge(page, suspicious_name="brand_lookalike"):
    return detector.judge(page, suspicious_name=suspicious_name, protected=None)


def test_brand_letters_inside_another_word_are_not_a_claim_on_name_alone():
    for host in ("admin.mobiletechfix.xyz", "mygenesisbank.xyz", "farmparadise-greenpara.xyz",
                 "pengu-mobile-ti.xyz"):
        yes, sig = _judge(_page(host, "Repair Management"))
        assert not yes, host
    yes, sig = _judge(_page("admin.mobiletechfix.xyz", "Repair Management"))
    assert sig["doubt"] == "brand_inside_word"


def test_turkish_brand_needs_a_turkish_page_on_name_alone():
    yes, sig = _judge(_page("vodafone.agency-portal.xyz", "Agency Portal"))
    assert not yes and sig["doubt"] == "turkish_brand_foreign_page"
    yes, sig = _judge(_page("vodafone.agency-portal.xyz", "Giriş", text="Şifrenizi girin", language="tr"))
    assert yes and sig["brand"] == "Vodafone TR" and sig["doubt"] is None
    # Airlines have customers abroad: English phishing of Türk Hava Yolları is phishing
    yes, sig = _judge(_page("thy-miles-login.xyz", "Türk Hava Yolları | Miles&Smiles sign in"))
    assert yes and sig["brand"] == "Türk Hava Yolları"


def test_social_platform_only_in_a_subdomain_is_an_integration():
    yes, sig = _judge(_page("whatsapp.builder-app.xyz", "Builder"))
    assert not yes and sig["doubt"] == "social_subdomain"


def test_page_brand_must_be_the_one_the_name_imitates():
    page = _page("app.meta-tools.xyz", "Meta Tools | Sign in", description="Track your Google rankings")
    yes, sig = _judge(page)
    assert not yes and sig["doubt"] == "host_is_own_name"
    # A reused kit: an Akbank look-alike showing a Garanti BBVA page does not call itself Akbank
    yes, sig = _judge(_page("akbank-sube-giris.xyz", "Garanti BBVA Giriş", text="Şifre", language="tr"))
    assert yes and sig["brand"] == "Garanti BBVA"


def test_brand_as_a_word_still_caught_on_name_alone():
    yes, sig = _judge(_page("updatepayment-netflix.xyz", "Netflix"))
    assert yes and sig["brand"] == "Netflix" and sig["doubt"] is None
    yes, sig = _judge(_page("wgithub.xyz", "Sign in to GitHub"))
    assert yes and sig["brand"] == "GitHub"
    yes, sig = _judge(_page("trendyol.11245911.xyz", "Giriş · Pazaryeri", text="Şifre", language="tr"))
    assert yes and sig["brand"] == "Trendyol"


def test_listed_hosts_keep_the_v5_rule():
    # A threat list names it: the doubts are not asked (186 of 186 such positives were right under v5)
    yes, sig = _judge(_page("admin.mobiletechfix.xyz", "Repair Management"), "feed_listed:openphish")
    assert yes and sig["doubt"] is None
    yes, sig = _judge(_page("vodafone.agency-portal.xyz", "Agency Portal"), "feed_listed:openphish")
    assert yes and sig["doubt"] is None


def test_replay_keeps_the_list_reason_the_page_had_when_judged(monkeypatch):
    # OpenPhish drops a host within days: a replay must not read "no longer listed" as "never suspect"
    from types import SimpleNamespace

    import classification.engine
    import threats.guard

    monkeypatch.setattr(classification.engine, "lookalike_reason", lambda session, domain: None)
    monkeypatch.setattr(threats.guard, "protected_owner", lambda session, name: None)
    monkeypatch.setattr(detector, "popular", lambda session, name: None)
    domain = SimpleNamespace(normalized_domain="secure-verify-account.xyz")
    scan = SimpleNamespace(tls=None, final_url=None, open_graph=None, created_at=NOW)
    data = SimpleNamespace(title="Sign in to PayPal", meta_description=None, text="Please sign in", html=LOGIN,
                           language_hint="en", open_graph=None)
    assert detector.verdict_for(None, domain, scan, data) is None  # today: no list names it, nothing to judge
    reason, yes, sig = detector.verdict_for(None, domain, scan, data, "feed_listed:openphish")
    assert reason == "feed_listed:openphish" and yes and sig["brand"] == "PayPal"
