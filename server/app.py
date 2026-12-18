"""FastAPI server + persistent native Windows HID streamer & flasher."""
from __future__ import annotations

import asyncio
import json
import struct
import sys
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from server.audio_capture import AudioAnalyzer
from server.config_store import load_config, save_config
from server.effects import VALID_CAVA_COLORS, VALID_CAVA_LAYOUTS, VALID_LANGS, VALID_MODES, render_frame
from server.hid_flasher import NativeFlasher
from server.hid_transport import OnioniteNativeHID
from server.led_map import pack_rgb565_frame
from server.screen_capture import ScreenCapturer

if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    ROOT = Path(sys._MEIPASS)
else:
    ROOT = Path(__file__).resolve().parents[1]

audio = AudioAnalyzer()
screen = ScreenCapturer()
native_hid = OnioniteNativeHID()
flasher = NativeFlasher(ROOT)
config = load_config()

audio.gain = config.gain
screen.saturation = config.saturation
screen.smoothing = config.smoothing
screen.monitor_index = config.monitor
screen.target_fps = min(35, config.fps)

_latest_lock = threading.Lock()
_latest_rgb565: bytes = b"\x00" * 192
_latest_bands: bytes = b"\x00" * 16
_latest_audio_ok = False
_latest_screen_ok = False
_latest_bass = 0
_latest_pulse = 0
_loop_stop = threading.Event()
_loop_thread: threading.Thread | None = None
_window_show_cb = None
_config_changed_cb = None


def register_ui_callbacks(show_window_cb=None, config_changed_cb=None) -> None:
    global _window_show_cb, _config_changed_cb
    _window_show_cb = show_window_cb
    _config_changed_cb = config_changed_cb


def request_shutdown() -> None:
    """Stop frame streaming cleanly on app exit without altering saved user config.streaming."""
    _loop_stop.set()


def _sync_screen_capture_flag() -> None:
    screen.capture_enabled = bool(config.streaming and config.mode in ("screen_ambilight", "hybrid"))


def _pause_for_flash() -> bool:
    was = config.streaming
    config.streaming = False
    _sync_screen_capture_flag()
    native_hid.send_exit()
    time.sleep(0.15)
    return was


def _resume_after_flash() -> None:
    config.streaming = True
    _sync_screen_capture_flag()


def _render_and_send_loop() -> None:
    global _latest_rgb565, _latest_bands, _latest_audio_ok, _latest_screen_ok, _latest_bass, _latest_pulse
    was_streaming = False
    while not _loop_stop.is_set():
        t0 = time.monotonic()
        _sync_screen_capture_flag()
        st = audio.get_state()
        grid = screen.get_grid()
        pixels = render_frame(config, st, grid, now_s=t0)
        rgb565 = pack_rgb565_frame(pixels)
        bands_u8 = bytes(max(0, min(255, int(b * 255))) for b in st.bands[:16])

        with _latest_lock:
            _latest_rgb565 = rgb565
            _latest_bands = bands_u8
            _latest_audio_ok = st.active
            _latest_screen_ok = screen.active
            _latest_bass = max(0, min(255, int(st.bass * 255)))
            _latest_pulse = max(0, min(255, int(st.beat_pulse * 255)))

        if config.streaming and not flasher.status.busy:
            ok = native_hid.send_ram_frame(rgb565, brightness=config.brightness)
            was_streaming = True
            if not ok:
                time.sleep(0.35)
        elif was_streaming:
            native_hid.send_exit()
            was_streaming = False

        interval = 1.0 / max(15, min(60, config.fps))
        elapsed = time.monotonic() - t0
        if elapsed < interval:
            time.sleep(interval - elapsed)

    if was_streaming:
        native_hid.send_exit()


class ConfigUpdate(BaseModel):
    mode: str | None = None
    cava_layout: str | None = None
    cava_color: str | None = None
    fps: int | None = None
    brightness: int | None = None
    gain: float | None = None
    saturation: float | None = None
    smoothing: float | None = None
    hue_shift: float | None = None
    monitor: int | None = None
    streaming: bool | None = None
    lang: str | None = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _loop_thread
    _sync_screen_capture_flag()
    audio.start()
    screen.start()
    _loop_stop.clear()
    _loop_thread = threading.Thread(target=_render_and_send_loop, daemon=True)
    _loop_thread.start()
    try:
        yield
    finally:
        save_config(config)
        _loop_stop.set()
        if _loop_thread:
            _loop_thread.join(timeout=2.0)
        native_hid.close()
        audio.stop()
        screen.stop()


app = FastAPI(title="Onionite RGB Host", lifespan=lifespan)

for sub in ("web", "backup", "firmware"):
    (ROOT / sub).mkdir(parents=True, exist_ok=True)
    app.mount(f"/{sub}", StaticFiles(directory=str(ROOT / sub)), name=sub)


@app.get("/")
async def index():
    return FileResponse(ROOT / "web" / "index.html")


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/api/window/show")
async def show_window():
    if _window_show_cb is not None:
        _window_show_cb()
        return {"shown": True}
    return {"shown": False}


