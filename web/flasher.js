const $ = (id) => document.getElementById(id);

let pollTimer = null;
let currentLang = "ru";
const t = (key) => window.onioniteT(currentLang, key);

function applyLanguage(lang) {
  if (lang !== "ru" && lang !== "en") return;
  currentLang = lang;
  document.documentElement.lang = lang;
  document.title = t("flasherPageTitle");
  for (const el of document.querySelectorAll("[data-i18n]")) {
    el.textContent = t(el.dataset.i18n);
  }
  const btnLang = $("btnLang");
  if (btnLang) btnLang.textContent = t("langToggle");
}

async function initLanguage() {
  try {
    const st = await fetch("/api/status").then((r) => r.json());
    applyLanguage(st.config?.lang || "ru");
  } catch (_) {}
}

async function refreshInfo() {
  try {
    const info = await fetch("/api/flash/info").then((r) => r.json());
    if (info.connected) {
      $("kbStatus").textContent = t("kbOk");
      $("kbStatus").className = "pill ok";
      $("fwVersion").textContent = `FW: ${info.firmware_version} | ${t("profileWord")}: ${info.active_profile}`;
      $("fwVersion").className = "pill ok";
    } else if (info.bootloader) {
      $("kbStatus").textContent = t("kbBootloader");
      $("kbStatus").className = "pill warn";
      $("fwVersion").textContent = "FW: Bootloader";
      $("fwVersion").className = "pill warn";
    } else {
      $("kbStatus").textContent = t("kbMissing");
      $("kbStatus").className = "pill";
      $("fwVersion").textContent = "FW: —";
      $("fwVersion").className = "pill";
    }
  } catch (e) {
    $("kbStatus").textContent = `${t("errPrefix")}: ${e.message}`;
  }
}

async function pollFlashStatus() {
  try {
    const st = await fetch("/api/flash/status").then((r) => r.json());
    $("progressBar").style.width = `${st.progress}%`;
    $("progressText").textContent = st.stage;
    $("log").textContent = (st.logs || []).join("\n");
    $("btnFlashPatch").disabled = st.busy;
    $("btnFlashStock").disabled = st.busy;
    $("btnRefresh").disabled = st.busy;
    if (!st.busy && pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
      await refreshInfo();
    }
  } catch (_) {}
}

async function startFlash(target) {
  $("btnFlashPatch").disabled = true;
  $("btnFlashStock").disabled = true;
  const resp = await fetch(`/api/flash/start/${target}`, { method: "POST" });
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }));
    $("progressText").textContent = `${t("errPrefix")}: ${err.detail}`;
    $("btnFlashPatch").disabled = false;
    $("btnFlashStock").disabled = false;
    return;
  }
  if (!pollTimer) {
    pollTimer = setInterval(pollFlashStatus, 250);
  }
  await pollFlashStatus();
}

$("btnLang").addEventListener("click", async () => {
  const next = currentLang === "ru" ? "en" : "ru";
  applyLanguage(next);
  await fetch("/api/config", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ lang: next }),
  }).catch(() => {});
  await refreshInfo();
});

$("btnRefresh").addEventListener("click", refreshInfo);
$("btnFlashPatch").addEventListener("click", () => startFlash("patch"));
$("btnFlashStock").addEventListener("click", () => startFlash("stock"));

initLanguage().then(refreshInfo);
