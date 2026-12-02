/* Cat-Egory Guard — zero-tracking local threat & profile checker (Manifest V3).
 *
 * Privacy guarantee: only ONE periodic request is ever made to api.cat-egory.org:
 *   GET https://api.cat-egory.org/api/v1/feeds/guard.json[?profile=... | ?cats=...&security=...]
 * Every visited hostname is hashed locally with Web Crypto SHA-256 and checked against
 * the local prefix set in memory. No URL or hostname ever leaves the browser.
 */

const API_BASE = "https://api.cat-egory.org/api/v1/feeds";
const ALARM_NAME = "cat-egory-guard-sync";
const SYNC_MINUTES = 60;

const PROFILE_LABELS = {
  security: "Güvenlik (CC0)",
  family: "Aile Profili",
  business: "İş Yeri Profili",
  custom: "Özel Liste",
};

let prefixSet = new Set();
let enabled = true;
let profileMode = "security";
let customUrl = "";
let allowlist = new Set();
let sessionAllowed = new Set();
let blockedTotal = 0;
let blockedToday = 0;
let blockedDay = "";

function todayKey() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

async function updateBadge() {
  const today = todayKey();
  if (blockedDay !== today) {
    blockedDay = today;
    blockedToday = 0;
  }
  const prefix = enabled ? "icons/icon" : "icons/icon-off";
  if (chrome.action?.setIcon) {
    await chrome.action.setIcon({
      path: {
        16: `${prefix}-16.png`,
        32: `${prefix}-32.png`,
        48: `${prefix}-48.png`,
        128: `${prefix}-128.png`,
      },
    });
  }
  if (!chrome.action?.setBadgeText) return;
  if (!enabled || blockedToday === 0) {
    await chrome.action.setBadgeText({ text: "" });
  } else {
    await chrome.action.setBadgeBackgroundColor({ color: "#C8352B" });
    if (chrome.action.setBadgeTextColor) await chrome.action.setBadgeTextColor({ color: "#FFFFFF" });
    await chrome.action.setBadgeText({ text: String(blockedToday > 99 ? "99+" : blockedToday) });
  }
}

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

/** Resolve any pasted Cat-Egory feed URL (custom.rpz, custom.txt, profile-family.*, or guard.json) to a guard.json URL. */
function resolveGuardUrl(mode, rawCustomUrl) {
  if (mode === "family") return `${API_BASE}/guard.json?profile=family`;
  if (mode === "business") return `${API_BASE}/guard.json?profile=business`;
  if (mode === "custom" && !String(rawCustomUrl || "").trim()) {
    throw new Error("Özel liste için bir Cat-Egory liste URL'si girin.");
  }
  if (mode === "custom") {
    try {
      const u = new URL(rawCustomUrl.trim());
      if (u.origin !== "https://api.cat-egory.org") {
        throw new Error("Yalnızca https://api.cat-egory.org adresleri desteklenir.");
      }
      const p = u.pathname;
      if (p.endsWith("/guard.json")) return u.toString();
      if (/\/custom\.(rpz|txt|hosts|adblock)$/.test(p)) {
        return `${API_BASE}/guard.json${u.search}`;
      }
      if (/\/profile-family\.(rpz|txt|hosts|adblock)$/.test(p)) {
        return `${API_BASE}/guard.json?profile=family`;
      }
      if (/\/profile-business\.(rpz|txt|hosts|adblock)$/.test(p)) {
        return `${API_BASE}/guard.json?profile=business`;
      }
      if (/\/profile-security\.(rpz|txt|hosts|adblock)$/.test(p) || p.endsWith("/security.rpz")) {
        return `${API_BASE}/guard.json?profile=security`;
      }
      const single = p.match(/\/([a-z0-9-]+)\.(rpz|txt|hosts|adblock)$/);
      if (single) {
        return `${API_BASE}/guard.json?cats=${encodeURIComponent(single[1])}&security=false`;
      }
      throw new Error("Geçersiz Cat-Egory liste URL'si.");
    } catch (err) {
      throw new Error(err instanceof Error ? err.message : "Geçersiz URL.");
    }
  }
  return `${API_BASE}/guard.json`;
}

