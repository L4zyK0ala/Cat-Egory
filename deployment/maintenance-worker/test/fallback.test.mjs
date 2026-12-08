// node --test deployment/maintenance-worker/test/*.test.mjs   (or npm test in that folder)
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { DOWN, handle, RETRY_AFTER, wantsPage } from "../src/fallback.js";

const page = readFileSync(new URL("../src/maintenance.html", import.meta.url), "utf8");
const HTML = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8";

function request(path = "/", { method = "GET", accept = HTML } = {}) {
  return new Request(`https://cat-egory.org${path}`, { method, headers: { accept } });
}

const answers = (status, body = "origin") => async () => new Response(body, { status });
const unreachable = async () => { throw new TypeError("fetch failed"); };

test("a working origin is passed through untouched", async () => {
  for (const status of [200, 301, 304, 404, 500]) {
    const original = new Response(status === 304 ? null : "origin", { status });
    const got = await handle(request(), { origin: async () => original, page });
    assert.equal(got, original, `status ${status}`);
  }
});

test("a page load gets the maintenance page when the tunnel is down", async () => {
  for (const status of DOWN) {
    const got = await handle(request("/domain/example.com"), { origin: answers(status), page });
    assert.equal(got.status, 503, `origin ${status}`);
    assert.equal(got.headers.get("retry-after"), RETRY_AFTER);
    assert.equal(got.headers.get("cache-control"), "no-store");
    assert.match(got.headers.get("content-type"), /^text\/html/);
    assert.equal(await got.text(), page);
  }
});

test("a page load gets the maintenance page when the origin cannot be reached at all", async () => {
  const got = await handle(request(), { origin: unreachable, page });
  assert.equal(got.status, 503);
  assert.equal(await got.text(), page);
});

test("HEAD gets the status and headers without a body", async () => {
  const got = await handle(request("/", { method: "HEAD" }), { origin: answers(530), page });
  assert.equal(got.status, 503);
  assert.equal(got.body, null);
});

test("scripts, styles and data requests keep the origin's own error", async () => {
  for (const accept of ["*/*", "application/json", "text/css,*/*;q=0.1", "text/x-component"]) {
    const got = await handle(request("/_next/static/chunk.js", { accept }), { origin: answers(530, "1033"), page });
    assert.equal(got.status, 530, accept);
    assert.equal(await got.text(), "1033");
  }
  const post = await handle(request("/api/submit", { method: "POST" }), { origin: answers(502), page });
  assert.equal(post.status, 502);
});

test("a non-page request with no origin answer at all gets a short plain 503", async () => {
  const got = await handle(request("/logo.svg", { accept: "image/*" }), { origin: unreachable, page });
  assert.equal(got.status, 503);
  assert.match(got.headers.get("content-type"), /^text\/plain/);
  assert.equal(got.headers.get("retry-after"), RETRY_AFTER);
});

test("only GET and HEAD page loads count as page loads", () => {
  assert.equal(wantsPage(request()), true);
  assert.equal(wantsPage(request("/", { method: "HEAD" })), true);
  assert.equal(wantsPage(request("/", { method: "POST" })), false);
  assert.equal(wantsPage(request("/", { accept: "*/*" })), false);
});

test("the page is self-contained: nothing is loaded from the offline origin or anywhere else", () => {
  assert.doesNotMatch(page, /<script|<img|<iframe|<link rel="stylesheet"|@import|url\(\s*["']?http/i);
  for (const [, url] of page.matchAll(/\s(?:src|href)="([^"]+)"/g)) {
    assert.ok(url.startsWith("data:") || url === "https://github.com/L4zyK0ala/Cat-Egory", url);
  }
  assert.match(page, /<meta http-equiv="refresh" content="60">/);
  assert.ok(page.length < 20_000, `${page.length} bytes`);
});

test("the copy follows documentation/VOICE.md: no semicolons in the Turkish text", () => {
  const body = page.slice(page.indexOf("<body>"));
  const text = body.replace(/<svg[\s\S]*?<\/svg>/g, "").replace(/<[^>]+>/g, " ");
  assert.doesNotMatch(text, /;/);
});
