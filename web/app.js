const LED_CODES = [
  "Escape", "Backquote", "Tab", "CapsLock", "K64", "ShiftLeft",
  "F1", "Digit1", "KeyQ", "KeyA", "KeyZ", "ControlLeft",
  "F2", "Digit2", "KeyW", "KeyS", "KeyX", "MetaLeft",
  "F3", "Digit3", "KeyE", "KeyD", "KeyC", "AltLeft",
  "F4", "Digit4", "KeyR", "KeyF", "KeyV", "Space",
  "F5", "Digit5", "KeyT", "KeyG", "KeyB", "",
  "F6", "Digit6", "KeyY", "KeyH", "KeyN", "",
  "F7", "Digit7", "KeyU", "KeyJ", "KeyM", "",
  "F8", "Digit8", "KeyI", "KeyK", "Comma", "",
  "F9", "Digit9", "KeyO", "KeyL", "Period", "",
  "F10", "Digit0", "KeyP", "Semicolon", "Slash", "AltRight",
  "F11", "Minus", "BracketLeft", "Quote", "ShiftRight", "Custom_Fnkey",
  "F12", "Equal", "BracketRight", "Enter", "ArrowUp", "Menu",
  "PrintScreen", "Backspace", "Backslash", "", "ArrowRight", "ControlRight",
  "ScrollLock", "Insert", "Delete", "PageUp", "", "ArrowLeft",
  "Pause", "Home", "End", "PageDown", "", "ArrowDown",
];
const CODE_TO_INDEX = Object.fromEntries(LED_CODES.map((c, i) => [c, i]).filter(([c]) => c));
const MODES = ["audio_spectrum", "audio_pulse", "screen_ambilight", "hybrid"];
const CAVA_LAYOUTS = ["center", "linear"];
const CAVA_COLORS = ["classic", "white", "rainbow"];

const VISUAL_ROWS = [
  [
    ["Escape", "ESC", 4], ["", "", 4],
    ["F1", "F1", 4], ["F2", "F2", 4], ["F3", "F3", 4], ["F4", "F4", 4], ["", "", 2],
    ["F5", "F5", 4], ["F6", "F6", 4], ["F7", "F7", 4], ["F8", "F8", 4], ["", "", 2],
    ["F9", "F9", 4], ["F10", "F10", 4], ["F11", "F11", 4], ["F12", "F12", 4], ["", "", 2],
    ["PrintScreen", "PRT", 4], ["ScrollLock", "SCR", 4], ["Pause", "PAU", 4],
  ],
  [
    ["Backquote", "~", 4], ["Digit1", "1", 4], ["Digit2", "2", 4], ["Digit3", "3", 4], ["Digit4", "4", 4],
    ["Digit5", "5", 4], ["Digit6", "6", 4], ["Digit7", "7", 4], ["Digit8", "8", 4], ["Digit9", "9", 4],
    ["Digit0", "0", 4], ["Minus", "-", 4], ["Equal", "=", 4], ["Backspace", "BKSP", 8], ["", "", 2],
    ["Insert", "INS", 4], ["Home", "HOM", 4], ["PageUp", "PGU", 4],
  ],
  [
    ["Tab", "TAB", 6], ["KeyQ", "Q", 4], ["KeyW", "W", 4], ["KeyE", "E", 4], ["KeyR", "R", 4],
    ["KeyT", "T", 4], ["KeyY", "Y", 4], ["KeyU", "U", 4], ["KeyI", "I", 4], ["KeyO", "O", 4],
    ["KeyP", "P", 4], ["BracketLeft", "[", 4], ["BracketRight", "]", 4], ["Backslash", "\\", 6], ["", "", 2],
    ["Delete", "DEL", 4], ["End", "END", 4], ["PageDown", "PGD", 4],
  ],
  [
    ["CapsLock", "CAPS", 7], ["KeyA", "A", 4], ["KeyS", "S", 4], ["KeyD", "D", 4], ["KeyF", "F", 4],
    ["KeyG", "G", 4], ["KeyH", "H", 4], ["KeyJ", "J", 4], ["KeyK", "K", 4], ["KeyL", "L", 4],
    ["Semicolon", ";", 4], ["Quote", "'", 4], ["Enter", "ENTER", 9], ["", "", 14],
  ],
  [
    ["ShiftLeft", "SHIFT", 9], ["KeyZ", "Z", 4], ["KeyX", "X", 4], ["KeyC", "C", 4], ["KeyV", "V", 4],
    ["KeyB", "B", 4], ["KeyN", "N", 4], ["KeyM", "M", 4], ["Comma", ",", 4], ["Period", ".", 4],
    ["Slash", "/", 4], ["ShiftRight", "SHIFT", 11], ["", "", 6], ["ArrowUp", "▲", 4], ["", "", 4],
  ],
  [
    ["ControlLeft", "CTRL", 5], ["MetaLeft", "WIN", 5], ["AltLeft", "ALT", 5], ["Space", "SPACE", 25],
    ["AltRight", "ALT", 5], ["Custom_Fnkey", "FN", 5], ["Menu", "MENU", 5], ["ControlRight", "CTRL", 5],
    ["", "", 2], ["ArrowLeft", "◄", 4], ["ArrowDown", "▼", 4], ["ArrowRight", "►", 4],
  ],
];

