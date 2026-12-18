"""Automated unit tests for firmware patch safety, LED mapping, audio FFT, and Ambilight."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "firmware"))

from firmware.build_patch import STOCK_SHA256, STOCK_SIZE, build_patch_bytes
from firmware.verify_patch import verify_patched_image
from server.audio_capture import AudioAnalyzer, AudioState
from server.config_store import load_config, save_config
from server.effects import EffectConfig, VALID_CAVA_COLORS, VALID_CAVA_LAYOUTS, VALID_LANGS, VALID_MODES, render_frame
from server.led_map import CAVA_BANDS, COLS, LED_CODES, PHYS_BAND, PHYS_X, PIXEL_COUNT, ROWS, build_hid_packet, pack_rgb565_frame, rgb565_to_rgb, rgb_to_rgb565
from server.screen_capture import downscale_frame_to_grid


STOCK_BIN_PATH = ROOT / "backup" / "DPKB_ONIONITE_87_ANSI_V28_stock.bin"


@pytest.mark.skipif(
    not STOCK_BIN_PATH.exists(),
    reason="Stock V28 firmware binary not downloaded yet (run scripts/build_exe.ps1 or scripts/backup_keyboard.py)",
)
def test_firmware_patch_builds_and_verifies(tmp_path: Path) -> None:
    patched, meta = build_patch_bytes(STOCK_BIN_PATH.read_bytes())
    assert len(patched) == STOCK_SIZE
    assert meta["cave_used_bytes"] <= meta["cave_capacity_bytes"]
    out = tmp_path / "patched.bin"
    out.write_bytes(patched)
    verify_patched_image(STOCK_BIN_PATH, out)


def test_rgb565_roundtrip_and_packet() -> None:
    assert rgb565_to_rgb(rgb_to_rgb565(255, 255, 255)) == (255, 255, 255)
    assert rgb565_to_rgb(rgb_to_rgb565(0, 0, 0)) == (0, 0, 0)
    assert rgb565_to_rgb(rgb_to_rgb565(255, 0, 0)) == (255, 0, 0)
    assert rgb565_to_rgb(rgb_to_rgb565(0, 255, 0)) == (0, 255, 0)
    assert rgb565_to_rgb(rgb_to_rgb565(0, 0, 255)) == (0, 0, 255)

    pixels = [(i * 2 % 256, 128, 255 - (i * 2 % 256)) for i in range(PIXEL_COUNT)]
    packed = pack_rgb565_frame(pixels)
    assert len(packed) == 192
    pkt = build_hid_packet(pixels, brightness=4)
    assert len(pkt) == 199
    assert pkt[0] == 0x21
    assert pkt[1] == 4


def test_led_codes_count() -> None:
    assert len(LED_CODES) == PIXEL_COUNT
    physical_keys = [k for k in LED_CODES if k and k != "K64"]
    assert len(physical_keys) == 87


def test_audio_fft_detects_bass_vs_treble() -> None:
    sr = 48000
    t = np.arange(2048, dtype=np.float32) / sr
    low_sine = (0.5 * np.sin(2.0 * np.pi * 80.0 * t)).astype(np.float32)
    az = AudioAnalyzer(sample_rate=sr)
    st_low = az.process_pcm(low_sine)
    assert st_low.bass > st_low.treble * 2.0

    high_sine = (0.5 * np.sin(2.0 * np.pi * 8000.0 * t)).astype(np.float32)
    az2 = AudioAnalyzer(sample_rate=sr)
    st_high = az2.process_pcm(high_sine)
    assert st_high.treble > st_high.bass * 2.0

    # Mixed chord (low + mid + high) must excite mid and high bands too (not crushed by bass)
    chord = (
        0.7 * np.sin(2.0 * np.pi * 75.0 * t)
        + 0.25 * np.sin(2.0 * np.pi * 1000.0 * t)
        + 0.25 * np.sin(2.0 * np.pi * 6000.0 * t)
    ).astype(np.float32)
    az3 = AudioAnalyzer(sample_rate=sr)
    for _ in range(5):
        st_mix = az3.process_pcm(chord)
    assert st_mix.bands[1] > 0.4 and st_mix.bands[9] > 0.4 and st_mix.bands[15] > 0.4


def test_screen_downscale_and_effect_rendering() -> None:
    # Left half red, right half blue
    arr = np.zeros((108, 192, 3), dtype=np.uint8)
    arr[:, :96] = [220, 20, 20]
    arr[:, 96:] = [20, 20, 220]
    grid = downscale_frame_to_grid(Image.fromarray(arr, mode="RGB"), saturation=1.4)
    assert grid.shape == (ROWS, COLS, 3)
    # Left column mostly red, right column mostly blue
    assert grid[2, 1, 0] > grid[2, 1, 2] * 2
    assert grid[2, 14, 2] > grid[2, 14, 0] * 2

    az = AudioAnalyzer()
    st = az.get_state()
    for mode in VALID_MODES:
        px = render_frame(EffectConfig(mode=mode), st, grid, now_s=1.23)
        assert len(px) == PIXEL_COUNT
        for r, g, b in px:
            assert 0 <= r <= 255 and 0 <= g <= 255 and 0 <= b <= 255


def test_config_store_roundtrip(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    assert load_config(cfg_path).mode == "audio_spectrum"

    saved = EffectConfig(
        mode="hybrid",
        cava_layout="linear",
        cava_color="white",
        fps=60,
        brightness=3,
        gain=1.8,
        saturation=1.6,
        smoothing=0.55,
        hue_shift=0.25,
        monitor=2,
        streaming=False,
        lang="en",
    )
    save_config(saved, cfg_path)
    loaded = load_config(cfg_path)
    assert loaded == saved

    # Invalid values are clamped/normalized safely
    cfg_path.write_text('{"mode": "rainbow", "cava_layout": "bad", "cava_color": "neon", "lang": "fr", "brightness": 999, "fps": 120}', encoding="utf-8")
    clamped = load_config(cfg_path)
    assert clamped.mode in VALID_MODES
    assert clamped.cava_layout in VALID_CAVA_LAYOUTS
    assert clamped.cava_color in VALID_CAVA_COLORS
    assert clamped.lang in VALID_LANGS
    assert clamped.brightness == 4
    assert clamped.fps == 60


def test_no_leftover_debug_or_personal_paths() -> None:
    assert "rainbow" not in VALID_MODES
    for rel in (
        "app_main.py",
        "server/app.py",
        "server/config_store.py",
        "server/effects.py",
        "server/hid_flasher.py",
        "server/hid_transport.py",
        "web/i18n.js",
        "web/index.html",
        "web/app.js",
        "web/flasher.html",
        "web/flasher.js",
        "README.md",
        "README.ru.md",
    ):
        txt = (ROOT / rel).read_text(encoding="utf-8").lower()
        assert "brave" not in txt, f"Found leftover brave ref in {rel}"
        assert "webhid" not in txt, f"Found leftover webhid ref in {rel}"
        assert "работает в фоне даже при закрытии окна" not in txt, f"Found removed background notice in {rel}"
        if rel.startswith(("web/", "app_main.py")):
            assert "работает в фоне" not in txt, f"Found leftover background text in {rel}"
        assert "тест: радуга" not in txt, f"Found leftover rainbow label in {rel}"
        assert "стоп (0x22)" not in txt, f"Found leftover stop button in {rel}"
        assert not re.search(r"[a-z]:[/\\]+users[/\\]+", txt), f"Found hardcoded user path in {rel}"

    # Ensure debug rainbow mode was completely removed from backend dispatcher and tray
    effects_txt = (ROOT / "server/effects.py").read_text(encoding="utf-8")
    assert 'mode == "rainbow"' not in effects_txt
    app_main_txt = (ROOT / "app_main.py").read_text(encoding="utf-8").lower()
    assert '"rainbow"' not in app_main_txt

    # Ensure PyInstaller spec never globs personal keyboard backups into the distributable EXE
    spec_txt = (ROOT / "OnioniteRGB.spec").read_text(encoding="utf-8")
    assert "('backup', 'backup')" not in spec_txt
    assert "DPKB_ONIONITE_87_ANSI_V28_stock.bin" in spec_txt
    assert "onionite_v28_ram_direct.bin" in spec_txt


def test_cava_physical_order_and_black_background() -> None:
    idx_left = LED_CODES.index("ArrowLeft")
    idx_down = LED_CODES.index("ArrowDown")
    idx_right = LED_CODES.index("ArrowRight")
    assert PHYS_X[idx_left] < PHYS_X[idx_down] < PHYS_X[idx_right]
    assert PHYS_BAND[idx_left] <= PHYS_BAND[idx_down] <= PHYS_BAND[idx_right]

    grid = np.zeros((ROWS, COLS, 3), dtype=np.float32)
    # 1. Total silence -> every single key strictly black (0, 0, 0)
    px_silent = render_frame(EffectConfig(mode="audio_spectrum"), AudioState(), grid, now_s=1.0)
    assert all(c == (0, 0, 0) for c in px_silent)

    # 2. Linear layout: only band 0 active at 50% height (bottom 3 rows lit in col 0; top rows & other cols black)
    bands = [0.0] * CAVA_BANDS
    bands[0] = 0.5
    px_partial = render_frame(EffectConfig(mode="audio_spectrum", cava_layout="linear"), AudioState(bands=bands), grid, now_s=1.0)
    assert px_partial[LED_CODES.index("ControlLeft")] != (0, 0, 0)
    assert px_partial[LED_CODES.index("Escape")] == (0, 0, 0)
    assert px_partial[LED_CODES.index("Pause")] == (0, 0, 0)

    # 3. Center layout + white color: center keys lit, outer edges black
    px_center = render_frame(EffectConfig(mode="audio_spectrum", cava_layout="center", cava_color="white"), AudioState(bands=bands), grid, now_s=1.0)
    sp = px_center[LED_CODES.index("Space")]
    assert sp[0] == sp[1] == sp[2] > 0
    assert px_center[LED_CODES.index("ControlLeft")] == (0, 0, 0)
    assert px_center[LED_CODES.index("Pause")] == (0, 0, 0)


