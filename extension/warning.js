const params = new URLSearchParams(location.search);
const host = (params.get("host") || "").toLowerCase();
const targetUrl = params.get("url") || "";
const profile = params.get("profile") || "Güvenlik";

document.getElementById("host").textContent = host.replaceAll(".", "[.]");
document.getElementById("profile").textContent = profile;
document.getElementById("details").href = `https://cat-egory.org/domain/${encodeURIComponent(host)}`;

document.getElementById("back").addEventListener("click", () => {
  if (history.length > 1) history.back();
  else window.close();
});

document.getElementById("proceed").addEventListener("click", async () => {
  let target;
  try {
    target = new URL(targetUrl);
  } catch {
    return;
  }
  if (target.protocol !== "http:" && target.protocol !== "https:") return;
  await chrome.runtime.sendMessage({ type: "allowOnce", host: target.hostname.toLowerCase() });
  location.replace(target.href);
});