const $ = (id) => document.getElementById(id);
const keyElements = new Array(96).fill(null);
const lastKey565 = new Int32Array(96).fill(-1);

let ws = null;
let streamingActive = true;
let pendingFrame = null;
let rafScheduled = false;
let currentLang = "ru";
let wsStateKey = "wsConnecting";
let currentMonitors = [];
let selectedMonitor = 1;

const t = (key) => window.onioniteT(currentLang, key);

function renderMonitors() {
  const sel = $("monitorSelect");
  if (!sel) return;
  sel.innerHTML = "";
  for (const m of currentMonitors) {
    const opt = document.createElement("option");
    opt.value = String(m.index);
    opt.textContent = `${t("monitorItem")} ${m.index} (${m.width}×${m.height})`;
    if (m.index === selectedMonitor) opt.selected = true;
    sel.appendChild(opt);
  }
}

function applyLanguage(lang) {
  if (lang !== "ru" && lang !== "en") return;
  currentLang = lang;
  document.documentElement.lang = lang;
  for (const el of document.querySelectorAll("[data-i18n]")) {
    el.textContent = t(el.dataset.i18n);
  }
  const btnLang = $("btnLang");
  if (btnLang) btnLang.textContent = t("langToggle");

  uiCache.kbText = "";
  uiCache.fpsText = "";
  uiCache.btnText = "";
  uiCache.audioText = "";
  uiCache.screenText = "";
  uiCache.wsText = "";
  const wsBadge = $("wsBadge");
  if (wsBadge) {
    setTextAndClass(wsBadge, "wsText", "wsClass", t(wsStateKey), wsStateKey === "wsConnected" ? "badge ok" : "badge warn");
  }
  renderMonitors();
}

const uiCache = {
  kbText: "",
  kbClass: "",
  fpsText: "",
  fpsClass: "",
  btnText: "",
  btnClass: "",
  audioText: "",
  screenText: "",
  wsText: "",
  wsClass: "",
  mode: "",
  cavaLayout: "",
  cavaColor: "",
};

function setTextAndClass(el, keyText, keyClass, text, cls) {
  if (uiCache[keyText] !== text) {
    uiCache[keyText] = text;
    el.textContent = text;
  }
  if (uiCache[keyClass] !== cls) {
    uiCache[keyClass] = cls;
    el.className = cls;
  }
}

function syncModeButtons(mode, layout, color) {
  if (uiCache.mode !== mode) {
    uiCache.mode = mode;
    document.querySelectorAll("#modeButtons .mode-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.mode === mode);
    });
    $("cavaOptions").style.display = mode === "audio_spectrum" ? "flex" : "none";
    $("screenOptions").style.display = mode === "screen_ambilight" || mode === "hybrid" ? "flex" : "none";
  }
  if (uiCache.cavaLayout !== layout) {
    uiCache.cavaLayout = layout;
    document.querySelectorAll("#cavaLayoutButtons .mode-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.layout === layout);
    });
  }
  if (uiCache.cavaColor !== color) {
    uiCache.cavaColor = color;
    document.querySelectorAll("#cavaColorButtons .mode-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.color === color);
    });
  }
}

