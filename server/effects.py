"""Reactive lighting effect renderer (CAVA Audio, Bass Pulse, Ambilight, Hybrid)."""
from __future__ import annotations

import colorsys
import math
import time
from dataclasses import dataclass

import numpy as np

from server.audio_capture import AudioState
from server.led_map import CAVA_BANDS, COLS, LED_CODES, PHYS_BAND, PHYS_ROW, PHYS_X, PIXEL_COUNT, ROWS

VALID_MODES = ("audio_spectrum", "audio_pulse", "screen_ambilight", "hybrid")
VALID_CAVA_LAYOUTS = ("center", "linear")
VALID_CAVA_COLORS = ("classic", "white", "rainbow")
VALID_LANGS = ("ru", "en")


@dataclass
class EffectConfig:
    mode: str = "audio_spectrum"
    cava_layout: str = "center"
    cava_color: str = "classic"
    fps: int = 45
    brightness: int = 4
    gain: float = 1.15
    saturation: float = 1.55
    smoothing: float = 0.40
    hue_shift: float = 0.0
    monitor: int = 1
    streaming: bool = True
    lang: str = "ru"


def hsv_to_rgb255(h: float, s: float, v: float) -> tuple[int, int, int]:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return int(r * 255), int(g * 255), int(b * 255)


def _cava_band_value(bands: list[float], x_norm: float, band_idx: int, layout: str) -> tuple[float, float]:
    """Return (band_height_0_to_1, color_pos_0_to_1) for a physical X position."""
    if layout == "center":
        dist = abs(x_norm - 0.46) / 0.54
        sym_idx = max(0, min(CAVA_BANDS - 1, int(dist * (CAVA_BANDS - 1))))
        return bands[sym_idx], min(1.0, dist)
    return bands[band_idx], x_norm


def render_frame(
    cfg: EffectConfig,
    audio: AudioState,
    screen_grid: np.ndarray,
    now_s: float | None = None,
) -> list[tuple[int, int, int]]:
    """Render 96 RGB pixels in column-major LED_CODES order."""
    t = time.monotonic() if now_s is None else now_s
    pixels: list[tuple[int, int, int]] = [(0, 0, 0)] * PIXEL_COUNT
    mode = cfg.mode

    if mode == "audio_spectrum":
        bands = audio.bands if len(audio.bands) == CAVA_BANDS else [0.0] * CAVA_BANDS
        for i in range(PIXEL_COUNT):
            if not LED_CODES[i] or LED_CODES[i] == "K64":
                continue

            if LED_CODES[i] == "Space" and cfg.cava_layout == "center":
                val = (bands[0] + bands[1] + bands[2]) / 3.0
                x_pos = 0.0
            elif LED_CODES[i] == "Space":
                val = (bands[6] + bands[7] + bands[8]) / 3.0
                x_pos = 0.42
            else:
                val, x_pos = _cava_band_value(bands, PHYS_X[i], PHYS_BAND[i], cfg.cava_layout)

            if val < 0.08:
                pixels[i] = (0, 0, 0)
                continue

            level = val * ROWS
            row_from_bottom = (ROWS - 1) - PHYS_ROW[i]
            fill = max(0.0, min(1.0, level - row_from_bottom))
            if fill > 0.12:
                intensity = 0.30 + 0.70 * fill
                if cfg.cava_color == "white":
                    c_val = int(255 * intensity)
                    pixels[i] = (c_val, c_val, c_val)
                elif cfg.cava_color == "rainbow":
                    hue = (x_pos * 0.85 + cfg.hue_shift + t * 0.04) % 1.0
                    pixels[i] = hsv_to_rgb255(hue, 1.0, intensity)
                else:
                    hue = (0.36 - (row_from_bottom / max(1, ROWS - 1)) * 0.36 + cfg.hue_shift) % 1.0
                    pixels[i] = hsv_to_rgb255(hue, 1.0, intensity)
            else:
                pixels[i] = (0, 0, 0)
        return pixels

    if mode == "audio_pulse":
        cx, cy = 0.46, 2.8
        pulse = audio.beat_pulse
        ring_r = (1.0 - pulse) * 0.55 + 0.03
        base_hue = (t * 0.08 + audio.treble * 0.35 + cfg.hue_shift) % 1.0
        for i in range(PIXEL_COUNT):
            if not LED_CODES[i] or LED_CODES[i] == "K64":
                continue
            dist = math.hypot((PHYS_X[i] - cx) * 1.15, (PHYS_ROW[i] - cy) * 0.13)
            wave = math.exp(-((dist - ring_r) ** 2) / 0.025) * (0.25 + 0.75 * pulse)
            core = max(0.0, 1.0 - dist / 0.65) * audio.bass * 0.95
            val = min(1.0, wave + core)
            if val < 0.06:
                pixels[i] = (0, 0, 0)
            else:
                hue = (base_hue + dist * 0.45) % 1.0
                pixels[i] = hsv_to_rgb255(hue, 0.95, val)
        return pixels

    # screen_ambilight or hybrid
    if screen_grid.shape != (ROWS, COLS, 3):
        return pixels

    boost = 1.0
    if mode == "hybrid":
        boost = 0.72 + audio.bass * 0.45 + audio.beat_pulse * 0.45

    for i in range(PIXEL_COUNT):
        if not LED_CODES[i] or LED_CODES[i] == "K64":
            continue
        c = max(0, min(COLS - 1, int(PHYS_X[i] * COLS)))
        r = PHYS_ROW[i]
        pr, pg, pb = screen_grid[r, c]
        if mode == "hybrid" and audio.beat_pulse > 0.35:
            pr = min(255.0, pr * boost + audio.beat_pulse * 24.0)
            pg = min(255.0, pg * boost + audio.beat_pulse * 12.0)
            pb = min(255.0, pb * boost + audio.beat_pulse * 28.0)
        else:
            pr = min(255.0, pr * boost)
            pg = min(255.0, pg * boost)
            pb = min(255.0, pb * boost)
        pixels[i] = (int(max(0.0, pr)), int(max(0.0, pg)), int(max(0.0, pb)))
    return pixels
