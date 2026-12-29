"""The ad and tracker probe (backend/app/adtech_auto.py asks, the core worker judges).

For one candidate outside name it opens a few Turkish sites that load it, each twice: as it is, then with every
request to the name aborted, the way a DNS blocker would. It notes what the page holds both times (visible text,
links, links to the site itself, links to the name, loaded images), so the core worker can tell whether blocking the
name breaks the page; a page that looks broken is opened both ways once more (crawler/breakage.py). It also reads each site's
``ads.txt`` (the IAB list of companies a site sells ads through) and the name's own home page, for the model. Every
request goes through the egress proxy, robots.txt is honoured, nothing is stored but the numbers.
"""
from __future__ import annotations

import logging
import time
from urllib.parse import urlsplit

import httpx

from common.config import Settings

from .breakage import compare
from .egress_proxy import proxy_block_code
from .result import PROXY_NETWORK_CODES
from .robots import fetch_robots

log = logging.getLogger("category.crawler.probe")

MAX_ADS_TXT_BYTES = 256 * 1024
MAX_ADS_TXT_SYSTEMS = 300
OWN_TEXT_CHARS = 1500
SECOND_VISITS_UNTIL = 360.0  # seconds into the probe; the task stops at 600 (crawler/tasks.py)
PAGE_JS = """(name) => ({
  text: ((document.body && document.body.innerText) || "").length,
  links: document.links.length,
  own_links: (() => {
    const base = location.hostname.replace(/^www\\./, "");
    return Array.from(document.links).filter((a) => {
      const h = a.hostname.replace(/^www\\./, "");
      return h === base || h.endsWith("." + base) || base.endsWith("." + h);
    }).length;
  })(),
  // hosts of the blocked name that the page's own links lead to: with it blocked everywhere, a click on them fails
  // ("get the app" through app.adjust.com). A counter's badge that links to its statistics is not such a link.
  name_links: name ? Array.from(new Set(Array.from(document.links).filter((a) => {
    const under = (h) => h === name || h.endsWith("." + name);
    const from = (e) => { try { return under(new URL(e.src).hostname); } catch { return false; } };
    return /^https?:$/.test(a.protocol) && under(a.hostname) && !Array.from(a.querySelectorAll("img, iframe")).some(from);
  }).map((a) => a.hostname))).slice(0, 20) : [],
  images: Array.from(document.images).filter((i) => i.complete && i.naturalWidth > 1).length,
  elements: document.getElementsByTagName("*").length,
})"""


def matches(host: str, name: str) -> bool:
    host = host.rstrip(".").lower()
    return host == name or host.endswith("." + name)


def ads_txt_systems(body: str) -> list[str]:
    """The ad system domains an ads.txt names (first field of each record line), lower case, without duplicates."""
    out: list[str] = []
    for line in body.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or "=" in line.split(",", 1)[0]:  # comments and variables (contact=, subdomain=)
            continue
        system = line.split(",", 1)[0].strip().lower().rstrip(".")
        if system and " " not in system and system not in out:
            out.append(system)
            if len(out) >= MAX_ADS_TXT_SYSTEMS:
                break
    return out


def fetch_ads_txt(site: str, *, agent: str, proxy_url: str | None, proxy_token: str | None,
                  timeout: float = 8.0, transport: httpx.BaseTransport | None = None) -> list[str] | None:
    """The systems in the site's /ads.txt (https, else http), [] when there is none, None when it could not be read."""
    for scheme in ("https", "http"):
        try:
            with httpx.Client(proxy=proxy_url, timeout=timeout, follow_redirects=True, max_redirects=3,
                              transport=transport, headers={"User-Agent": agent}) as client:
                with client.stream("GET", f"{scheme}://{site}/ads.txt") as resp:
                    if proxy_block_code(resp.headers, proxy_token):
                        continue
                    if resp.status_code >= 400:
                        return []
                    if "text/plain" not in resp.headers.get("content-type", "text/plain").lower():
                        return []  # a site that answers every path with its home page
                    body = b""
                    for chunk in resp.iter_bytes():
                        body += chunk
                        if len(body) > MAX_ADS_TXT_BYTES:
                            break
        except httpx.HTTPError:
            continue
        return ads_txt_systems(body[:MAX_ADS_TXT_BYTES].decode("utf-8", errors="replace"))
    return None