function buildKeyboardUI() {
  const root = $("keyboardView");
  root.innerHTML = "";
  for (const row of VISUAL_ROWS) {
    const rowEl = document.createElement("div");
    rowEl.className = "kb-row";
    for (const [code, label, span] of row) {
      const cell = document.createElement("div");
      cell.style.gridColumn = `span ${span}`;
      if (!code) {
        cell.className = "key spacer";
      } else {
        cell.className = "key";
        cell.textContent = label;
        const idx = CODE_TO_INDEX[code];
        if (idx !== undefined) keyElements[idx] = cell;
      }
      rowEl.appendChild(cell);
    }
    root.appendChild(rowEl);
  }
}

function rgb565ToRgb888(px) {
  const r5 = (px >> 11) & 0x1F;
  const g6 = (px >> 5) & 0x3F;
  const b5 = px & 0x1F;
  return [(r5 << 3) | (r5 >> 2), (g6 << 2) | (g6 >> 4), (b5 << 3) | (b5 >> 2)];
}

function renderLoop() {
  rafScheduled = false;
  const frame = pendingFrame;
  if (!frame) return;
  pendingFrame = null;

  const { rgb565, audioOk, screenOk, nativeOk, nativeFps, mode, layout, color, lang } = frame;
  if (lang && lang !== currentLang) {
    applyLanguage(lang);
  }
  const dv = new DataView(rgb565.buffer, rgb565.byteOffset, rgb565.byteLength);

  for (let i = 0; i < 96; i++) {
    const el = keyElements[i];
    if (!el) continue;
    const px = dv.getUint16(i * 2, true);
    if (lastKey565[i] !== px) {
      lastKey565[i] = px;
      if (px === 0) {
        el.style.backgroundColor = "#07090e";
      } else {
        const [r, g, b] = rgb565ToRgb888(px);
        el.style.backgroundColor = `rgb(${r},${g},${b})`;
      }
    }
  }

  syncModeButtons(mode, layout, color);

  setTextAndClass(
    $("kbBadge"),
    "kbText",
    "kbClass",
    nativeOk ? t("hidOk") : t("hidSearching"),
    `badge ${nativeOk ? "ok" : "warn"}`
  );

  if (streamingActive) {
    setTextAndClass($("fpsBadge"), "fpsText", "fpsClass", `${nativeFps} FPS`, `badge ${nativeFps > 0 ? "ok" : ""}`);
    setTextAndClass($("btnToggleStream"), "btnText", "btnClass", t("pause"), "btn warn");
  } else {
    setTextAndClass($("fpsBadge"), "fpsText", "fpsClass", t("paused"), "badge");
    setTextAndClass($("btnToggleStream"), "btnText", "btnClass", t("resume"), "btn success");
  }

  const audioTxt = audioOk ? t("audioOk") : t("audioWait");
  if (uiCache.audioText !== audioTxt) {
    uiCache.audioText = audioTxt;
    $("audioSource").textContent = audioTxt;
  }
  const screenTxt = screenOk ? t("screenOk") : t("screenOff");
  if (uiCache.screenText !== screenTxt) {
    uiCache.screenText = screenTxt;
    $("screenSource").textContent = screenTxt;
  }
}

