import httpx

from backend.app.adtech_auto import ads_txt, breakage, parse, site_breakage
from crawler.probe import ads_txt_systems, fetch_ads_txt, matches


def entry(site="a.com.tr", *, text=1000, links=50, blocked=2, kept_text=None, kept_links=None, ok=True,
          host=None, status=200, ads=None):
    return {"site": site,
            "normal": {"ok": True, "text": text, "links": links, "final_host": site, "status": 200, "blocked": 0},
            "without": {"ok": ok, "text": text if kept_text is None else kept_text,
                        "links": links if kept_links is None else kept_links, "final_host": host or site,
                        "status": status, "blocked": blocked, "error": None if ok else "timeout"},
            "ads_txt": [] if ads is None else ads}


def test_ads_txt_records_not_comments_or_variables():
    body = ("# ads.txt\ncontact=ops@example.com\ngoogle.com, pub-1, DIRECT, f08c47fec0942fa0\n"
            "Adform.com , 123, RESELLER\nsubdomain=m.example.com\ngoogle.com, pub-2, RESELLER\n\nbroken line here\n")
    assert ads_txt_systems(body) == ["google.com", "adform.com"]


def test_ads_txt_fetch_handles_missing_and_html_pages():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "missing.com.tr":
            return httpx.Response(404)
        if req.url.host == "spa.com.tr":  # answers every path with its home page
            return httpx.Response(200, text="<html>", headers={"content-type": "text/html"})
        if req.url.host == "caps.com.tr":  # MIME types ignore case
            return httpx.Response(200, text="adnet.com.tr, 1, DIRECT", headers={"content-type": "Text/Plain"})
        return httpx.Response(200, text="adnet.com.tr, 1, DIRECT", headers={"content-type": "text/plain"})

    t = httpx.MockTransport(handler)
    kw = {"agent": "CategoryBot", "proxy_url": None, "proxy_token": None, "transport": t}
    assert fetch_ads_txt("missing.com.tr", **kw) == []
    assert fetch_ads_txt("spa.com.tr", **kw) == []
    assert fetch_ads_txt("ok.com.tr", **kw) == ["adnet.com.tr"]
    assert fetch_ads_txt("caps.com.tr", **kw) == ["adnet.com.tr"]


def test_matches_name_and_subdomains_only():
    assert matches("ads.adnet.com.tr", "adnet.com.tr") and matches("adnet.com.tr.", "adnet.com.tr")
    assert not matches("notadnet.com.tr", "adnet.com.tr")


def test_breakage_per_site():
    assert site_breakage(entry())["result"] == "ok"
    assert site_breakage(entry(blocked=0))["result"] == "absent"          # did not ask for it this time
    assert site_breakage(entry(kept_text=500))["why"] == "lost visible text"
    assert site_breakage(entry(kept_links=10))["why"] == "lost links"
    assert site_breakage(entry(text=50, kept_text=0))["result"] == "ok"   # too little text to judge
    assert site_breakage(entry(ok=False))["result"] == "broken"            # the page failed without it
    assert site_breakage(entry(host="login.other.com"))["why"] == "landed on another host"
    assert site_breakage(entry(status=500))["why"] == "HTTP 500"
    assert site_breakage({"site": "x", "skipped": "parsed"})["result"] == "untested"


def test_links_to_the_site_itself_when_counted():
    # an ad widget's 60 links go with it; the site's own 40 stay: not broken
    e = entry(links=100, kept_links=40)
    assert site_breakage(e)["why"] == "lost links"                        # an older probe counted all links
    e["normal"]["own_links"], e["without"]["own_links"] = 40, 39
    assert site_breakage(e)["result"] == "ok"
    e["without"]["own_links"] = 10
    assert site_breakage(e)["why"] == "lost links"


def test_breakage_needs_two_good_sites_and_no_broken_one():
    assert breakage([entry(), entry("b.com.tr")])[0] == "ok"
    assert breakage([entry(), entry("b.com.tr", blocked=0)])[0] == "inconclusive"
    assert breakage([entry(), entry("b.com.tr"), entry("c.com.tr", kept_text=100)])[0] == "broken"


def test_ads_txt_count_and_answer_parsing():
    sites = [entry(ads=["adnet.com.tr"]), entry(ads=["x.ads.adnet.com.tr"]), entry(ads=["google.com"]),
             {"site": "d", "ads_txt": None}]
    assert ads_txt(sites, "adnet.com.tr") == (3, 2)
    assert parse('thinking...\n{"kind": "Ads", "confidence": 0.93, "reason": "An ad exchange."}') == (
        "ads", 0.93, "An ad exchange.")
    for bad in ('{"kind": "cdn", "confidence": 0.9}', '{"kind": "ads", "confidence": 1.5}', "no json"):
        try:
            parse(bad)
        except (ValueError, TypeError):
            continue
        raise AssertionError(bad)
