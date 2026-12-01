/* Cat-Egory Guard — zero-tracking local threat checker (Manifest V3).
 *
 * Privacy guarantee: only ONE periodic request is ever made:
 *   GET https://api.cat-egory.org/api/v1/feeds/guard.json
 * Every visited hostname is hashed locally with Web Crypto SHA-256 and checked against
 * the local prefix set in memory. No URL or hostname ever leaves the browser.
 */

const FEED_URL = "https://api.cat-egory.org/api/v1/feeds/guard.json";
const ALARM_NAME = "cat-egory-guard-sync";
const SYNC_MINUTES = 60;

let prefixSet = new Set();
let enabled = true;
let sessionAllowed = new Set();

async function sha256Prefix16(text) {
  const buf = new TextEncoder().encode(text);
  const hash = await crypto.subtle.digest("SHA-256", buf);
  const bytes = new Uint8Array(hash);
  let hex = "";
  for (let i = 0; i < 8; i++) hex += bytes[i].toString(16).padStart(2, "0");
  return hex;
}

/** Generate candidate hostnames from exact host up to registrable parent (a.b.c -> a.b.c, b.c). */
function hostCandidates(hostname) {
  const parts = hostname.toLowerCase().replace(/\.$/, "").split(".").filter(Boolean);
  const out = [];
  for (let i = 0; i <= parts.length - 2; i++) {
    out.push(parts.slice(i).join("."));
  }
  return out;
}

async function loadFromStorage() {
  const data = await chrome.storage.local.get(["prefixes", "enabled"]);
  if (Array.isArray(data.prefixes)) prefixSet = new Set(data.prefixes);
  if (typeof data.enabled === "boolean") enabled = data.enabled;
  if (chrome.storage.session) {
    const sess = await chrome.storage.session.get(["sessionAllowed"]);
    if (Array.isArray(sess.sessionAllowed)) sessionAllowed = new Set(sess.sessionAllowed);
  }
}

async function syncFeed(force = false) {
  const stored = await chrome.storage.local.get(["etag"]);
  const headers = {};
  if (!force && stored.etag) headers["If-None-Match"] = stored.etag;
  try {
    const res = await fetch(FEED_URL, { headers, cache: "no-store" });
    if (res.status === 304) {
      await chrome.storage.local.set({ lastCheckedAt: new Date().toISOString(), lastError: null });
      return { ok: true, unchanged: true, count: prefixSet.size };
    }
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const payload = await res.json();
    if (!Array.isArray(payload.prefixes)) throw new Error("invalid guard index");
    prefixSet = new Set(payload.prefixes);
    await chrome.storage.local.set({
      prefixes: payload.prefixes,
      count: payload.prefixes.length,
      version: payload.version || null,
      etag: res.headers.get("ETag") || null,
      lastCheckedAt: new Date().toISOString(),
      lastError: null,
    });
    return { ok: true, unchanged: false, count: prefixSet.size };
  } catch (err) {
    await chrome.storage.local.set({ lastError: String(err) });
    return { ok: false, error: String(err) };
  }
}

chrome.runtime.onInstalled.addListener(async () => {
  await loadFromStorage();
  await syncFeed(true);
  chrome.alarms.create(ALARM_NAME, { periodInMinutes: SYNC_MINUTES });
});

chrome.runtime.onStartup.addListener(async () => {
  await loadFromStorage();
  chrome.alarms.create(ALARM_NAME, { periodInMinutes: SYNC_MINUTES });
});

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === ALARM_NAME) void syncFeed(false);
});

chrome.webNavigation.onBeforeNavigate.addListener(async (details) => {
  if (details.frameId !== 0) return;
  if (prefixSet.size === 0) await loadFromStorage();
  if (!enabled || prefixSet.size === 0) return;

  let parsed;
  try {
    parsed = new URL(details.url);
  } catch {
    return;
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return;
  const host = parsed.hostname.toLowerCase();
  if (host === "cat-egory.org" || host.endsWith(".cat-egory.org") || host === "localhost") return;
  if (sessionAllowed.has(host)) return;

  for (const candidate of hostCandidates(host)) {
    const prefix = await sha256Prefix16(candidate);
    if (prefixSet.has(prefix)) {
      const warnUrl = chrome.runtime.getURL(
        `warning.html?host=${encodeURIComponent(candidate)}&url=${encodeURIComponent(details.url)}`
      );
      chrome.tabs.update(details.tabId, { url: warnUrl });
      return;
    }
  }
});

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg?.type === "sync") {
    syncFeed(true).then(sendResponse);
    return true;
  }
  if (msg?.type === "toggle") {
    enabled = Boolean(msg.enabled);
    chrome.storage.local.set({ enabled }).then(() => sendResponse({ ok: true, enabled }));
    return true;
  }
  if (msg?.type === "allowOnce" && msg.host) {
    const h = String(msg.host).toLowerCase();
    sessionAllowed.add(h);
    const save = chrome.storage.session
      ? chrome.storage.session.set({ sessionAllowed: [...sessionAllowed] })
      : Promise.resolve();
    save.then(() => sendResponse({ ok: true }));
    return true;
  }
  return false;
});
