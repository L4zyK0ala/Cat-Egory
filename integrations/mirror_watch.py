"""Numbered mirror watcher for illegal-gambling and piracy domains in Certificate Transparency logs.

Illegal gambling and unlicensed streaming/piracy sites in Türkiye routinely rotate numbered domains
(``brand741.com`` → ``brand742.com`` → ``brand743.com``) as soon as an earlier address is blocked.
This module learns numbered stems directly from Cat-Egory's own published ``illegal-gambling`` and
``piracy`` domains, and flags newly-issued certificates sharing those stems so they enter routine
scanning quickly — without consuming the phishing fast-lane budget.

Anti-false-positive rules:
* Only stems extracted from active, published (``CLASSIFIED`` / ``VERIFIED``) ``illegal-gambling`` or
  ``piracy`` domains are watched.
* A stem must be ASCII letters only (``^[a-z]{5,}-?(\\d{1,5})$``) and not a generic/city stopword.
* A stem seen on only one domain must be ≥ 6 letters and must not have a plain calendar-year suffix
  (``1990..2035``). Two or more distinct numbered domains for the same stem qualify from 5 letters up.
* Domains already known in our database, restricted suffixes (``.gov.tr``, ``.edu.tr``, ``.gov``, …),
  top protected sites and official watched brands are never queued.
* Matches are queued with source ``ct-mirror-watch`` at routine priority (never fast lane) and are
  classified by the crawler + AI; ``classification.engine.mirror_rule`` then publishes an illegal-gambling answer
  from 0.50 and labels a parked page with a betting name by rule, instead of sending either to review.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from classification.registry_rules import rule_for
from common.domains import DomainError, normalize_domain
from database.models import ClassificationStatus, Domain

log = logging.getLogger("category.mirror_watch")

MIRROR_SOURCE = "ct-mirror-watch"
MIRROR_CATEGORIES = ("illegal-gambling", "piracy")
MIN_MULTI_STEM = 5
MIN_SINGLE_STEM = 6
_PATTERN = re.compile(r"^([a-z]{5,})-?(\d{1,5})$")
_RESTRICTED_TLDS = frozenset({"gov", "edu", "mil", "int"})

# Common generic English/Turkish words and major cities that often carry trailing numbers on benign sites
# (server12.com, istanbul34.com, haber24.com, online99.com, etc.).
GENERIC_STEMS: frozenset[str] = frozenset({
    "admin", "agency", "ankara", "antalya", "archive", "backup", "banka", "bilisim", "bursa",
    "camera", "canli", "channel", "cinema", "client", "cloud", "cluster", "company", "dergi",
    "design", "destek", "digital", "diziler", "doktor", "domain", "egitim", "emlak", "filmler",
    "finans", "forum", "galeri", "games", "group", "haber", "haberler", "hastane", "hosting",
    "hotel", "hukuk", "iletisim", "istanbul", "izmir", "kargo", "kitap", "konya", "kredi",
    "kripto", "library", "login", "market", "media", "mobile", "movies", "music", "muzik",
    "network", "office", "online", "otomobil", "oyunlar", "panel", "player", "portal", "project",
    "proxy", "radio", "resim", "router", "saglik", "school", "secure", "series", "server",
    "service", "sigorta", "sozluk", "sports", "staging", "store", "stream", "studio", "system",
    "tarif", "tatil", "teknoloji", "televizyon", "travel", "turkey", "turkiye", "turizm",
    "universite", "video", "weather", "website", "worker", "world", "yayin", "yazilim", "yemek",
})


@dataclass(frozen=True, slots=True)
class MirrorHit:
    name: str       # registrable ASCII domain
    stem: str       # matched stem, e.g. "betnano"
    category: str   # "illegal-gambling" | "piracy"
    example: str    # one already-published domain that taught us this stem


def _is_year(digits: str) -> bool:
    return len(digits) == 4 and 1990 <= int(digits) <= 2035


def _label(registrable: str, suffix: str) -> str:
    return registrable[: -len(suffix) - 1] if suffix and registrable.endswith("." + suffix) else registrable


def extract_stem(label: str) -> tuple[str, str] | None:
    """Return ``(stem, digits)`` if ``label`` looks like ``<letters><digits>`` or ``<letters>-<digits>``."""
    m = _PATTERN.match(label)
    return (m.group(1), m.group(2)) if m else None


@dataclass
class MirrorIndex:
    stems: dict[str, tuple[str, str]] = field(default_factory=dict)  # stem -> (category, example_domain)
    known: set[str] = field(default_factory=set)                      # registrable domains already known

    @classmethod
    def build(cls, rows: list[tuple[str, str]]) -> MirrorIndex:
        idx = cls()
        # (stem, category) -> list of (registrable, digits)
        grouped: dict[tuple[str, str], dict[str, str]] = {}
        for raw, category in rows:
            if category not in MIRROR_CATEGORIES:
                continue
            try:
                nd = normalize_domain(raw)
            except DomainError:
                continue
            idx.known.add(nd.registrable)
            label = _label(nd.registrable, nd.public_suffix)
            extracted = extract_stem(label)
            if extracted is None:
                continue
            stem, digits = extracted
            if stem in GENERIC_STEMS:
                continue
            grouped.setdefault((stem, category), {})[nd.registrable] = digits

        # Rank per stem so if a stem ever appears in both categories, the larger one wins deterministically.
        candidates: dict[str, list[tuple[int, str, str]]] = {}
        for (stem, category), members in grouped.items():
            count = len(members)
            if count >= 2 and len(stem) >= MIN_MULTI_STEM:
                pass
            elif count == 1 and len(stem) >= MIN_SINGLE_STEM and not _is_year(next(iter(members.values()))):
                pass
            else:
                continue
            example = sorted(members)[0]
            candidates.setdefault(stem, []).append((count, category, example))

        for stem, choices in candidates.items():
            choices.sort(key=lambda item: (-item[0], item[1]))
            _, category, example = choices[0]
            idx.stems[stem] = (category, example)
        return idx

    def _maybe(self, name: str) -> bool:
        """Cheap pre-filter before domain normalisation: only labels ending in a digit are tested."""
        parts = name.split(".")
        for label in parts[-3:-1]:
            if label and label[-1].isascii() and label[-1].isdigit():
                m = _PATTERN.match(label)
                if m and m.group(1) in self.stems:
                    return True
        return False

    def check(self, raw: str) -> MirrorHit | None:
        name = raw.strip().lower().rstrip(".").removeprefix("*.")
        if not name or not self.stems or " " in name or not self._maybe(name):
            return None
        try:
            nd = normalize_domain(name)
        except DomainError:
            return None
        if nd.registrable in self.known:
            return None
        if nd.public_suffix in _RESTRICTED_TLDS or rule_for(nd.registrable) is not None:
            return None
        extracted = extract_stem(_label(nd.registrable, nd.public_suffix))
        if extracted is None:
            return None
        stem, _ = extracted
        info = self.stems.get(stem)
        if info is None:
            return None
        category, example = info
        return MirrorHit(name=nd.registrable, stem=stem, category=category, example=example)


def load_mirror_index(session: Session) -> MirrorIndex:
    published = (ClassificationStatus.CLASSIFIED, ClassificationStatus.VERIFIED)
    rows = session.execute(
        select(Domain.normalized_domain, Domain.primary_category_id)
        .where(
            Domain.is_active,
            Domain.classification_status.in_(published),
            Domain.primary_category_id.in_(MIRROR_CATEGORIES),
        )
    ).all()
    return MirrorIndex.build([(d, c) for d, c in rows if d and c])
