import asyncio
import json
from datetime import UTC, datetime

import fakeredis

from common.config import Settings
from integrations.brand_watch import default_watchlist
from integrations.ct_watch import Pipeline, admit, admit_mirror, scan_mirrors
from integrations.lookalike import TopIndex
from integrations.mirror_watch import MirrorIndex, extract_stem


def test_extract_stem_accepts_numbered_labels_and_rejects_short_or_plain():
    assert extract_stem("betnano742") == ("betnano", "742")
    assert extract_stem("matbet-394") == ("matbet", "394")
    assert extract_stem("dizipal604") == ("dizipal", "604")
    assert extract_stem("bet9") is None       # stem < 5 chars
    assert extract_stem("betnano") is None    # no digits
    assert extract_stem("123456") is None     # digits only
    assert extract_stem("bet12nano34") is None


def test_build_anti_false_positive_rules():
    idx = MirrorIndex.build([
        ("betnano741.com", "illegal-gambling"),       # len 7, single non-year -> accepted
        ("pinup101.com", "illegal-gambling"),         # len 5, two distinct -> accepted
        ("pinup102.com", "illegal-gambling"),
        ("short101.com", "illegal-gambling"),         # len 5, only 1 -> rejected
        ("yearly2025.com", "illegal-gambling"),       # single domain ending in year 1990..2035 -> rejected
        ("multiyr2024.com", "piracy"),                # two domains -> accepted even if one looks like a year
        ("multiyr2025.com", "piracy"),
        ("server123.com", "piracy"),                  # generic stopword -> rejected
        ("istanbul34.com", "illegal-gambling"),       # generic city stopword -> rejected
        ("dizipal604.com", "piracy"),                 # piracy stem -> accepted
        ("newsroom42.com", "news"),                   # non-mirror category -> ignored
    ])
    assert set(idx.stems) == {"betnano", "pinup", "multiyr", "dizipal"}
    assert idx.stems["betnano"] == ("illegal-gambling", "betnano741.com")
    assert idx.stems["dizipal"] == ("piracy", "dizipal604.com")


def test_check_matches_new_mirror_and_skips_known_or_restricted():
    idx = MirrorIndex.build([
        ("betnano741.com", "illegal-gambling"),
        ("dizipal604.com", "piracy"),
    ])
    hit = idx.check("www.betnano742.com")
    assert hit is not None
    assert (hit.name, hit.stem, hit.category, hit.example) == (
        "betnano742.com",
        "betnano",
        "illegal-gambling",
        "betnano741.com",
    )
    assert idx.check("*.dizipal-605.xyz").name == "dizipal-605.xyz"
    assert idx.check("betnano741.com") is None       # already known in DB
    assert idx.check("betnano742.gov.tr") is None    # restricted .gov.tr suffix
    assert idx.check("betnano742.edu") is None       # restricted .edu TLD
    assert idx.check("betnano.com") is None          # no digits
    assert idx.check("unrelated742.com") is None


def test_scan_mirrors_skips_protected_and_dedupes_subdomains():
    idx = MirrorIndex.build([("betnano741.com", "illegal-gambling")])
    top = TopIndex.build(["betnano742.com"])
    hits = scan_mirrors(
        ["a.betnano742.com", "www.betnano743.com", "m.betnano743.com", "betnano744.com"],
        idx,
        watchlist=default_watchlist(),
        top=top,
        skip={"betnano744.com"},
    )
    assert hits == [("betnano743.com", "illegal-gambling (betnano*, like betnano741.com)")]


def test_admit_mirror_uses_separate_budget_from_brand_watch():
    r = fakeredis.FakeRedis()
    s = Settings(_env_file=None, ct_watch_max_per_hour=1, ct_mirror_max_per_hour=2, mirror_watch_enabled=True)
    now = datetime(2026, 11, 29, 12, tzinfo=UTC)

    # Exhaust brand watch budget first
    assert admit(r, "garanti-fake.com", s, now)
    assert not admit(r, "ziraat-fake.com", s, now)

    # Mirror budget is completely independent
    assert admit_mirror(r, "betnano742.com", s, now)
    assert not admit_mirror(r, "betnano742.com", s, now)  # deduped
    assert admit_mirror(r, "betnano743.com", s, now)
    assert not admit_mirror(r, "betnano744.com", s, now)  # cap reached
    assert admit_mirror(r, "betnano744.com", s, now.replace(hour=13))

    # Disabled setting refuses everything
    off = Settings(_env_file=None, mirror_watch_enabled=False, ct_mirror_max_per_hour=10)
    assert not admit_mirror(r, "betnano745.com", off, now)


def test_pipeline_routes_mirrors_separately_from_brand_lookalikes():
    mirrors = MirrorIndex.build([("betnano741.com", "illegal-gambling")])
    brand_stored: list[tuple[str, str]] = []
    mirror_stored: list[tuple[str, str]] = []

    class FakeStream:
        def __init__(self, messages):
            self.messages = messages

        def __aiter__(self):
            return self._gen()

        async def _gen(self):
            for m in self.messages:
                yield m

    messages = [
        json.dumps({"data": ["garantibbva-giris.com", "www.betnano742.com", "betnano741.com", "example.org"]}),
    ]

    async def run_pipe():
        pipe = Pipeline(
            default_watchlist(),
            lambda hits: (brand_stored.extend(hits), len(hits))[1],
            mirrors=mirrors,
            mirror_store_fn=lambda hits: (mirror_stored.extend(hits), len(hits))[1],
        )
        await pipe.read(FakeStream(messages))
        tasks = [
            asyncio.create_task(pipe.match()),
            asyncio.create_task(pipe.write()),
            asyncio.create_task(pipe.write_mirrors()),
        ]
        while pipe.messages.qsize() or pipe.hits.qsize() or pipe.mirror_hits.qsize():
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.05)
        for t in tasks:
            t.cancel()
        return pipe.stats

    stats = asyncio.run(run_pipe())
    assert stats.hits == 1 and stats.queued == 1
    assert stats.mirror_hits == 1 and stats.mirror_queued == 1
    assert brand_stored == [("garantibbva-giris.com", "Garanti BBVA (bank)")]
    assert mirror_stored == [("betnano742.com", "illegal-gambling (betnano*, like betnano741.com)")]
