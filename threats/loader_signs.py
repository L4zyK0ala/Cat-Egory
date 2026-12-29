"""How a planted loader behaves, whatever kit it belongs to. Pure functions over a page's HTML.

``mobile_traces.py`` knows kits by name, after somebody published them. This looks for what such a loader has to do:

* ``frame`` + ``hidden``: it opens a frame nobody is meant to see (one pixel, off the screen, transparent);
* ``gate``: it asks which phone the visitor has before it does anything;
* ``decode``: it builds its code from encoded text;
* ``free``: it comes from a free hosting name anybody can take in a minute (``*.pages.dev``, ``*.duckdns.org``).

Each is common on honest pages: consent tools open hidden frames, shops ask for iPhones. What makes a finding is a sign
together with an outside host hardly any other site uses, and that needs the measurements of the core worker, so this
module only reports: ``{"host", "signs", "shape", "detail"}``. ``shape`` is the script without its names, numbers and
addresses: the same loader on two sites has the same shape although its address and its customer number differ.
"""
from __future__ import annotations

import hashlib
import re
from html import unescape
from urllib.parse import urlsplit

MAX_SCRIPT = 200_000   # longer inline scripts are whole applications
MAX_FOUND = 30
MAX_CODE_HOSTS = 300
MAX_HOSTS = 5          # a script that names more outside hosts is a configuration, not a loader
# seen on half the web, in hidden frames and phone checks of their own
EVERYWHERE = frozenset({
    "googletagmanager.com", "google.com", "gstatic.com", "googleapis.com", "google-analytics.com", "doubleclick.net",
    "googlesyndication.com", "facebook.com", "facebook.net", "youtube.com", "youtube-nocookie.com", "w3.org", "schema.org",
    "apple.com", "jquery.com", "cloudflare.com", "jsdelivr.net", "wordpress.org", "wp.com",
})
FREE_HOSTS = (
    "pages.dev", "workers.dev", "r2.dev", "github.io", "gitlab.io", "vercel.app", "netlify.app", "web.app",
    "firebaseapp.com", "onrender.com", "glitch.me", "surge.sh", "trycloudflare.com", "ngrok.io", "ngrok-free.app",
    "duckdns.org", "ddns.net", "hopto.org", "zapto.org",
)
URL = re.compile(rb"(?:https?:)?\\?/\\?/([a-zA-Z0-9][a-zA-Z0-9.-]{2,252}\.[a-zA-Z]{2,24})(?![a-zA-Z0-9.-])")
VALUE = rb"""\s*=\s*(?:"([^"]{0,3000})"|'([^']{0,3000})'|([^\s"'>]{1,3000}))"""
ATTR = {n: re.compile(rb"\s" + n.encode() + VALUE, re.I)
        for n in ("src", "style", "width", "height", "type")}
TAG = re.compile(rb"<(?:script|iframe)\b[^<>]{0,20000}>", re.I)
FRAME = re.compile(rb"createElement\(\s*[\"']iframe[\"']|<iframe", re.I)
HIDDEN = re.compile(rb"opacity\s*[:=]\s*[\"']?0(?![.\d])|(?:left|top)\s*[:=]\s*[\"']?-\d{3,}"
                    rb"|(?:width|height)\s*[:=]\s*[\"']?[01](?:px)?\s*[;\"',]"
                    rb"|visibility\s*[:=]\s*[\"']?hidden|display\s*[:=]\s*[\"']?none", re.I)
GATE = re.compile(rb"iPhone|iPad|iPod|\bCriOS\b|CPU (?:iPhone )?OS|maxTouchPoints", re.I)
DECODE = re.compile(rb"\batob\s*\(|fromCharCode|\bunescape\s*\(|\beval\s*\(|new Function\s*\(", re.I)


def _under(host: str, names) -> bool:
    parts = host.split(".")
    return any(".".join(parts[i:]) in names for i in range(len(parts)))


def _attr(tag: bytes, name: str) -> str:
    m = ATTR[name].search(tag)
    return unescape(next((g for g in m.groups() if g is not None), b"").decode("utf-8", "replace")).strip() if m else ""


def _host(url: str) -> str:
    try:
        return (urlsplit(url if "//" in url else "").hostname or "").rstrip(".").lower()
    except ValueError:
        return ""


