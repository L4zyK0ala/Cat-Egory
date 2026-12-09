function todayKey() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

async function render() {
  const data = await chrome.storage.local.get([
    "enabled", "count", "profileMode", "lastCheckedAt", "lastError",
    "blockedToday", "blockedTotal", "blockedDay",
  ]);
  const on = data.enabled !== false;
  const btn = document.getElementById("toggle");
  const status = document.getElementById("status");
  const dot = document.getElementById("dot");
  btn.textContent = msg(on ? "btnOn" : "btnPaused");
  btn.className = on ? "on" : "off";
  dot.className = on ? "dot on" : "dot off";
  status.textContent = msg(on ? "popupOn" : "popupOff");

  const todayCount = data.blockedDay === todayKey() ? Number(data.blockedToday || 0) : 0;
  const totalCount = Number(data.blockedTotal || 0);
  document.getElementById("today").textContent = num(todayCount);
  document.getElementById("total").textContent = num(totalCount);

  const count = num(data.count);
  const prof = profileLabel(data.profileMode || "security");
  const when = data.lastCheckedAt ? new Date(data.lastCheckedAt).toLocaleTimeString(LANG, { hour: "2-digit", minute: "2-digit" }) : "–";
  document.getElementById("profile").textContent = prof;
  document.getElementById("count").textContent = count;
  document.getElementById("when").textContent = when;
  const errEl = document.getElementById("err");
  if (data.lastError) {
    errEl.textContent = msg("errorPrefix", [String(data.lastError)]);
    errEl.style.display = "block";
  } else {
    errEl.textContent = "";
    errEl.style.display = "none";
  }
}

document.getElementById("toggle").addEventListener("click", async () => {
  const data = await chrome.storage.local.get(["enabled"]);
  const next = data.enabled === false;
  await chrome.runtime.sendMessage({ type: "toggle", enabled: next });
  await render();
});

document.getElementById("sync").addEventListener("click", async () => {
  const btn = document.getElementById("sync");
  btn.disabled = true;
  btn.textContent = "…";
  await chrome.runtime.sendMessage({ type: "sync" });
  btn.disabled = false;
  btn.textContent = msg("btnSync");
  await render();
});

document.getElementById("options").addEventListener("click", () => {
  chrome.runtime.openOptionsPage();
});

void render();
