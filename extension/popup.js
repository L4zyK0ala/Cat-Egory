async function render() {
  const data = await chrome.storage.local.get(["enabled", "count", "lastCheckedAt", "lastError"]);
  const on = data.enabled !== false;
  const btn = document.getElementById("toggle");
  const status = document.getElementById("status");
  btn.textContent = on ? "Açık" : "Duraklatıldı";
  btn.className = on ? "on" : "";
  status.textContent = on ? "Yerel koruma aktif" : "Koruma duraklatıldı";
  const count = Number(data.count || 0).toLocaleString("tr-TR");
  const when = data.lastCheckedAt ? new Date(data.lastCheckedAt).toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" }) : "–";
  const err = data.lastError ? `<br>Hata: ${data.lastError}` : "";
  document.getElementById("meta").innerHTML =
    `Yerel tehdit öneki: <b>${count}</b><br>Son güncelleme: ${when}<br>Sıfır takip: sorgular cihazdan çıkmaz.${err}`;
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
  btn.textContent = "Güncelleniyor…";
  await chrome.runtime.sendMessage({ type: "sync" });
  btn.disabled = false;
  btn.textContent = "Şimdi Güncelle";
  await render();
});

void render();