/** Allow-list entry -> bare hostname. Accepts "ornek.com", "*.ornek.com", "ornek.com/yol",
 * "ornek.com:8443" and full URLs such as "https://ornek.com/sayfa?x=1". */
function normalizeHost(raw) {
  let s = String(raw).trim().toLowerCase();
  if (!s) return "";
  if (s.includes("://")) {
    try {
      s = new URL(s).hostname;
    } catch {
      return "";
    }
  } else {
    s = s.split(/[/?#]/)[0].replace(/:\d+$/, "");
  }
  return s.replace(/^\*\./, "").replace(/^\.+|\.+$/g, "");
}

function parseAllowlist(raw) {
  if (!Array.isArray(raw)) return new Set();
  return new Set(raw.map(normalizeHost).filter(Boolean));
}

function isAllowedHost(host) {
  if (sessionAllowed.has(host)) return true;
  for (const c of hostCandidates(host)) {
    if (allowlist.has(c)) return true;
  }
  return false;
}

async function loadFromStorage() {
  const data = await chrome.storage.local.get([
    "prefixes", "enabled", "profileMode", "customUrl", "allowlist",
    "blockedTotal", "blockedToday", "blockedDay",
  ]);
  if (Array.isArray(data.prefixes)) prefixSet = new Set(data.prefixes);
  if (typeof data.enabled === "boolean") enabled = data.enabled;
  if (typeof data.profileMode === "string") profileMode = data.profileMode;
  if (typeof data.customUrl === "string") customUrl = data.customUrl;
  allowlist = parseAllowlist(data.allowlist);
  blockedTotal = Number(data.blockedTotal || 0);
  const today = todayKey();
  blockedDay = typeof data.blockedDay === "string" ? data.blockedDay : today;
  blockedToday = blockedDay === today ? Number(data.blockedToday || 0) : 0;
  if (chrome.storage.session) {
    const sess = await chrome.storage.session.get(["sessionAllowed"]);
    if (Array.isArray(sess.sessionAllowed)) sessionAllowed = new Set(sess.sessionAllowed);
  }
  await updateBadge();
}

/* MV3 service workers are stopped when idle and restarted by alarms, navigations and
 * messages with every module-level variable back at its default. Each listener awaits
 * ensureLoaded() so it never acts on defaults (security profile, protection on, empty
 * allowlist) instead of the user's saved settings. */
let ready = null;
function ensureLoaded() {
  if (!ready) {
    ready = loadFromStorage().catch((err) => {
      ready = null;
      throw err;
    });
  }
  return ready;
}

/** Re-sync when the stored list does not match the saved profile (e.g. after the old
 * restart bug replaced a family/business/custom list with the default security list). */
async function healStaleFeed() {
  await ensureLoaded();
  const { feedUrl } = await chrome.storage.local.get(["feedUrl"]);
  let target;
  try {
    target = resolveGuardUrl(profileMode, customUrl);
  } catch {
    return;
  }
  if (feedUrl && feedUrl !== target) await syncFeed(true);
}

async function syncFeed(force = false) {
  const stored = await chrome.storage.local.get(["etag", "feedUrl"]);
  let targetUrl;
  try {
    targetUrl = resolveGuardUrl(profileMode, customUrl);
  } catch (err) {
    await chrome.storage.local.set({ lastError: String(err.message || err) });
    return { ok: false, error: String(err.message || err) };
  }
  const headers = {};
  if (!force && stored.etag && stored.feedUrl === targetUrl) headers["If-None-Match"] = stored.etag;
  try {
    const res = await fetch(targetUrl, { headers, cache: "no-store" });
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
      feedUrl: targetUrl,
      etag: res.headers.get("ETag") || null,
      lastCheckedAt: new Date().toISOString(),
      lastError: null,
    });
    return { ok: true, unchanged: false, count: prefixSet.size };
  } catch (err) {
    await chrome.storage.local.set({ lastError: String(err.message || err) });
    return { ok: false, error: String(err.message || err) };
  }
}

