from types import SimpleNamespace

from backend.app.third_party import outside_hosts, own_names
from crawler.browser import MAX_REQUEST_HOSTS, note_host
from crawler.result import CrawlResult
from crawler.storage import MemoryStore
from crawler.tasks import crawl
from tests.unit.test_crawler_units import S, allow, fake_capture


def test_note_host_keeps_names_and_types_only():
    hosts = {}
    note_host(hosts, "https://ads.example.net/serve?id=SECRET&user=42", "script")
    note_host(hosts, "https://ads.example.net/pixel.gif", "image")
    note_host(hosts, "https://ads.example.net/again.js", "script")
    note_host(hosts, "https://Cdn.Example.org./x", "")
    note_host(hosts, "https://[::1", "script")  # broken URL: ignored
    assert hosts == {"ads.example.net": ["image", "script"], "cdn.example.org": ["other"]}
    assert "SECRET" not in repr(hosts)


def test_note_host_is_capped():
    hosts = {}
    for i in range(MAX_REQUEST_HOSTS + 50):
        note_host(hosts, f"https://h{i}.example.com/", "image")
    note_host(hosts, "https://h0.example.com/a.js", "script")  # a known host still gains a type
    assert len(hosts) == MAX_REQUEST_HOSTS and hosts["h0.example.com"] == ["image", "script"]


def test_crawl_hands_the_hosts_on():
    seen = {"example.com": ["document"], "ads.example.net": ["script"]}
    r = crawl({"job_id": "j", "domain": "example.com"}, S, MemoryStore(),
              capture_fn=fake_capture(request_hosts=seen), robots_fn=allow)
    assert r.request_hosts == seen
    assert CrawlResult.from_dict(r.to_dict()).request_hosts == seen
    old = r.to_dict()
    del old["request_hosts"]  # a result from a crawler older than the field
    assert CrawlResult.from_dict(old).request_hosts == {}


def test_outside_hosts_drop_the_site_itself():
    site = SimpleNamespace(registrable_domain="haber.com.tr")
    result = CrawlResult(
        job_id="j", domain="haber.com.tr", requested_url="https://haber.com.tr/",
        final_url="https://www.haberler.com/", redirect_chain=[{"url": "https://haber.com.tr/"},
                                                               {"url": "https://www.haberler.com/"}],
        request_hosts={"haber.com.tr": ["document"], "static.haber.com.tr": ["image"],
                       "cdn.haberler.com": ["script"], "ads.adnet.com.tr": ["script", "image"],
                       "x.adnet.com.tr": ["xhr"], "93.184.215.14": ["image"], "-bad-.com": ["image"]})
    assert own_names(site, result) == {"haber.com.tr", "haberler.com"}
    assert outside_hosts(site, result) == {"ads.adnet.com.tr": ("adnet.com.tr", ["image", "script"]),
                                           "x.adnet.com.tr": ("adnet.com.tr", ["xhr"])}
