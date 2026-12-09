async function load() {
  const data = await chrome.storage.local.get(["profileMode", "customUrl", "allowlist", "count"]);
  const mode = data.profileMode || "security";
  const radio = document.querySelector(`input[name="mode"][value="${mode}"]`);
  if (radio) radio.checked = true;
  document.getElementById("customUrl").value = data.customUrl || "";
  document.getElementById("allowlist").value = Array.isArray(data.allowlist) ? data.allowlist.join("\n") : "";
  if (data.count) {
    document.getElementById("summary").textContent = msg("optCount", [num(data.count)]);
  }
}

for (const ev of ["focus", "input", "paste"]) {
  document.getElementById("customUrl").addEventListener(ev, () => {
    const custom = document.querySelector('input[name="mode"][value="custom"]');
    if (custom) custom.checked = true;
  });
}

document.getElementById("form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = document.getElementById("save");
  const note = document.getElementById("msg");
  const mode = document.querySelector('input[name="mode"]:checked')?.value || "security";
  const customUrl = document.getElementById("customUrl").value.trim();
  const allowlist = document
    .getElementById("allowlist")
    .value.split(/\r?\n/)
    .map((s) => s.trim().toLowerCase())
    .filter(Boolean);

  if (mode === "custom" && !customUrl) {
    note.className = "msg err";
    note.textContent = msg("customMissing");
    document.getElementById("customUrl").focus();
    return;
  }

  btn.disabled = true;
  btn.textContent = msg("optSaving");
  note.className = "msg";

  const res = await chrome.runtime.sendMessage({
    type: "saveSettings",
    profileMode: mode,
    customUrl,
    allowlist,
  });

  btn.disabled = false;
  btn.textContent = msg("optSave");
  if (res?.ok) {
    const count = num(res.count);
    note.className = "msg ok";
    note.textContent = msg("optSaved", [count]);
    document.getElementById("summary").textContent = msg("optCount", [count]);
    // Show the allow list as stored (URLs pasted into it are reduced to hostnames).
    const stored = await chrome.storage.local.get(["allowlist"]);
    if (Array.isArray(stored.allowlist)) document.getElementById("allowlist").value = stored.allowlist.join("\n");
  } else {
    note.className = "msg err";
    note.textContent = msg("optFailed", [res?.error || msg("unknownError")]);
  }
});

void load();