def _load(browser, url: str, *, user_agent: str, settings: Settings, block: str | None) -> dict:
    """Open ``url`` once; with ``block`` every request to that name (and its subdomains) is aborted."""
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import TimeoutError as PlaywrightTimeout

    from .browser import classify_error

    out: dict = {"ok": False, "requests": 0, "blocked": 0}
    context = browser.new_context(user_agent=user_agent, accept_downloads=False, service_workers="block",
                                  viewport={"width": settings.crawler_viewport_width,
                                            "height": settings.crawler_viewport_height})

    def route(r) -> None:
        req = r.request
        if not req.url.startswith(("http://", "https://")) or req.resource_type == "media":
            r.abort()
            return
        out["requests"] += 1
        if out["requests"] > settings.crawler_max_requests_per_page:
            r.abort()
            return
        if block and matches(urlsplit(req.url).hostname or "", block):
            out["blocked"] += 1
            r.abort()
            return
        r.continue_()

    context.route("**/*", route)
    page = context.new_page()
    try:
        response = page.goto(url, wait_until="load", timeout=settings.crawler_navigation_timeout_ms)
        try:
            page.wait_for_load_state("networkidle", timeout=3000)
        except PlaywrightTimeout:
            pass
        if response is None:
            out["error"] = "no_response"
            return out
        token = settings.egress_proxy_token.get_secret_value() if settings.egress_proxy_token else None
        if code := proxy_block_code(response.all_headers(), token):
            out["error"] = PROXY_NETWORK_CODES.get(code, f"proxy_{code}")
            return out
        out.update(page.evaluate(PAGE_JS, block))
        out["status"] = response.status
        out["final_host"] = (urlsplit(page.url).hostname or "").lower()
        out["ok"] = True
    except PlaywrightTimeout:
        out["error"] = "timeout"
    except PlaywrightError as exc:
        out["error"] = classify_error(str(exc).splitlines()[0][:300])
    finally:
        context.close()
    return out


def visit_pair(load, url: str, name: str) -> dict:
    """The page as it is, then without the name (only when it opened at all)."""
    pair = {"normal": load(url, None)}
    if pair["normal"]["ok"]:
        pair["without"] = load(url, name)
    return pair


def visit_site(load, site: str, name: str, *, may_repeat) -> dict:
    """Both ways over https, or http when https does not answer, as the scan does; once more when it looks broken."""
    out: dict = {}
    for scheme in ("https", "http"):
        url = f"{scheme}://{site}/"
        out = visit_pair(load, url, name)
        if out["normal"]["ok"]:
            if compare(out["normal"], out["without"])["result"] == "broken" and may_repeat():
                out["again"] = visit_pair(load, url, name)
            break
    return out


def probe(payload: dict, settings: Settings) -> dict:
    """``payload``: ``name`` (the candidate), ``sites`` (Turkish sites that load it). Never raises for site errors."""
    from playwright.sync_api import sync_playwright

    from .browser import _launch, _visit

    name, sites = payload["name"], payload["sites"]
    token = settings.egress_proxy_token.get_secret_value() if settings.egress_proxy_token else None
    agent = settings.crawler_user_agent_token
    result: dict = {"name": name, "sites": [], "own": None}
    started = time.monotonic()
    with sync_playwright() as p:
        browser, _ = _launch(p, settings)
        try:
            probe_ctx = browser.new_context()
            user_agent = probe_ctx.new_page().evaluate("() => navigator.userAgent").replace("HeadlessChrome", "Chrome")
            probe_ctx.close()
            user_agent = f"{user_agent} {agent}"

            def load(url: str, block: str | None) -> dict:
                return _load(browser, url, user_agent=user_agent, settings=settings, block=block)

            for site in sites:
                entry: dict = {"site": site}
                decision = fetch_robots(site, agent=agent, proxy_url=settings.crawler_proxy_url, proxy_token=token)
                if not decision.allowed:
                    entry["skipped"] = decision.reason
                    result["sites"].append(entry)
                    continue
                entry.update(visit_site(load, site, name,
                                        may_repeat=lambda: time.monotonic() - started < SECOND_VISITS_UNTIL))
                entry["ads_txt"] = fetch_ads_txt(site, agent=agent, proxy_url=settings.crawler_proxy_url,
                                                 proxy_token=token)
                result["sites"].append(entry)
            decision = fetch_robots(name, agent=agent, proxy_url=settings.crawler_proxy_url, proxy_token=token)
            if decision.allowed:
                page = _visit(browser, f"https://{name}/", user_agent=user_agent, ignore_tls=False,
                              timeout=settings.crawler_navigation_timeout_ms, settings=settings)
                if page.error_code and page.error_code not in ("timeout", "download_refused"):
                    page = _visit(browser, f"http://{name}/", user_agent=user_agent, ignore_tls=False,
                                  timeout=settings.crawler_navigation_timeout_ms, settings=settings)
                result["own"] = {"status": page.http_status, "error": page.error_code or page.blocked_reason,
                                 "final_url": page.final_url, "title": (page.title or "")[:200],
                                 "description": (page.description or "")[:400],
                                 "text": (page.text or "")[:OWN_TEXT_CHARS]}
            else:
                result["own"] = {"error": f"robots_{decision.reason}"}
        finally:
            browser.close()
    return result
