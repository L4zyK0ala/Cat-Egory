"""Closure notices of an authority are told apart from news, maintenance pages and ordinary sites."""
import pytest

from classification.engine import borrowed_category
from classification.notices import notice

TR = ("BU İNTERNET ADRESİ ERİŞİME KAPATILMIŞTIR Milli İstihbarat Teşkilatı (MİT), Adalet Bakanlığı, Jandarma Genel "
      "Komutanlığı (JGK) ve Mali Suçları Araştırma Kurulu Başkanlığı'nın (MASAK) koordineli çalışmaları neticesinde bu "
      "internet adresi üzerinden faaliyet gösteren yasa dışı ödeme altyapısı devre dışı bırakılmıştır.")


@pytest.mark.parametrize("title, text, kind", [
    ("Bu İnternet Adresi Erişime Kapatılmıştır", TR, "seized"),
    ("", TR, "seized"),
    ("Seized by the Federal Bureau of Investigation", None, "seized"),
    ("Notice", "THIS WEBSITE HAS BEEN SEIZED as part of a law enforcement operation", "seized"),
    ("Notice", "This domain name has been seized by Homeland Security Investigations", "seized"),
    ("Hinweis", "Diese Domain wurde beschlagnahmt. Bundeskriminalamt", "seized"),
    ("", "5651 sayılı Kanun uyarınca bu internet sitesi hakkında alınan karar gereği erişim engellenmiştir", "blocked"),
    ("", "Bilgi Teknolojileri ve İletişim Kurumu: bu internet sitesi erişime engellenmiştir", "blocked"),
    # not a notice
    ("Haberler", "Adalet Bakanlığı duyurdu: yasa dışı bahis sitesi erişime kapatıldı", None),      # told, not shown
    ("Mağaza", "Web sitemiz bakım çalışması nedeniyle erişime kapatılmıştır", None),               # no authority
    ("Haberler", "gündem " * 120 + TR, None),                                                      # not at the top
    ("Haberler", TR + " haber" * 300, None),                                                       # a full page
    ("Adalet Bakanlığı", "Bakanlığımızın duyuruları ve hizmetleri", None),
    ("Auction", "Goods seized by customs are sold here. Police auctions every week", None),
    ("", "", None), (None, None, None),
])
def test_notice(title, text, kind):
    assert notice(title, text) == kind


def test_borrowed_category():
    assert borrowed_category("banking", ["phishing"]) and borrowed_category("shopping", ["scam", "lookalike-domain"])
    assert borrowed_category("government", ["scam"])
    assert not borrowed_category("banking", ["malware"])           # the site's own subject
    assert not borrowed_category("illegal-gambling", ["phishing"]) and not borrowed_category("parked-domains", ["phishing"])
    assert not borrowed_category("government", []) and not borrowed_category(None, ["phishing"])
