"""Hosts seen through Microsoft Defender for Cloud Apps' rewriting proxy (common/domains.REWRITING_PROXY_DOMAINS):
refused at intake and ignored by the certificate watch; the proxies' own domains stay ordinary domains."""
import pytest

from backend.app.services.domains import normalize_rows
from common.domains import behind_rewriting_proxy, normalize_domain, proxy_copy_name
from integrations.brand_watch import default_watchlist
from integrations.ct_watch import scan


@pytest.mark.parametrize("name", ["ziraatbank.com.tr.mcas.ms", "com.mcas.ms", "outlook.office.com.admin-mcas.ms",
                                  "micrasoft-office365.online.mcas-df.ms", "thy.com.admin-mcas-gov.ms",
                                  "microsoftonline.cn.mcas-gov.us", "WWW.Garanti.com.tr.MCAS.ms."])
def test_copies_are_recognised(name):
    assert proxy_copy_name(name)
    assert behind_rewriting_proxy(normalize_domain(name))


@pytest.mark.parametrize("name", ["mcas.ms", "admin-mcas-df.ms", "mcas-gov.us", "notmcas.ms", "mcas.ms.example.com",
                                  "ziraatbank.com.tr"])
def test_the_proxies_themselves_and_other_names_are_not(name):
    assert not proxy_copy_name(name)
    assert not behind_rewriting_proxy(normalize_domain(name))


def test_intake_refuses_copies_with_a_reason():
    domains, errors, _ = normalize_rows([(1, "ziraatbank.com.tr.mcas.ms"), (2, "mcas.ms"), (3, "ziraatbank.com.tr")])
    assert [d.ascii for d in domains] == ["mcas.ms", "ziraatbank.com.tr"]
    assert [(e.row, e.code) for e in errors] == [(1, "proxy_copy")]


def test_the_certificate_watch_does_not_take_a_proxied_bank_for_a_look_alike():
    watchlist = default_watchlist()
    assert scan(["ziraatbank-giris.com"], watchlist)  # the watch itself works
    assert scan(["ziraatbank.com.tr.mcas.ms", "ziraatbank-giris.com.mcas-df.ms"], watchlist) == []
