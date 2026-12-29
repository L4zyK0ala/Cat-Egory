"""Traces of phone-attacking kits in a page (threats/mobile_traces.py)."""
import time

import pytest

from threats import mobile_traces
from threats.mobile_traces import Trace, load, look

TRACES = (Trace("h1", "host", "kit.example", "Coruna"), Trace("p1", "path", "/planted/loader.html"),
          Trace("m1", "mark", "data-kit-code", "DarkSword"))


def found(html, urls=(), page_url="https://site.com.tr/"):
    return [(f["kind"], f["mark"]) for f in look(html.encode(), list(urls), page_url=page_url, traces=TRACES)]


def test_hosts_count_only_when_the_page_loads_them():
    assert found("<p>x</p>", ["https://a.kit.example/x.js?victim=1"]) == [("trace", "h1")]
    assert found("<p>x</p>", ["https://notkit.example/x.js", "https://kit.example.com/"]) == []
    # an article about the kit: in its text, or as a link
    assert found('<p>kit.example serves /planted/loader.html with data-kit-code</p><a href="https://kit.example/">x</a>') == []


def test_a_script_that_waits_for_an_iphone_is_found_by_the_address_in_it():
    wait = '<script>if(/iPhone/.test(navigator.userAgent)){f.src="https://a.kit.example/x"}</script>'
    assert found(wait) == [("trace", "h1")]
    assert found('<iframe src="//kit.example/x"></iframe>') == [("trace", "h1")]
    assert found('<script>u="https://notkit.example/"; v="https://kit.example.com/"; w="kit.example"</script>') == []
    assert found('<script>x="https://a.b/kit.example"</script>') == []
    # the first mention does not count, a later one does
    assert found('<script>w="kit.example"; u="https://kit.example"</script>') == [("trace", "h1")]


def test_paths_and_marks_in_requests_tags_and_scripts():
    assert found("", ["https://site.com.tr/planted/loader.html"]) == [("trace", "p1")]
    assert found('<iframe src="/planted/loader.html"></iframe>') == [("trace", "p1")]
    assert found('<script>f.src="/planted/loader.html"</script>') == [("trace", "p1")]
    assert found('<div data-kit-code="7"></div>') == [("trace", "m1")]
    assert found('<div data-kit-codes="7" x-data-kit-code="1"></div>') == []


def test_the_detail_has_no_query_and_no_control_characters():
    one = look(b"", ["https://a.kit.example/x.js?mail=a@b.c"], traces=TRACES)[0]
    assert one == {"kind": "trace", "mark": "h1", "family": "Coruna", "detail": "a.kit.example/x.js"}
    assert look(b'<div\n\x00 data-kit-code="7">', [], traces=TRACES)[0]["detail"] == '<div data-kit-code="7">'


def test_android_apps_are_noted_once_per_host_and_never_fetched():
    html = """<a class="b" href="/app/Bank.APK?u=1">indir</a> <a href='https://cdn.files.example/x.apk'>x</a>
              <a href="https://cdn.files.example/y.apk">y</a> <a href="/apk-nedir">?</a> <p>dosya.apk</p>"""
    assert found(html) == [("app", "site.com.tr"), ("app", "cdn.files.example")]
    assert look(html.encode(), [], page_url="https://site.com.tr/", traces=())[0]["detail"] == "site.com.tr/app/Bank.APK"


@pytest.mark.parametrize("page", [b"<script>" * 250_000, b"<a" * 1_000_000, b"<a " + b"x" * 2_000_000, b"<" * 2_000_000,
                                  b"data-kit-code_" * 140_000, b"<script>" + b"data-kit-code_" * 140_000,
                                  b"<script>" + b"a.kit.example" * 150_000, b"<script>//" + b"a" * 1_000_000 + b".kit.example"])
def test_a_page_written_to_keep_us_busy_does_not(page):
    began = time.perf_counter()
    look(page, [], traces=TRACES)
    assert time.perf_counter() - began < 5


def test_an_open_script_is_read_to_the_end():
    assert found('<p>x</p><SCRIPT type="a">f("/planted/loader.html")') == [("trace", "p1")]


def test_trace_files(tmp_path):
    f = tmp_path / "t.yaml"
    f.write_text("traces:\n  - {id: a, kind: host, value: Kit.Example., family: Coruna}\n")
    assert load(f, tmp_path / "missing.yaml") == (Trace("a", "host", "kit.example", "Coruna"),)
    with pytest.raises(ValueError, match="used twice"):
        load(f, f)
    f.write_text("traces:\n  - {id: a, kind: mark, value: abc}\n")
    with pytest.raises(ValueError, match="at least"):
        load(f)
    load(mobile_traces.PUBLIC)


def test_a_broken_trace_file_does_not_cost_the_scan(monkeypatch):
    def broken():
        raise ValueError("bad file")

    monkeypatch.setattr(mobile_traces, "default_traces", broken)
    assert mobile_traces.look_safely(b"<p>x</p>", [], None) is None
