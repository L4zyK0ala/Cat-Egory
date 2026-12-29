import httpx

from backend.app.adtech_auto import ads_txt, breakage, linked_hosts, parse, site_breakage
from crawler.probe import ads_txt_systems, fetch_ads_txt, matches, visit_site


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
    assert site_breakage(entry(host="login.other.com"))["why"] == "landed on another host"
    assert site_breakage(entry(status=500))["why"] == "HTTP 500"
    assert site_breakage({"site": "x", "skipped": "parsed"})["result"] == "untested"


def test_only_what_breaks_again_is_broken():
    failed, good, thin = entry(ok=False), entry(), entry(kept_text=300)
    assert site_breakage(failed)["result"] == "untested"                    # one failed page says nothing
    assert site_breakage(failed | {"again": good})["result"] == "ok"        # it was a slow visit
    out = site_breakage(failed | {"again": failed})
    assert (out["result"], out["why"], out["visits"]) == ("broken", "page failed: timeout", 2)
    assert site_breakage(thin | {"again": thin})["result"] == "broken"
    assert site_breakage(thin | {"again": good})["result"] == "ok"
    down = {"normal": {"ok": False, "error": "timeout"}}
    assert site_breakage(thin | {"again": down})["result"] == "untested"    # the site itself does not hold still
    # the page failed before it asked for the name: blocking it cannot be why
    early = entry(ok=False, blocked=0)
    assert site_breakage(early | {"again": failed})["result"] == "untested"
    assert "before the name" in site_breakage(early)["why"]


def test_the_probe_opens_a_site_again_only_when_it_looks_broken():
    def visits(*withouts, may_repeat=True, https=True):
        calls, answers = [], iter(withouts)

        def load(url, block):
            calls.append((url, block))
            if url.startswith("https") and not https:
                return {"ok": False, "error": "connection_failed", "blocked": 0}
            return entry()["normal"] if block is None else next(answers)["without"]

        return visit_site(load, "a.com.tr", "adnet.com.tr", may_repeat=lambda: may_repeat), calls

    out, calls = visits(entry())
    assert "again" not in out and [b for _, b in calls] == [None, "adnet.com.tr"]
    out, calls = visits(entry(ok=False), entry())
    assert len(calls) == 4 and site_breakage({"site": "a.com.tr", **out})["result"] == "ok"
    out, calls = visits(entry(kept_text=100), entry(kept_text=100), https=False)
    assert [u.split(":")[0] for u, _ in calls] == ["https", "http", "http", "http", "http"]
    assert site_breakage({"site": "a.com.tr", **out})["why"] == "lost visible text"
    out, calls = visits(entry(ok=False), may_repeat=False)                  # the probe is running out of time
    assert len(calls) == 2 and "again" not in out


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


def test_linked_hosts_come_from_the_last_visit_without_the_name():
    def left(hosts, **kw):
        e = entry(**kw)
        e["without"]["name_links"] = hosts
        return e

    assert linked_hosts([entry()]) is None                       # an older probe did not count them
    assert linked_hosts([left([]), entry()]) == {}
    assert linked_hosts([left(["App.adjust.com"]), left(["app.adjust.com", "go.adjust.com"])]) == {
        "app.adjust.com": 2, "go.adjust.com": 1}
    assert linked_hosts([left(["a.x.com"], ok=False)]) is None   # the page failed
    assert linked_hosts([left(["a.x.com"]) | {"again": left(["b.x.com"])}]) == {"b.x.com": 1}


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
