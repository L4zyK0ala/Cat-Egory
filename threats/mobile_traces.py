"""Traces of phone-attacking kits in a scanned page. Pure functions: the crawler runs them on the page it just opened
(crawler/tasks.py), so nothing has to be fetched again; threats/mobile.py decides what a finding means.

Two things are looked for:

* **Traces** (``mobile_traces.yaml`` and the private file beside it): published signs of an exploit kit that somebody
  planted in a site: a host it loads code from, a path, a marker word in the code.
* **Android apps**: links on the page to an ``.apk`` file. On a page already confirmed as a threat (a fake bank, a fake
  parcel service) that is how the malware reaches the phone. The file is never downloaded.

Only requests, tags and scripts are searched. A security article that names a kit's domains in its text has no trace.
Our crawler is a desktop Chrome. A planted script that waits for an iPhone is still in the page and is found by the
address or the words in its code, though it loads nothing for us; one the server sends to iPhones alone is not.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import yaml

log = logging.getLogger("category.threats.mobile")

PUBLIC = Path(__file__).with_name("mobile_traces.yaml")
PRIVATE = Path(__file__).parent / "private" / "mobile_traces.yaml"
KINDS = ("host", "path", "mark")
MAX_FOUND = 20
MAX_APPS = 5
BEFORE, AFTER = 60, 100  # how much code around a trace is kept to show a person
MIN_VALUE = 5  # shorter words turn up by chance
TAG = re.compile(rb"<[a-zA-Z][^<>]{0,20000}>")
APK = re.compile(rb"""\shref\s*=\s*["']?([^"'<>\s]{1,1500})""", re.I)
WORD = re.compile(rb"[A-Za-z0-9_-]")


@dataclass(frozen=True)
class Trace:
    id: str
    kind: str
    value: str
    family: str | None = None
    source: str | None = None


def _read(path: Path) -> list[Trace]:
    if not path.is_file():
        return []
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out = []
    for raw in doc.get("traces") or []:
        t = Trace(id=str(raw["id"])[:60], kind=raw["kind"], value=str(raw["value"]).strip(),
                  family=(raw.get("family") or None), source=(raw.get("source") or None))
        if t.kind not in KINDS or len(t.value) < MIN_VALUE:
            raise ValueError(f"{path.name}: {t.id}: kind must be one of {KINDS}, value at least {MIN_VALUE} characters")
        out.append(Trace(t.id, t.kind, t.value.lower().rstrip("."), t.family, t.source) if t.kind == "host" else t)
    return out


def load(*paths: Path) -> tuple[Trace, ...]:
    traces = [t for p in paths for t in _read(p)]
    ids = [t.id for t in traces]
    if double := sorted({i for i in ids if ids.count(i) > 1}):
        raise ValueError(f"trace ids used twice: {', '.join(double)}")
    return tuple(traces)


@lru_cache(maxsize=1)
def default_traces() -> tuple[Trace, ...]:
    return load(PUBLIC, PRIVATE)


def _under(host: str, name: str) -> bool:
    return host == name or host.endswith("." + name)


def _word_at(code: bytes, word: bytes) -> int:
    """Where ``word`` stands on its own in ``code``, or -1."""
    at = -1
    while (at := code.find(word, at + 1)) >= 0:
        before, after = code[at - 1:at] if at else b"", code[at + len(word):at + len(word) + 1]
        if not WORD.match(before) and not WORD.match(after):
            return at
    return -1


def _around(code: bytes, at: int) -> str:
    text = code[max(0, at - BEFORE):at + AFTER].decode("utf-8", "replace")
    return re.sub(r"\s+", " ", "".join(c if c.isprintable() else " " for c in text)).strip()[:200]


def _place(url: str) -> str:
    """An address without its query: that part can carry a visitor's data."""
    parts = urlsplit(url)
    return f"{parts.hostname or ''}{parts.path}"[:200]


def _host_at(code: bytes, name: bytes) -> int:
    """Where an address on ``name``, or on a host under it, is written in ``code``, or -1."""
    at = -1
    while (at := code.find(name, at + 1)) >= 0:
        end = at + len(name)
        if WORD.match(code[end:end + 1]) or (code[end:end + 1] == b"." and WORD.match(code[end + 1:end + 2])):
            continue
        begin = at
        while begin and at - begin < 253 and (WORD.match(code[begin - 1:begin]) or code[begin - 1:begin] == b"."):
            begin -= 1
        if (begin == at or code[at - 1:at] == b".") and code[max(0, begin - 2):begin] == b"//":
            return begin
    return -1


def _split(url: str) -> tuple[str, str]:
    try:
        parts = urlsplit(url)
        return (parts.hostname or "").rstrip(".").lower(), parts.path
    except ValueError:
        return "", ""


def _code(html: bytes) -> tuple[list[bytes], bytes, bytes]:
    """The page's tags; those with the scripts between them, everything but the readable text; and the part that loads
    something, scripts and frames without the links. One pass over the page: it may be written to keep us busy."""
    tags, parts, loading, at = [], [], [], 0
    lower = html.lower()
    while m := TAG.search(html, at):
        tag, at = m.group(), m.end()
        tags.append(tag)
        parts.append(tag)
        if tag[:7].lower() in (b"<script", b"<iframe"):
            loading.append(tag)
        if tag[:7].lower() == b"<script":
            end = lower.find(b"</script", at)
            end = len(html) if end < 0 else end
            parts.append(html[at:end])
            loading.append(html[at:end])
            at = end
    return tags, b"\n".join(parts), b"\n".join(loading)


def look(html: bytes, urls: list[str], *, page_url: str | None = None,
         traces: tuple[Trace, ...] | None = None) -> list[dict]:
    """What one page shows: ``{"kind": "trace" | "app", "mark", "family", "detail"}``, at most ``MAX_FOUND``. ``urls``:
    the addresses the page asked for."""
    traces = default_traces() if traces is None else traces
    tags, code, loading = _code(html)
    asked = [(u, *_split(u)) for u in urls]
    found: list[dict] = []
    for t in traces:
        detail = None
        if t.kind == "host":
            detail = next((_place(u) for u, host, _ in asked if _under(host, t.value)), None)
            if detail is None and (at := _host_at(loading, t.value.encode())) >= 0:
                detail = _around(loading, at)
        elif t.kind == "path":
            detail = next((_place(u) for u, _, path in asked if t.value in path), None)
            if detail is None and (at := code.find(t.value.encode())) >= 0:
                detail = _around(code, at)
        elif (at := _word_at(code, t.value.encode())) >= 0:
            detail = _around(code, at)
        if detail is not None:
            found.append({"kind": "trace", "mark": t.id, "family": t.family, "detail": detail})
    return (found + _apps(tags, page_url))[:MAX_FOUND]


def _apps(tags: list[bytes], page_url: str | None) -> list[dict]:
    out: dict[str, dict] = {}
    for tag in tags:
        if not (m := APK.search(tag)):
            continue
        try:
            url = urljoin(page_url or "", m.group(1).decode("utf-8", "replace"))
            host, path = _split(url)
        except ValueError:
            continue
        if host and path.lower().endswith(".apk") and host not in out:
            out[host] = {"kind": "app", "mark": host[:120], "family": None, "detail": _place(url)}
            if len(out) >= MAX_APPS:
                break
    return list(out.values())


def look_safely(html: bytes, urls: list[str], page_url: str | None) -> list[dict] | None:
    """``look`` that never costs the scan: None (nobody looked) when it fails, for example on a broken trace file."""
    try:
        return look(html, urls, page_url=page_url)
    except Exception:  # noqa: BLE001 - logged; the scan goes on without it
        log.warning("mobile traces not looked for", exc_info=True)
        return None
