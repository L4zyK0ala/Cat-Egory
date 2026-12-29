"""Reading published research (threats/reports.py): articles, the hosts their authors marked, the model's answer."""
import json
import time
from datetime import UTC, datetime

import pytest

from ai_providers.schemas import Completion
from threats.reports import Feed, feeds, interesting, judge, marked_hosts, parse_feed, plain

FEED = Feed("lab", "Lab", "https://blog.lab.example.com/feed")
RSS = """<?xml version="1.0"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
<title>Lab</title><link>https://blog.lab.example.com</link>
<item><title>Exploit kit &amp;amp; iPhones</title><link>https://blog.lab.example.com/kit?utm=1#top</link>
<pubDate>Mon, 28 Dec 2026 10:00:00 GMT</pubDate><description>short</description>
<content:encoded><![CDATA[<p>Sites load <b>evil[.]example[.]net</b></p>]]></content:encoded></item>
<item><title>Elsewhere</title><link>https://attacker.example.org/x</link><pubDate>Mon, 28 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>Script</title><link>javascript:alert(1)</link></item></channel></rss>"""


def says(answer):
    def ask(system, user):
        ask.prompts.append(json.loads(user))
        return Completion(text=json.dumps(answer), model="m", input_tokens=10, output_tokens=5)

    ask.prompts = []
    return ask


def test_a_feed_gives_the_publishers_own_articles():
    only, = parse_feed(RSS.encode(), FEED)
    assert (only.url, only.title) == ("https://blog.lab.example.com/kit", "Exploit kit & iPhones")
    assert only.published == datetime(2026, 12, 28, 10, tzinfo=UTC) and only.text == "Sites load evil[.]example[.]net"
    atom = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>T</title><link href="https://blog.lab.example.com/a"/>' \
           b"<published>2026-12-28T10:00:00Z</published><content>x</content></entry></feed>"
    assert parse_feed(atom, FEED)[0].published == datetime(2026, 12, 28, 10, tzinfo=UTC)
    with pytest.raises(ValueError, match="entities"):
        parse_feed(b'<!DOCTYPE x [<!ENTITY a "b">]><rss/>', FEED)


def test_only_defanged_names_are_marked():
    text = """Loaded from hxxps://cdn.evil[.]net/a.js?x=1 and evil2[.]net, evil3(.)net or evil4 [dot] net.
    See https://vendor.com/blog, good.com and google.com. Also hxxp://evil5.net/p and evil2[.]net again.
    Not a host: v1[.]2, arr[.]length()"""
    assert marked_hosts(text)[:5] == ["cdn.evil.net", "evil2.net", "evil3.net", "evil4.net", "evil5.net"]
    assert not {"vendor.com", "good.com", "google.com"} & set(marked_hosts(text))


def test_the_model_can_only_pick_what_the_author_marked():
    text = "GhostWave is served from evil[.]net. The shop victim[.]net was hacked. Visit good.com."
    ask = says({"about": True, "platforms": ["ios", "toaster"], "family": "GhostWave",
                "delivery": ["evil.net", "good.com", "made-up.net"]})
    got, _ = judge("Kit", text, ask)
    assert got == {"about": True, "platforms": ["ios"], "family": "GhostWave", "hosts": ["evil.net"]}
    assert ask.prompts[0]["marked_hosts"] == ["evil.net", "victim.net"]
    got, _ = judge("Kit", text, says({"about": True, "platforms": [], "family": "NotInTheText", "delivery": []}))
    assert got["family"] is None
    assert judge("Kit", text, says({"about": False, "delivery": ["evil.net"]}))[0]["hosts"] == []
    with pytest.raises(ValueError):
        judge("Kit", text, says({"delivery": []}))


def test_what_is_worth_reading():
    assert interesting("New Android banking trojan", "")
    assert interesting("Hacked shops", "Injected scripts on legitimate websites load evil[.]example[.]net")
    assert not interesting("Ransomware on a hypervisor", "The group used RDP and evil[.]example[.]net")
    assert not interesting("Quarterly results", "We grew")


def test_plain_text_leaves_scripts_and_menus_out():
    assert plain("<nav>menu</nav><p>a&amp;b</p><script>x</script><div>c<br>d</div><style>y") == "a&b\nc\nd"


def test_the_catalogue_is_sound():
    all_feeds = feeds()
    assert len({f.id for f in all_feeds}) == len(all_feeds) >= 10
    assert all(f.url.startswith("https://") and len(f.id) <= 40 for f in all_feeds)


@pytest.mark.parametrize("text", ["<script" * 200_000, "a[.]" * 100_000, "a." * 200_000, "hxxp://" * 100_000, "[" * 300_000,
                                  "a-" * 200_000, "<" * 300_000, "a [ . " * 80_000])
def test_a_page_written_to_keep_us_busy_does_not(text):
    began = time.perf_counter()
    marked_hosts(plain(text))
    marked_hosts(text[:400_000])
    assert time.perf_counter() - began < 5