def _outside(hosts, page_host: str) -> list[str]:
    """Hosts that are neither the site's own (same last two labels, near enough here) nor on half the web."""
    own = ".".join(page_host.lower().removeprefix("www.").split(".")[-3:])
    out = []
    for h in hosts:
        h = h.lower().rstrip(".")
        if h and h not in out and not _under(h, EVERYWHERE) and not (h == own or h.endswith("." + own) or own.endswith("." + h)):
            out.append(h)
    return out


def code_hosts(html: bytes) -> list[str]:
    """Every host written in the page's scripts and frames, whether the page asked for it or not: a planted script that
    waits for an iPhone never does here. The core worker compares them with the traces it has learned."""
    out: dict[str, None] = {}
    at, lower = 0, html.lower()
    while m := TAG.search(html, at):
        code, at = m.group(), m.end()
        if code[:7].lower() == b"<script":
            end = lower.find(b"</script", at)
            end = len(html) if end < 0 else end
            code, at = code + html[at:end], end
        for found in URL.finditer(code):
            out[found.group(1).decode("ascii").lower()] = None
            if len(out) >= MAX_CODE_HOSTS:
                return list(out)
    return list(out)


def shape(code: bytes) -> str:
    """A fingerprint of what the script does: strings, numbers and spacing left out."""
    text = re.sub(rb"\"[^\"\n]{0,2000}\"|'[^'\n]{0,2000}'|`[^`]{0,2000}`", b"S", code)
    text = re.sub(rb"/\*.{0,2000}?\*/", b"", text, flags=re.S)
    text = re.sub(rb"\d+", b"0", text)
    return hashlib.sha256(re.sub(rb"\s+", b"", text)).hexdigest()[:16]


def _show(code: bytes, at: int = 0) -> str:
    text = code[max(0, at - 80):at + 240].decode("utf-8", "replace")
    return re.sub(r"\s+", " ", "".join(c if c.isprintable() else " " for c in text)).strip()[:300]


def _script(code: bytes, page_host: str) -> list[dict]:
    signs = [name for name, rx in (("frame", FRAME), ("hidden", HIDDEN), ("gate", GATE), ("decode", DECODE)) if rx.search(code)]
    framed = "frame" in signs and "hidden" in signs
    if not framed and "gate" not in signs and "decode" not in signs:
        return []
    named = list(URL.finditer(code))
    hosts = _outside((m.group(1).decode("ascii", "replace") for m in named), page_host)
    if len(hosts) > MAX_HOSTS:
        return []
    mark = shape(code)
    if not hosts:  # a hidden frame whose address is itself encoded
        return [{"host": None, "signs": signs, "shape": mark, "detail": _show(code)}] if framed and "decode" in signs else []
    at = {m.group(1).decode("ascii", "replace").lower(): m.start() for m in reversed(named)}
    return [{"host": h, "signs": signs + (["free"] if _under(h, FREE_HOSTS) else []), "shape": mark,
             "detail": _show(code, at.get(h, 0))} for h in hosts]


def signs(html: bytes, page_host: str) -> list[dict]:
    """What on the page behaves like a planted loader; at most ``MAX_FOUND``. One pass, whatever the page holds."""
    out: list[dict] = []
    at, lower = 0, html.lower()
    while len(out) < MAX_FOUND and (m := TAG.search(html, at)):
        tag, at = m.group(), m.end()
        kind = tag[:7].lower()
        if kind == b"<iframe":
            host = _outside([_host(_attr(tag, "src"))], page_host)
            small = _attr(tag, "width").rstrip("px") in ("0", "1") or _attr(tag, "height").rstrip("px") in ("0", "1")
            if host and (small or HIDDEN.search(_attr(tag, "style").encode() + b";")):
                out.append({"host": host[0], "signs": ["frame", "hidden", *(["free"] if _under(host[0], FREE_HOSTS) else [])],
                            "shape": "iframe", "detail": _show(tag)})
        elif kind == b"<script":
            end = lower.find(b"</script", at)
            end = len(html) if end < 0 else end
            code, at = html[at:end], end
            if src := _attr(tag, "src"):
                host = _outside([_host(src)], page_host)
                if host and _under(host[0], FREE_HOSTS):
                    out.append({"host": host[0], "signs": ["free"], "shape": "script", "detail": _show(tag)})
            elif len(code) <= MAX_SCRIPT and "json" not in _attr(tag, "type").lower():
                out += _script(code, page_host)
    return out[:MAX_FOUND]
