const params = new URLSearchParams(location.search);
const host = (params.get("host") || "").toLowerCase();
const targetUrl = params.get("url") || "";
const profile = profileLabel(params.get("profile") || "security");

document.getElementById("host").textContent = host.replaceAll(".", "[.]");
document.getElementById("profile").textContent = profile;
document.getElementById("details").href = `https://cat-egory.org/domain/${encodeURIComponent(host)}`;

/* Back to the last page this tab showed before the blocked one. history.back() would reach the blocked address
 * again: Brave showed its own error page, Firefox could open the site from its back-forward cache. Without a
 * safe page (e.g. a link opened in a new tab) the tab is closed. */
document.getElementById("back").addEventListener("click", () => {
  let back = null;
  try {
    back = new URL(params.get("back") || "");
  } catch {
    back = null;
  }
  if (back && (back.protocol === "http:" || back.protocol === "https:")) location.replace(back.href);
  else chrome.runtime.sendMessage({ type: "closeTab" });
});

document.getElementById("proceed").addEventListener("click", async () => {
  let target;
  try {
    target = new URL(targetUrl);
  } catch {
    return;
  }
  if (target.protocol !== "http:" && target.protocol !== "https:") return;
  // allow the listed name the warning is about, so a redirect to its www. or another subdomain does not warn again
  const targetHost = target.hostname.toLowerCase();
  const allowHost = host && (targetHost === host || targetHost.endsWith(`.${host}`)) ? host : targetHost;
  await chrome.runtime.sendMessage({ type: "allowOnce", host: allowHost });
  location.replace(target.href);
});
