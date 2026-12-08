// What the maintenance Worker decides, kept apart from the Workers runtime so `node --test` can run it.
//
// Every request to cat-egory.org goes to the origin (the Cloudflare Tunnel to the home server) unchanged. Only when
// the origin cannot answer does the visitor get the maintenance page instead of Cloudflare's own error:
// the tunnel is down (530, error 1033), Cloudflare cannot reach or hear back from the origin (52x), or the
// containers are restarting (502/503/504 during `make up`). A 500 or a 404 is the site's own answer and passes.

/** Origin statuses that mean "the site is not there", not "the site answered with an error". */
export const DOWN = new Set([502, 503, 504, 520, 521, 522, 523, 524, 525, 526, 527, 530]);

/** Seconds a client should wait before trying again (the page also reloads itself every minute). */
export const RETRY_AFTER = "60";

const PAGE_HEADERS = {
  "content-type": "text/html; charset=utf-8",
  "cache-control": "no-store",
  "retry-after": RETRY_AFTER,
  // the page is one self-contained document: inline style and drawings, no script, nothing fetched
  "content-security-policy":
    "default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
  "x-content-type-options": "nosniff",
  "referrer-policy": "no-referrer",
};

const PLAIN_HEADERS = {
  "content-type": "text/plain; charset=utf-8",
  "cache-control": "no-store",
  "retry-after": RETRY_AFTER,
};

/** A page load in a browser, not a script, an image or a client-side data request. */
export function wantsPage(request) {
  if (request.method !== "GET" && request.method !== "HEAD") return false;
  return (request.headers.get("accept") || "").includes("text/html");
}

/** The maintenance page, with status 503 so search engines keep the site's pages. */
export function maintenance(request, page) {
  return new Response(request.method === "HEAD" ? null : page, { status: 503, headers: PAGE_HEADERS });
}

/**
 * Answer one request. ``origin`` sends it on (``fetch`` in the Worker); ``page`` is the maintenance HTML.
 * Anything other than a page load keeps the origin's own error, or gets a short plain 503 when there is none.
 */
export async function handle(request, { origin, page }) {
  let response;
  try {
    response = await origin(request);
  } catch {
    response = undefined;
  }
  if (response && !DOWN.has(response.status)) return response;
  if (!wantsPage(request)) {
    return response ?? new Response("Cat-Egory is offline for a moment. Try again in a minute.\n",
                                    { status: 503, headers: PLAIN_HEADERS });
  }
  try {
    await response?.body?.cancel();   // we answer instead: let the origin's error body go
  } catch {
    // nothing to release
  }
  return maintenance(request, page);
}