@app.get("/api/status")
async def get_status():
    st = audio.get_state()
    return {
        "config": config.__dict__,
        "native_hid": {
            "connected": native_hid.connected,
            "fps": native_hid.fps,
            "sent_frames": native_hid.sent_frames,
            "error": native_hid.last_error,
        },
        "audio": {
            "active": st.active,
            "device": st.device_name,
            "error": st.error,
            "bass": st.bass,
            "mid": st.mid,
            "treble": st.treble,
            "beat_pulse": st.beat_pulse,
        },
        "screen": {
            "active": screen.active,
            "error": screen.error,
            "monitors": screen.monitors or screen.list_monitors(),
        },
    }


@app.post("/api/config")
async def update_config(body: ConfigUpdate):
    if body.mode is not None and body.mode in VALID_MODES:
        config.mode = body.mode
    if body.cava_layout is not None and body.cava_layout in VALID_CAVA_LAYOUTS:
        config.cava_layout = body.cava_layout
    if body.cava_color is not None and body.cava_color in VALID_CAVA_COLORS:
        config.cava_color = body.cava_color
    if body.fps is not None:
        config.fps = max(15, min(60, body.fps))
        screen.target_fps = min(35, config.fps)
    if body.brightness is not None:
        config.brightness = max(1, min(4, body.brightness))
    if body.gain is not None:
        config.gain = max(0.3, min(3.0, body.gain))
        audio.gain = config.gain
    if body.saturation is not None:
        config.saturation = max(0.8, min(2.6, body.saturation))
        screen.saturation = config.saturation
    if body.smoothing is not None:
        config.smoothing = max(0.10, min(0.95, body.smoothing))
        screen.smoothing = config.smoothing
    if body.hue_shift is not None:
        config.hue_shift = body.hue_shift % 1.0
    if body.monitor is not None:
        config.monitor = max(1, body.monitor)
        screen.monitor_index = config.monitor
    if body.streaming is not None:
        config.streaming = body.streaming
    if body.lang is not None and body.lang in VALID_LANGS:
        config.lang = body.lang
    _sync_screen_capture_flag()
    save_config(config)
    if _config_changed_cb is not None:
        try:
            _config_changed_cb()
        except Exception:
            pass
    return config.__dict__


@app.get("/api/flash/info")
async def flash_info():
    was = _pause_for_flash()
    try:
        return flasher.read_device_info()
    finally:
        if was:
            _resume_after_flash()


@app.post("/api/flash/start/{target}")
async def flash_start(target: str):
    if target not in ("stock", "patch"):
        raise HTTPException(status_code=400, detail="Unsupported firmware target")
    try:
        flasher.start_flash(target, _pause_for_flash, _resume_after_flash)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"started": True, "target": target}


@app.get("/api/flash/status")
async def flash_status():
    return flasher.get_status()


@app.websocket("/ws/stream")
async def ws_stream(ws: WebSocket):
    await ws.accept()
    try:
        async def recv_control():
            while True:
                msg = await ws.receive_text()
                data = json.loads(msg)
                await update_config(ConfigUpdate(**data))

        recv_task = asyncio.create_task(recv_control())
        try:
            while True:
                t0 = time.monotonic()
                with _latest_lock:
                    rgb565 = _latest_rgb565
                    bands_u8 = _latest_bands
                    audio_ok = _latest_audio_ok
                    screen_ok = _latest_screen_ok
                    bass_u8 = _latest_bass
                    pulse_u8 = _latest_pulse

                flags = (
                    (1 if audio_ok else 0)
                    | ((1 if screen_ok else 0) << 1)
                    | ((1 if native_hid.connected else 0) << 2)
                    | ((1 if config.streaming else 0) << 3)
                    | ((1 if config.lang == "en" else 0) << 4)
                )
                mode_idx = VALID_MODES.index(config.mode) if config.mode in VALID_MODES else 0
                layout_idx = VALID_CAVA_LAYOUTS.index(config.cava_layout) if config.cava_layout in VALID_CAVA_LAYOUTS else 0
                color_idx = VALID_CAVA_COLORS.index(config.cava_color) if config.cava_color in VALID_CAVA_COLORS else 0
                state_byte = (mode_idx & 0x0F) | ((layout_idx & 0x03) << 4) | ((color_idx & 0x03) << 6)
                hdr = struct.pack(
                    "<2sBBBBBB",
                    b"OR",
                    config.brightness,
                    flags,
                    min(255, native_hid.fps),
                    bass_u8,
                    pulse_u8,
                    state_byte,
                )
                await ws.send_bytes(hdr + bands_u8 + rgb565)
                interval = 1.0 / max(15, min(30, config.fps))
                elapsed = time.monotonic() - t0
                await asyncio.sleep(max(0.01, interval - elapsed))
        finally:
            recv_task.cancel()
    except WebSocketDisconnect:
        pass
