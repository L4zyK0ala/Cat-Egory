/* Cat-Egory Guard — zero-tracking local threat & profile checker (Manifest V3).
 *
 * Privacy guarantee: only ONE periodic request is ever made to api.cat-egory.org:
 *   GET https://api.cat-egory.org/api/v1/feeds/guard.json?format=domains[&profile=... | &cats=...&security=...]
 * It downloads the (public) list; nothing about the browser is sent. Since 0.3.0 the list goes to the browser's
 * own blocker (declarativeNetRequest): a listed site is stopped before any request leaves, and our warning page
 * is shown instead. No URL or hostname ever leaves the browser.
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

let domainSet = new Set();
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

/** Generate candidate hostnames from exact host up to registrable parent (a.b.c -> a.b.c, b.c). */
function hostCandidates(hostname) {
  const parts = hostname.toLowerCase().replace(/\.$/, "").split(".").filter(Boolean);
  const out = [];
  for (let i = 0; i <= parts.length - 2; i++) {
    out.push(parts.slice(i).join("."));
  }
  return out;
}

/** The guard.json URL for a profile, asking for plain names (format=domains). */
function resolveGuardUrl(mode, rawCustomUrl) {
  const u = new URL(guardUrl(mode, rawCustomUrl));
  u.searchParams.set("format", "domains");
  return u.toString();
}

/** Resolve any pasted Cat-Egory feed URL (custom.rpz, custom.txt, profile-family.*, or guard.json) to a guard.json URL. */
function guardUrl(mode, rawCustomUrl) {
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
  for (const c of hostCandidates(host)) {
    if (allowlist.has(c) || sessionAllowed.has(c)) return true;
  }
  return false;
}

/* The browser's own blocker: one dynamic rule holds the whole list (subdomains included, as requestDomains
 * matches them), the allow list and our own site excluded; "proceed" on the warning page adds a session rule
 * that outranks it for that host until the browser closes. */
const DNR = chrome.declarativeNetRequest;
const RULE_BLOCK = 1;
const RULE_PROCEED = 2;
const NEVER_BLOCKED = ["cat-egory.org", "localhost"];

/** Lower-case ASCII (punycode) form the blocker accepts, or "" for something that is not a hostname. */
function asciiHost(host) {
  try {
    const h = new URL(`http://${host}/`).hostname;
    return /^[a-z0-9.-]+$/.test(h) && h.includes(".") || h === "localhost" ? h : "";
  } catch {
    return "";
  }
}

async function applyRules() {
  if (!DNR?.updateDynamicRules) return;
  const addRules = [];
  if (enabled && domainSet.size) {
    addRules.push({
      id: RULE_BLOCK,
      priority: 1,
      action: { type: "block" },
      condition: {
        requestDomains: [...domainSet],
        excludedRequestDomains: [...new Set([...NEVER_BLOCKED, ...[...allowlist].map(asciiHost).filter(Boolean)])],
        resourceTypes: ["main_frame"],
      },
    });
  }
  try {
    await DNR.updateDynamicRules({ removeRuleIds: [RULE_BLOCK], addRules });
  } catch (err) {  // the navigation listeners still warn, a moment later
    await chrome.storage.local.set({ lastError: `blocker: ${String(err.message || err)}` });
  }
}

async function applyProceedRules() {
  if (!DNR?.updateSessionRules) return;
  const addRules = sessionAllowed.size
    ? [{ id: RULE_PROCEED, priority: 2, action: { type: "allow" },
         condition: { requestDomains: [...sessionAllowed], resourceTypes: ["main_frame"] } }]
    : [];
  await DNR.updateSessionRules({ removeRuleIds: [RULE_PROCEED], addRules });
}

/** The listed name a hostname falls under (itself or a parent), or "". */
function listedName(host) {
  for (const c of hostCandidates(host)) {
    if (domainSet.has(c)) return c;
  }
  return "";
}

async function loadFromStorage() {
  const data = await chrome.storage.local.get([
    "domains", "enabled", "profileMode", "customUrl", "allowlist",
    "blockedTotal", "blockedToday", "blockedDay",
  ]);
  if (Array.isArray(data.domains)) domainSet = new Set(data.domains);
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
      await applyRules();
      return { ok: true, unchanged: true, count: domainSet.size };
    }
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const payload = await res.json();
    if (!Array.isArray(payload.domains)) throw new Error("invalid guard index");
    domainSet = new Set(payload.domains.map((d) => String(d).toLowerCase()));
    await chrome.storage.local.remove("prefixes");  // 0.2.x kept hashes
    await chrome.storage.local.set({
      domains: [...domainSet],
      count: domainSet.size,
      version: payload.version || null,
      feedUrl: targetUrl,
      etag: res.headers.get("ETag") || null,
      lastCheckedAt: new Date().toISOString(),
      lastError: null,
    });
    await applyRules();
    return { ok: true, unchanged: false, count: domainSet.size };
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
  await applyRules();
  chrome.alarms.create(ALARM_NAME, { periodInMinutes: SYNC_MINUTES });
});

