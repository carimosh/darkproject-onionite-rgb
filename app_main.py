"""Unified single-executable desktop app: embedded FastAPI + native HID + WebView2 window + tray."""
from __future__ import annotations

import logging
import os
import socket
import sys
import threading
import time
import urllib.request
from pathlib import Path

HOST = "127.0.0.1"
PORT = 8765
URL = f"http://{HOST}:{PORT}/"


def _fast_ping_running() -> bool:
    """Fast check using stdlib only before importing heavy dependencies."""
    try:
        with urllib.request.urlopen(f"{URL}health", timeout=0.4) as resp:
            return resp.status == 200
    except Exception:
        return False


def _fast_show_existing() -> None:
    try:
        req = urllib.request.Request(f"{URL}api/window/show", method="POST", data=b"")
        with urllib.request.urlopen(req, timeout=0.8):
            pass
    except Exception:
        pass


def _is_port_busy() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.25)
        return s.connect_ex((HOST, PORT)) == 0


def main() -> None:
    # Fast single-instance handoff before loading FastAPI/numpy/WebView2
    if _fast_ping_running():
        _fast_show_existing()
        return

    if _is_port_busy():
        return

    APP_DATA = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "OnioniteRGB"
    APP_DATA.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=str(APP_DATA / "onionite_rgb.log"),
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )

    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    import pystray
    import uvicorn
    import webview
    from PIL import Image, ImageDraw

    from server.app import app, config, register_ui_callbacks, request_shutdown
    from server.config_store import save_config

    def make_tray_icon() -> Image.Image:
        img = Image.new("RGBA", (64, 64), (14, 17, 26, 255))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((4, 12, 60, 52), radius=8, fill=(24, 30, 44, 255), outline=(79, 140, 255, 255), width=3)
        colors = [
            (255, 65, 90, 255),
            (255, 170, 40, 255),
            (60, 230, 120, 255),
            (65, 185, 255, 255),
            (185, 85, 255, 255),
        ]
        for row in range(3):
            for col in range(5):
                x0 = 10 + col * 9
                y0 = 19 + row * 9
                d.rounded_rectangle((x0, y0, x0 + 6, y0 + 6), radius=1, fill=colors[(col + row) % len(colors)])
        return img

    uv_config = uvicorn.Config(
        app,
        host=HOST,
        port=PORT,
        log_config=None,
        access_log=False,
    )
    server = uvicorn.Server(uv_config)
    srv_thread = threading.Thread(target=server.run, daemon=True)
    srv_thread.start()

    for _ in range(40):
        if _fast_ping_running():
            break
        time.sleep(0.08)

    start_hidden = "--minimized" in sys.argv
    quitting = threading.Event()

    win = webview.create_window(
        "Dark Project Onionite — Live RGB",
        URL,
        width=1160,
        height=800,
        min_size=(920, 620),
        background_color="#0b0d13",
        hidden=start_hidden,
    )

    def show_window(target_url: str | None = None) -> None:
        try:
            if target_url:
                win.load_url(target_url)
            win.show()
            win.restore()
        except Exception as exc:
            logging.warning("show_window error: %s", exc)

    def on_closing():
        if quitting.is_set():
            return True
        try:
            win.hide()
        except Exception:
            pass
        return False

    def on_shown():
        # Ensure Windows wait/app-starting cursor is cleared immediately once WebView2 is ready
        try:
            import System.Windows.Forms as WinForms
            WinForms.Application.UseWaitCursor = False
        except Exception:
            pass

    win.events.closing += on_closing
    win.events.shown += on_shown

    def _tray_t(key: str) -> str:
        texts = {
            "ru": {
                "open": "Открыть окно управления",
                "active": "Подсветка активна (RAM)",
                "flasher": "Прошивка / Бэкап",
                "m_cava": "Режим: Звук (CAVA)",
                "m_pulse": "Режим: Звук (Бас-пульс)",
                "m_ambi": "Режим: Игры (Ambilight)",
                "m_hyb": "Режим: Гибрид (Игра + Бас)",
                "c_center": "CAVA: Из центра",
                "c_linear": "CAVA: Слева направо",
                "quit": "Выход",
            },
            "en": {
                "open": "Open Control Window",
                "active": "Lighting Active (RAM)",
                "flasher": "Firmware / Backup",
                "m_cava": "Mode: Audio (CAVA)",
                "m_pulse": "Mode: Audio (Bass Pulse)",
                "m_ambi": "Mode: Games (Ambilight)",
                "m_hyb": "Mode: Hybrid (Game + Bass)",
                "c_center": "CAVA: Center Out",
                "c_linear": "CAVA: Left to Right",
                "quit": "Quit",
            },
        }
        return texts.get(config.lang, texts["ru"])[key]

    def set_lang(lang_code: str):
        def _handler(icon, _item):
            config.lang = lang_code
            save_config(config)
            icon.update_menu()
            logging.info("Tray switched language to %s", lang_code)
        return _handler

    def set_mode(mode_name: str):
        def _handler(_icon, _item):
            config.mode = mode_name
            config.streaming = True
            save_config(config)
            logging.info("Tray switched mode to %s", mode_name)
        return _handler

    def set_cava_layout(layout: str):
        def _handler(_icon, _item):
            config.cava_layout = layout
            config.mode = "audio_spectrum"
            config.streaming = True
            save_config(config)
        return _handler

    def toggle_streaming(_icon, _item) -> None:
        config.streaming = not config.streaming
        save_config(config)
        logging.info("Tray toggled streaming=%s", config.streaming)

    def on_quit(icon: pystray.Icon, _item) -> None:
        quitting.set()
        request_shutdown()
        server.should_exit = True
        try:
            icon.stop()
        except Exception:
            pass
        try:
            win.destroy()
        except Exception:
            pass

    menu = pystray.Menu(
        pystray.MenuItem(lambda _it: _tray_t("open"), lambda _i, _it: show_window(URL), default=True),
        pystray.MenuItem(lambda _it: _tray_t("active"), toggle_streaming, checked=lambda _it: config.streaming),
        pystray.MenuItem(lambda _it: _tray_t("flasher"), lambda _i, _it: show_window(f"{URL}web/flasher.html")),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(lambda _it: _tray_t("m_cava"), set_mode("audio_spectrum"), checked=lambda _it: config.mode == "audio_spectrum"),
        pystray.MenuItem(lambda _it: _tray_t("m_pulse"), set_mode("audio_pulse"), checked=lambda _it: config.mode == "audio_pulse"),
        pystray.MenuItem(lambda _it: _tray_t("m_ambi"), set_mode("screen_ambilight"), checked=lambda _it: config.mode == "screen_ambilight"),
        pystray.MenuItem(lambda _it: _tray_t("m_hyb"), set_mode("hybrid"), checked=lambda _it: config.mode == "hybrid"),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(lambda _it: _tray_t("c_center"), set_cava_layout("center"), checked=lambda _it: config.cava_layout == "center"),
        pystray.MenuItem(lambda _it: _tray_t("c_linear"), set_cava_layout("linear"), checked=lambda _it: config.cava_layout == "linear"),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Язык: Русский", set_lang("ru"), checked=lambda _it: config.lang == "ru"),
        pystray.MenuItem("Language: English", set_lang("en"), checked=lambda _it: config.lang == "en"),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(lambda _it: _tray_t("quit"), on_quit),
    )

    tray = pystray.Icon("OnioniteRGB", make_tray_icon(), "Dark Project Onionite Live RGB", menu)
    register_ui_callbacks(show_window_cb=show_window, config_changed_cb=tray.update_menu)
    tray.run_detached()

    webview_profile = APP_DATA / "webview-profile"
    webview_profile.mkdir(parents=True, exist_ok=True)
    try:
        webview.start(gui="edgechromium", storage_path=str(webview_profile), private_mode=False)
    finally:
        quitting.set()
        request_shutdown()
        server.should_exit = True
        try:
            tray.stop()
        except Exception:
            pass
        srv_thread.join(timeout=2.0)


if __name__ == "__main__":
    main()
