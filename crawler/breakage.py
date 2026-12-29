"""Does a page break without one outside name? Compares what the ad and tracker probe (crawler/probe.py) saw with and
without it. No imports from the browser side: the core worker (backend/app/adtech_auto.py) judges with the same rules.

One pair of visits is not enough to say *broken*. Slow pages time out on their own, and a page that shows a check or
other stories the second time looks changed: of the first 45 sites called broken in the tests of listed names, 38 were
timeouts or lost connections, mostly on the same few heavy sites, some before the name was even asked for. So the
probe opens a site that looks broken a second time, both ways, and only what breaks again counts.
"""
from __future__ import annotations

KEEP = 0.7          # without the name a page must keep this share of its visible text and links
MIN_TEXT = 200      # ... counted only on pages with at least this much text
MIN_LINKS = 10      # ... and this many links


def _share(after: int | None, before: int | None) -> float:
    return 1.0 if not before else round(min((after or 0) / before, 9.99), 3)


def compare(normal: dict | None, without: dict | None) -> dict:
    """One pair of visits: ok, broken, absent (the page did not ask for the name this time) or untested."""
    normal, without = normal or {}, without or {}
    if not normal.get("ok"):
        return {"result": "untested"}
    out: dict = {"requests_blocked": without.get("blocked", 0)}
    if not without.get("ok"):
        why = f"page failed: {without.get('error') or 'no page'}"
        if without.get("blocked"):
            return {**out, "result": "broken", "why": why}
        return {**out, "result": "untested", "why": f"{why}, before the name was asked for"}
    if not without.get("blocked"):
        return {**out, "result": "absent"}
    # links to the site itself when the probe counted them: an ad widget's own links are meant to go
    links = "own_links" if "own_links" in normal and "own_links" in without else "links"
    out["text_kept"] = _share(without.get("text"), normal.get("text"))
    out["links_kept"] = _share(without.get(links), normal.get(links))
    why = None
    if normal.get("final_host") and without.get("final_host") != normal.get("final_host"):
        why = "landed on another host"
    elif (without.get("status") or 0) >= 400 > (normal.get("status") or 0):
        why = f"HTTP {without.get('status')}"
    elif (normal.get("text") or 0) >= MIN_TEXT and out["text_kept"] < KEEP:
        why = "lost visible text"
    elif (normal.get(links) or 0) >= MIN_LINKS and out["links_kept"] < KEEP:
        why = "lost links"
    return {**out, "result": "broken", "why": why} if why else {**out, "result": "ok"}


def site_breakage(entry: dict) -> dict:
    """One site's result. ``entry["again"]`` holds the second pair of visits, made when the first looked broken."""
    site = {"site": entry.get("site")}
    if entry.get("skipped"):
        return {**site, "result": "untested"}
    first = compare(entry.get("normal"), entry.get("without"))
    if first["result"] != "broken":
        return {**site, **first}
    again = entry.get("again")
    if again:
        second = compare(again.get("normal"), again.get("without"))
        return {**site, **second, "visits": 2, "first_visit": first["why"]}
    if not (entry.get("without") or {}).get("ok"):  # no time for a second pair: one failed page says nothing
        return {**site, **first, "result": "untested"}
    return {**site, **first}