chrome.alarms.onAlarm.addListener(async (alarm) => {
  if (alarm.name !== ALARM_NAME) return;
  await ensureLoaded();
  await syncFeed(false);
});

/* The last page each tab showed that was not blocked, for "Güvenli sayfaya dön": going back in history would
 * reach the blocked address again. Kept in session storage (memory, cleared when the browser closes) because the
 * background can be stopped between navigations; it never leaves the browser. */
async function lastSafe(tabId) {
  if (!chrome.storage.session) return "";
  const { safePages } = await chrome.storage.session.get(["safePages"]);
  return (safePages && safePages[tabId]) || "";
}

async function rememberSafe(details) {
  if (details.frameId !== 0 || !chrome.storage.session) return;
  let parsed;
  try {
    parsed = new URL(details.url);
  } catch {
    return;
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return;
  const { safePages = {} } = await chrome.storage.session.get(["safePages"]);
  safePages[details.tabId] = details.url;
  await chrome.storage.session.set({ safePages });
}

chrome.tabs.onRemoved.addListener(async (tabId) => {
  if (!chrome.storage.session) return;
  const { safePages } = await chrome.storage.session.get(["safePages"]);
  if (safePages && tabId in safePages) {
    delete safePages[tabId];
    await chrome.storage.session.set({ safePages });
  }
});

/* A blocked navigation can report both an error and a committed error page: warn once. */
const warned = new Map();

async function showWarning(tabId, name, url) {
  const last = warned.get(tabId);
  if (last && last.url === url && Date.now() - last.at < 5000) return;
  warned.set(tabId, { url, at: Date.now() });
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
  const back = await lastSafe(tabId);
  const warnUrl = chrome.runtime.getURL(
    `warning.html?host=${encodeURIComponent(name)}&url=${encodeURIComponent(url)}&profile=${encodeURIComponent(label)}`
    + (back ? `&back=${encodeURIComponent(back)}` : "")
  );
  chrome.tabs.update(tabId, { url: warnUrl });
}

/** A listed, not allowed top-level http(s) navigation: the name it falls under, else "". */
async function blockedName(details) {
  if (details.frameId !== 0) return "";
  let parsed;
  try {
    parsed = new URL(details.url);
  } catch {
    return "";
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return "";
  await ensureLoaded();
  if (!enabled || domainSet.size === 0) return "";
  const host = parsed.hostname.toLowerCase();
  if (NEVER_BLOCKED.some((n) => host === n || host.endsWith(`.${n}`)) || isAllowedHost(host)) return "";
  return listedName(host);
}

/* The browser's blocker stopped the request: the tab shows its error page, which we replace with ours. */
chrome.webNavigation.onErrorOccurred.addListener(async (details) => {
  const name = await blockedName(details);
  if (name) await showWarning(details.tabId, name, details.url);
});

/* What reaches a page without a new request (back/forward cache), or arrives before the rule is in place,
 * is caught when it commits. Browsers without declarativeNetRequest are checked before navigating too. */
chrome.webNavigation.onCommitted.addListener(async (details) => {
  const name = await blockedName(details);
  if (name) await showWarning(details.tabId, name, details.url);
  else await rememberSafe(details);
});
if (!DNR?.updateDynamicRules) {
  chrome.webNavigation.onBeforeNavigate.addListener(async (details) => {
    const name = await blockedName(details);
    if (name) await showWarning(details.tabId, name, details.url);
  });
}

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
      .then(() => applyRules())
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
      .then(async (res) => {
        await applyRules();  // the allow list changed even if the list could not be fetched
        sendResponse(res);
      });
    return true;
  }
  if (msg?.type === "closeTab" && _sender.tab?.id != null) {
    chrome.tabs.remove(_sender.tab.id);
    return false;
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
      .then(() => applyProceedRules())
      .then(() => sendResponse({ ok: true }));
    return true;
  }
  return false;
});

void healStaleFeed();