function connectWS() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws/stream`);
  ws.binaryType = "arraybuffer";
  ws.onopen = () => {
    wsStateKey = "wsConnected";
    setTextAndClass($("wsBadge"), "wsText", "wsClass", t("wsConnected"), "badge ok");
  };
  ws.onclose = () => {
    wsStateKey = "wsReconnecting";
    setTextAndClass($("wsBadge"), "wsText", "wsClass", t("wsReconnecting"), "badge warn");
    setTimeout(connectWS, 1000);
  };
  ws.onmessage = (ev) => {
    const buf = new Uint8Array(ev.data);
    if (buf.length < 216 || buf[0] !== 79 || buf[1] !== 82) return;
    const flags = buf[3];
    const stateByte = buf[7];
    streamingActive = (flags & 8) !== 0;
    pendingFrame = {
      audioOk: (flags & 1) !== 0,
      screenOk: (flags & 2) !== 0,
      nativeOk: (flags & 4) !== 0,
      lang: (flags & 16) !== 0 ? "en" : "ru",
      nativeFps: buf[4],
      mode: MODES[stateByte & 0x0F] || "audio_spectrum",
      layout: CAVA_LAYOUTS[(stateByte >> 4) & 0x03] || "center",
      color: CAVA_COLORS[(stateByte >> 6) & 0x03] || "classic",
      rgb565: buf.slice(24, 216),
    };
    if (!rafScheduled) {
      rafScheduled = true;
      requestAnimationFrame(renderLoop);
    }
  };
}

function pushConfig(patch) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify(patch));
  } else {
    fetch("/api/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    }).catch(() => {});
  }
}

async function syncInitialStatus() {
  try {
    const st = await fetch("/api/status").then((r) => r.json());
    const cfg = st.config || {};
    syncModeButtons(
      cfg.mode || "audio_spectrum",
      cfg.cava_layout || "center",
      cfg.cava_color || "classic"
    );
    if (cfg.fps) { $("inpFps").value = cfg.fps; $("valFps").textContent = cfg.fps; }
    if (cfg.brightness) { $("inpBright").value = cfg.brightness; $("valBright").textContent = cfg.brightness; }
    if (cfg.gain) { $("inpGain").value = cfg.gain; $("valGain").textContent = Number(cfg.gain).toFixed(2); }
    if (cfg.saturation) { $("inpSat").value = cfg.saturation; $("valSat").textContent = Number(cfg.saturation).toFixed(2); }
    if (cfg.smoothing) { $("inpSmooth").value = cfg.smoothing; $("valSmooth").textContent = Number(cfg.smoothing).toFixed(2); }
    if (cfg.hue_shift !== undefined) { $("inpHue").value = cfg.hue_shift; }
    if (typeof cfg.streaming === "boolean") streamingActive = cfg.streaming;

    currentMonitors = st.screen?.monitors || [];
    selectedMonitor = cfg.monitor || 1;
    applyLanguage(cfg.lang || "ru");
  } catch (_) {}
}

$("btnLang").addEventListener("click", () => {
  const next = currentLang === "ru" ? "en" : "ru";
  applyLanguage(next);
  pushConfig({ lang: next });
});

$("btnToggleStream").addEventListener("click", () => {
  streamingActive = !streamingActive;
  pushConfig({ streaming: streamingActive });
});

$("modeButtons").addEventListener("click", (e) => {
  const btn = e.target.closest(".mode-btn");
  if (!btn) return;
  syncModeButtons(btn.dataset.mode, uiCache.cavaLayout || "center", uiCache.cavaColor || "classic");
  pushConfig({ mode: btn.dataset.mode });
});

$("cavaLayoutButtons").addEventListener("click", (e) => {
  const btn = e.target.closest(".mode-btn");
  if (!btn) return;
  syncModeButtons(uiCache.mode || "audio_spectrum", btn.dataset.layout, uiCache.cavaColor || "classic");
  pushConfig({ cava_layout: btn.dataset.layout });
});

$("cavaColorButtons").addEventListener("click", (e) => {
  const btn = e.target.closest(".mode-btn");
  if (!btn) return;
  syncModeButtons(uiCache.mode || "audio_spectrum", uiCache.cavaLayout || "center", btn.dataset.color);
  pushConfig({ cava_color: btn.dataset.color });
});

$("monitorSelect").addEventListener("change", (e) => {
  selectedMonitor = Number(e.target.value);
  pushConfig({ monitor: selectedMonitor });
});

$("inpFps").addEventListener("input", (e) => {
  $("valFps").textContent = e.target.value;
  pushConfig({ fps: Number(e.target.value) });
});
$("inpBright").addEventListener("input", (e) => {
  $("valBright").textContent = e.target.value;
  pushConfig({ brightness: Number(e.target.value) });
});
$("inpGain").addEventListener("input", (e) => {
  $("valGain").textContent = Number(e.target.value).toFixed(2);
  pushConfig({ gain: Number(e.target.value) });
});
$("inpSat").addEventListener("input", (e) => {
  $("valSat").textContent = Number(e.target.value).toFixed(2);
  pushConfig({ saturation: Number(e.target.value) });
});
$("inpSmooth").addEventListener("input", (e) => {
  $("valSmooth").textContent = Number(e.target.value).toFixed(2);
  pushConfig({ smoothing: Number(e.target.value) });
});
$("inpHue").addEventListener("input", (e) => {
  pushConfig({ hue_shift: Number(e.target.value) });
});

buildKeyboardUI();
syncInitialStatus();
connectWS();
