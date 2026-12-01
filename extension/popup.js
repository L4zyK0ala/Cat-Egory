const PROFILE_LABELS = {
  security: "Güvenlik (CC0)",
  family: "Aile Profili",
  business: "İş Yeri Profili",
  custom: "Özel Liste",
};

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
  btn.textContent = on ? "Açık" : "Duraklatıldı";
  btn.className = on ? "on" : "off";
  dot.className = on ? "dot on" : "dot off";
  status.textContent = on ? "Yerel koruma aktif" : "Koruma duraklatıldı";

  const todayCount = data.blockedDay === todayKey() ? Number(data.blockedToday || 0) : 0;
  const totalCount = Number(data.blockedTotal || 0);
  document.getElementById("today").textContent = todayCount.toLocaleString("tr-TR");
  document.getElementById("total").textContent = totalCount.toLocaleString("tr-TR");

  const count = Number(data.count || 0).toLocaleString("tr-TR");
  const prof = PROFILE_LABELS[data.profileMode || "security"] || "Güvenlik (CC0)";
  const when = data.lastCheckedAt ? new Date(data.lastCheckedAt).toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" }) : "–";
  document.getElementById("profile").textContent = prof;
  document.getElementById("count").textContent = count;
  document.getElementById("when").textContent = when;
  const errEl = document.getElementById("err");
  if (data.lastError) {
    errEl.textContent = `Hata: ${data.lastError}`;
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
  btn.textContent = "Güncelle";
  await render();
});

document.getElementById("options").addEventListener("click", () => {
  chrome.runtime.openOptionsPage();
});

void render();
