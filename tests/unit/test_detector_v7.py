"""page_proven_v7: v6's 4 wrong calls out of 220, all on hosts suspect by their name alone (threats/detector.py)."""
import pytest

from tests.unit.test_detector_v6 import LOGIN, _judge, _page
from threats import detector
from threats.detector import _watchlists


def test_the_page_names_another_brand_than_the_address_imitates():
    # a self-hosted Outlook on a domain that resembles TOKİ
    for host in ("mail.toki.pet", "autodiscover.toki.pet"):
        yes, sig = _judge(_page(host, "Outlook", text="Outlook\n© Microsoft Corporation. All rights reserved.", fresh=False))
        assert not yes and sig["brand"] == "Microsoft" and sig["doubt"] == "other_brand", host
    # a shop's test address that resembles nothing on the lists any more and offers PayPal
    host = "qa-web-new-web-mng-01-web-4v7e.30usd.com"
    assert all(w.match(host) is None for w in _watchlists())
    yes, sig = _judge(_page(host, "Shirts | Hoodies | Store", text="Pay with PayPal"))
    assert not yes and sig["doubt"] == "other_brand"


def test_a_near_miss_that_is_the_sites_own_name():
    yes, sig = _judge(_page("appie.run", "AI Marketing Stack That Learns Your Brand | Appie.run", fresh=False))
    assert not yes and sig["brand"] == "Apple" and sig["doubt"] == "own_spelling"
    # the same address showing Apple's own sign-in is phishing
    yes, sig = _judge(_page("appie.run", "Sign in to your Apple Account"))
    assert yes and sig["brand"] == "Apple" and sig["doubt"] is None


@pytest.mark.parametrize("host, title, text, language, brand", [
    ("akbank-sube-giris.xyz", "Garanti BBVA Giriş", "Şifre", "tr", "Garanti BBVA"),       # a kit reused, both Turkish
    ("netflix-account.xyz", "Sign in to PayPal", "Password", "en", "PayPal"),             # ... or both worldwide
    ("updatepayment-netflix.xyz", "Netflix", "Please sign in", "en", "Netflix"),
])
def test_phishing_by_name_alone_is_still_caught(host, title, text, language, brand):
    yes, sig = _judge(_page(host, title, text=text, language=language))
    assert yes and sig["brand"] == brand and sig["doubt"] is None


def test_more_than_a_password_or_other_grounds_are_judged_as_before(monkeypatch):
    page = _page("mail.toki.pet", "Outlook", text="© Microsoft Corporation")
    assert _judge(page, "feed_listed:openphish")[0]            # a threat list names it
    assert _judge(page, None)[0]                               # no look-alike: only its certificate is new
    card = LOGIN.replace("</form>", "<input name='cardnumber'><input name='cvv'></form>")
    yes, sig = detector.judge(detector.Page(**{**page.__dict__, "html": card}), suspicious_name="brand_lookalike",
                              protected=None)
    assert yes and "card" in sig["secrets"]