chrome.runtime.onInstalled.addListener(async () => {
  await ensureLoaded();
  await syncFeed(true);
  chrome.alarms.create(ALARM_NAME, { periodInMinutes: SYNC_MINUTES });
});

chrome.runtime.onStartup.addListener(async () => {
  await ensureLoaded();
  chrome.alarms.create(ALARM_NAME, { periodInMinutes: SYNC_MINUTES });
});

chrome.alarms.onAlarm.addListener(async (alarm) => {
  if (alarm.name !== ALARM_NAME) return;
  await ensureLoaded();
  await syncFeed(false);
});

/* Last top-level host checked per tab. onBeforeNavigate only sees the first URL of a
 * navigation; HTTP redirects (URL shorteners, open redirects) and back/forward-cache
 * restores are caught in onCommitted, which skips the host onBeforeNavigate already
 * checked so a block is not counted twice. */
const checkedHost = new Map();

chrome.tabs.onRemoved?.addListener((tabId) => checkedHost.delete(tabId));

async function checkNavigation(details, phase) {
  if (details.frameId !== 0) return;
  let parsed;
  try {
    parsed = new URL(details.url);
  } catch {
    return;
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return;
  const host = parsed.hostname.toLowerCase();
  if (phase === "committed" && checkedHost.get(details.tabId) === host) return;
  checkedHost.set(details.tabId, host);

  await ensureLoaded();
  if (!enabled || prefixSet.size === 0) return;
  if (host === "cat-egory.org" || host.endsWith(".cat-egory.org") || host === "localhost") return;
  if (isAllowedHost(host)) return;

  for (const candidate of hostCandidates(host)) {
    const prefix = await sha256Prefix16(candidate);
    if (prefixSet.has(prefix)) {
      const today = todayKey();
      if (blockedDay !== today) {
        blockedDay = today;
        blockedToday = 0;
      }
      blockedToday += 1;
      blockedTotal += 1;
      await chrome.storage.local.set({ blockedToday, blockedTotal, blockedDay });
      await updateBadge();
      const label = PROFILE_LABELS[profileMode] || "Cat-Egory Guard";
      const warnUrl = chrome.runtime.getURL(
        `warning.html?host=${encodeURIComponent(candidate)}&url=${encodeURIComponent(details.url)}&profile=${encodeURIComponent(label)}`
      );
      chrome.tabs.update(details.tabId, { url: warnUrl });
      return;
    }
  }
}

chrome.webNavigation.onBeforeNavigate.addListener((details) => checkNavigation(details, "before"));
chrome.webNavigation.onCommitted.addListener((details) => checkNavigation(details, "committed"));

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg?.type === "sync") {
    loadFromStorage().then(() => syncFeed(true)).then(sendResponse);
    return true;
  }
  if (msg?.type === "toggle") {
    ensureLoaded()
      .then(() => {
        enabled = Boolean(msg.enabled);
        return chrome.storage.local.set({ enabled });
      })
      .then(() => updateBadge())
      .then(() => sendResponse({ ok: true, enabled }));
    return true;
  }
  if (msg?.type === "saveSettings") {
    ensureLoaded()
      .then(() => {
        profileMode = String(msg.profileMode || "security");
        customUrl = String(msg.customUrl || "").trim();
        const list = Array.isArray(msg.allowlist) ? msg.allowlist : [];
        allowlist = parseAllowlist(list);
        return chrome.storage.local.set({ profileMode, customUrl, allowlist: [...allowlist], etag: null });
      })
      .then(() => syncFeed(true))
      .then(sendResponse);
    return true;
  }
  if (msg?.type === "allowOnce" && msg.host) {
    const h = String(msg.host).toLowerCase();
    ensureLoaded()
      .then(() => {
        sessionAllowed.add(h);
        return chrome.storage.session
          ? chrome.storage.session.set({ sessionAllowed: [...sessionAllowed] })
          : undefined;
      })
      .then(() => sendResponse({ ok: true }));
    return true;
  }
  return false;
});

void healStaleFeed();
