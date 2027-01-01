"""Pages an authority put in a site's place: "this address has been closed", "this website has been seized".

Such a page carries state emblems and the names of ministries, so a model reads it as a government site. It is not:
the page says that the site that was here is gone. ``notice`` tells two kinds apart:

* ``seized``: the address itself was taken over. The old site is gone for everybody, so the site is recorded as
  parked (``engine.decide``), and a threat flag on it runs out like that of any other site taken down
  (``threats/lifecycle.py``).
* ``blocked``: an access ban shown by a network on the way. The site may well be up for others, and this page says
  nothing about what it is, so nothing is published from it.

A notice is short, says so in its title or at the top, and names an authority. A news story about a closed site, or a
shop that closed its own page for maintenance, is neither. A name only public bodies can register is never judged by this.
"""
from __future__ import annotations

import re
import unicodedata

from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models import ExtractedContent, ScanResult

NOTICE_SOURCE = "cat-egory-notice-rule"
SEIZED, BLOCKED = "seized", "blocked"
MAX_WORDS = 250  # the longest one seen (the FBI's, in several languages) is under 200
TOP = 600        # characters: the sentence itself stands at the top

# Lower case, accents folded, "ı" -> "i" (fold). The finished form only: "kapatıldı" is how the news tells it.
_SEIZED = re.compile(
    r"(internet|web) (adresi|sitesi)[^.]{0,60}erisime kapatilmis|alan adi[^.]{0,60}erisime kapatilmis|"
    r"\b(website|site|domain|domain name|domains|websites)( [a-z0-9.-]+)? (has|have) been seized|"
    r"\bseized by (the )?(federal|fbi|united states|u\.s\.|police|law enforcement|europol|national crime)|"
    r"(domain|webseite|website|seite|plattform)[^.]{0,60}beschlagnahmt")
_BLOCKED = re.compile(r"(internet|web) (adresi|sitesi)[^.]{0,200}erisim(e|i)? ?(engellenmis|engeli)|"
                      r"(internet|web) (adresine|sitesine)[^.]{0,200}erisim[^.]{0,20}engellenmis")
_AUTHORITY = re.compile(
    r"\b(bakanligi|jandarma|emniyet|masak|istihbarat|savciligi|mahkemesi|hakimligi|bilgi teknolojileri|btk|5651|"
    r"siber suclar)|\b(fbi|federal bureau|department of justice|law enforcement|europol|eurojust|interpol|police|"
    r"district court|homeland security|secret service|national crime agency|bundeskriminalamt|bka|polizei|"
    r"staatsanwaltschaft)\b")


def fold(text: str | None) -> str:
    text = (text or "").replace("İ", "i").replace("ı", "i").lower()
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def notice(title: str | None, text: str | None, words: int | None = None) -> str | None:
    """``"seized"``, ``"blocked"`` or None for an ordinary page."""
    body = " ".join(fold(text).split())
    if (words if words is not None else len(body.split())) > MAX_WORDS:
        return None
    head = f"{' '.join(fold(title).split())} . {body[:TOP]}"
    if not _AUTHORITY.search(f"{head} {body}"):
        return None
    return SEIZED if _SEIZED.search(head) else BLOCKED if _BLOCKED.search(head) else None


def notice_on(session: Session, name: str, scan: ScanResult | None) -> str | None:
    """The notice a stored scan of ``name`` shows."""
    from .registry_rules import rule_for

    if scan is None or scan.url_id is not None or rule_for(name) is not None:
        return None
    row = session.execute(select(ExtractedContent.text_excerpt, ExtractedContent.word_count)
                          .where(ExtractedContent.scan_result_id == scan.id)).first()
    return notice(scan.page_title, row.text_excerpt if row else None, row.word_count if row else None)
