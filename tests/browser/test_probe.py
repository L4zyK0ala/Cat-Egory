"""The ad and tracker probe (crawler/probe.py) end to end: real Chromium → real egress proxy → local test sites.

Two Turkish sites load an ad network (an ad image: blocking it costs no text) and a library that renders the page
(blocking it empties the page). The probe must find the ad network harmless to block and the library breaking.
"""
import asyncio
import http.server
import socket
import threading

import pytest

from backend.app.adtech_auto import ads_txt, breakage, linked_hosts
from common.config import Settings
from crawler.egress_proxy import EgressProxy, ProxyConfig
from crawler.probe import probe

playwright = pytest.importorskip("playwright.sync_api")

PUBLIC_IP = "93.184.215.15"
SITES = ["haber.example.com", "magaza.example.com"]
DNS = {h: [PUBLIC_IP] for h in [*SITES, "ads.adnet.example.net", "adnet.example.net", "cdn.libco.example.org"]}
ARTICLE = " ".join(["Gündem haberleri ve son dakika gelişmeleri."] * 20)
PAGE = """<!doctype html><html lang="tr"><head><title>Haber</title></head>
<body><div id="app"></div><a href="/x">x</a><a href="http://go.adnet.example.net/app">Uygulamayı indir</a>
<a href="http://stats.adnet.example.net/me"><img src="http://ads.adnet.example.net/badge.png" alt=""></a>
<script src="http://ads.adnet.example.net/ad.js"></script>
<script src="http://cdn.libco.example.org/render.js"></script></body></html>"""
RENDER = f"document.getElementById('app').innerHTML = '<p>{ARTICLE}</p>' + '<a href=\"/a\">a</a>'.repeat(20);"
AD = "var i = document.createElement('img'); i.src = 'http://ads.adnet.example.net/banner.png'; document.body.append(i);"


class Site(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        host = (self.headers.get("Host") or "").split(":")[0]
        if self.path == "/robots.txt":
            return self._send(200, b"User-agent: *\nAllow: /\n", "text/plain")
        if self.path == "/ads.txt":
            if host == "haber.example.com":
                return self._send(200, b"adnet.example.net, 42, DIRECT\ngoogle.com, pub-1, RESELLER\n", "text/plain")
            return self._send(404, b"")
        if host == "cdn.libco.example.org":
            return self._send(200, RENDER.encode(), "application/javascript")
        if host == "ads.adnet.example.net":
            return self._send(200, AD.encode() if self.path == "/ad.js" else b"\x89PNG", "application/javascript")
        if host == "adnet.example.net":
            return self._send(200, b"<title>AdNet</title><p>Programmatic advertising for Turkish publishers.</p>")
        return self._send(200, PAGE.encode(), "text/html; charset=utf-8")

    def _send(self, status, body, ctype="text/html"):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def settings():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    closed = socket.socket()
    closed.bind(("127.0.0.1", 0))
    closed_port = closed.getsockname()[1]
    closed.close()

    def resolver(host, _port):
        if host not in DNS:
            raise socket.gaierror("nxdomain")
        return DNS[host]

    def override(address, p):
        assert address == PUBLIC_IP
        return ("127.0.0.1", port if p == 80 else closed_port)  # no https: the probe falls back to http

    proxy = EgressProxy(ProxyConfig(resolver=resolver, connect_override=override, token="proxy-secret"))
    loop = asyncio.new_event_loop()
    pport = loop.run_until_complete(proxy.start("127.0.0.1", 0))
    threading.Thread(target=loop.run_forever, daemon=True).start()
    s = Settings(_env_file=None, crawler_proxy_url=f"http://127.0.0.1:{pport}", crawler_chromium_sandbox=False,
                 egress_proxy_token="proxy-secret", crawler_navigation_timeout_ms=15_000)
    try:
        with playwright.sync_playwright() as p:
            p.chromium.launch(chromium_sandbox=False).close()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"Chromium not available: {exc}")
    yield s
    asyncio.run_coroutine_threadsafe(proxy.close(), loop).result(5)
    loop.call_soon_threadsafe(loop.stop)
    server.shutdown()


def test_blocking_an_ad_network_breaks_nothing(settings):
    result = probe({"name": "adnet.example.net", "sites": SITES}, settings)
    verdict, per_site = breakage(result["sites"])
    assert verdict == "ok", per_site
    assert all(s["requests_blocked"] >= 1 and s["text_kept"] >= 0.95 for s in per_site)
    assert ads_txt(result["sites"], "adnet.example.net") == (2, 1)
    # the "get the app" link would fail; the badge that links to its own statistics is not something visitors use
    assert linked_hosts(result["sites"]) == {"go.adnet.example.net": 2}
    assert "Programmatic advertising" in result["own"]["text"]


def test_blocking_a_rendering_library_breaks_the_page(settings):
    result = probe({"name": "libco.example.org", "sites": SITES}, settings)
    verdict, per_site = breakage(result["sites"])
    assert verdict == "broken" and per_site[0]["why"] == "lost visible text", per_site
    assert all(s["visits"] == 2 for s in per_site)  # a second pair of visits showed the same
    assert result["own"]["error"]  # it has no home page of its own
