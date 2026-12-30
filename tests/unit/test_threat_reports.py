"""Reading published research (threats/reports.py): articles, the hosts their authors marked, the model's answer."""
import json
import time
from datetime import UTC, datetime

import pytest

from ai_providers.schemas import Completion
from threats.reports import (
    Feed,
    condense,
    feeds,
    file_hosts,
    indicator_files,
    interesting,
    judge,
    marked_hosts,
    only_host,
    parse_feed,
    patient,
    plain,
)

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
    condense("\n".join([text[:300]] * 3000) + text)
    file_hosts(text.encode())
    assert time.perf_counter() - began < 5


NAMES = [f"kit{i}.net" for i in range(40)]
LISTED = "Kit loads from first[.]net.\nPayload domains\n" + "\n".join(n.replace(".", "[.]") for n in NAMES) + "\nShops\n" \
         + "\n".join(f"hxxps://shop{i}[.]net/x" for i in range(6)) + "\nTwo more:\nlast1[.]net\nlast2[.]net"


def test_a_long_list_is_taken_as_a_whole_or_not_at_all():
    short, lists = condense(LISTED)
    assert [(x.id, len(x.hosts)) for x in lists] == [("L1", 40), ("L2", 6)] and "kit30" not in short
    assert "Payload domains\n[LIST L1: 40 names, beginning kit0.net, kit1.net" in short and "last1[.]net\nlast2[.]net" in short
    ask = says({"about": True, "delivery": ["first.net", "shop3.net", "good.com"], "lists": ["L1", "L9"]})
    got, _ = judge("Kit", LISTED, ask)
    assert got["hosts"] == ["first.net", *NAMES, "shop3.net"]                    # of the other list only the name it gave
    assert ask.prompts[0]["marked_hosts"] == ["first.net", "last1.net", "last2.net"]
    assert judge("Kit", LISTED, says({"about": False, "lists": ["L1"]}))[0]["hosts"] == []


def test_a_line_is_a_name_only_when_it_holds_nothing_else():
    assert [only_host(x) for x in ("evil[.]net", '"evil.net"', "hxxps[:]//a.evil[.]net/x?y=1", "http://evil.net")] == \
        ["evil.net", "evil.net", "a.evil.net", "evil.net"]
    assert not any(only_host(x) for x in ("evil.net is bad", "/loader.js", "a@evil.net", "1.2.3.4", "ftp://evil.net/", "v1", "",
                                          "evil.net/x y"))


def test_a_file_gives_the_first_name_of_each_line():
    data = ("﻿indicator,family,path\nevil1[.]net,Kit,/a/b.js\n\"evil2.net\",Kit,cdn.good.net\ndomain;evil3.net;x\n"
            f"install.sh,{'ab' * 32}\n1.2.3.4,Kit\n# note\nevil1.net,again\n").encode()
    assert file_hosts(data) == ["evil1.net", "evil2.net", "evil3.net"]


def test_files_come_only_from_the_publishers_own_account():
    asked = []

    def get(url):
        asked.append(url)
        if url.startswith("https://api.github.com/"):
            return json.dumps({"tree": [{"path": p, "type": "blob", "size": n} for p, n in (
                ("2026-12-Kit/domains.csv", 30), ("2026-12-Kit/sub/more.txt", 30), ("2026-12-Kit/sample.apk", 30),
                ("2026-12-Kit/huge.csv", 10**8), ("2026-12-Kit2/other.csv", 30), ("README.md", 30))]}).encode()
        return b"evil1.net\nevil2.net\n" if url.endswith("domains.csv") else b"no names here\n"

    html = """<a href="https://github.com/Lab/IOC/tree/master/2026-12-Kit">a</a>
    <a href="https://github.com/lab/IOC/tree/master/2026-12-Kit">b</a>
    <a href="https://github.com/attacker/kit/tree/main/lists">c</a> <a href="https://github.com/Lab/IOC">d</a>"""
    only, = indicator_files(html, ("Lab",), get)
    assert (only.id, only.file, only.hosts, only.begins) == ("F1", "2026-12-Kit/domains.csv", ["evil1.net", "evil2.net"],
                                                            ["evil1.net", "evil2.net"])
    assert asked == ["https://api.github.com/repos/Lab/IOC/git/trees/master?recursive=1",
                     "https://raw.githubusercontent.com/Lab/IOC/master/2026-12-Kit/domains.csv",
                     "https://raw.githubusercontent.com/Lab/IOC/master/2026-12-Kit/sub/more.txt"]
    assert indicator_files(html, (), get) == []
    ask = says({"about": True, "lists": ["F1"]})
    assert judge("Kit", "The names are in this repository.", ask, [only])[0]["hosts"] == ["evil1.net", "evil2.net"]
    assert ask.prompts[0]["files"] == [{"id": "F1", "file": "2026-12-Kit/domains.csv", "names": 2,
                                       "begins": ["evil1.net", "evil2.net"]}]


def test_the_table_at_the_end_of_a_long_article_is_read_with_its_words():
    text = "Intro\n" + "word " * 400 + "\n" + "filler line\n" * 5000
    text += "evil[.]net\nHoster\nDistribution website\n" + "end\n" * 3000
    ask = says({"about": True, "delivery": ["evil.net"]})
    assert judge("Kit", text, ask)[0]["hosts"] == ["evil.net"]
    article = ask.prompts[0]["article"]
    assert "Distribution website" in article and len(article) < 40_000


def test_an_answer_cut_short_is_an_error_not_an_empty_answer():
    with pytest.raises(ValueError, match="cut short after 3000"):
        judge("Kit", "x", lambda s, u: Completion(text="", model="m", output_tokens=3000, finish_reason="length"))


def test_a_model_that_thinks_for_ever_is_asked_to_answer_plainly():
    def thinks(system, user):
        return Completion(text="", model="m", input_tokens=100, output_tokens=10_000, finish_reason="length")

    thinks.provider = "evren"
    ask = patient(thinks, says({"about": True, "delivery": ["evil.net"]}))
    got, done = judge("Kit", "evil[.]net", ask)
    assert got["hosts"] == ["evil.net"] and (done.input_tokens, done.output_tokens, ask.provider) == (110, 10_005, "evren")
    assert patient(says({"about": True}), thinks)("s", "{}").output_tokens == 5   # a finished answer is not asked again
