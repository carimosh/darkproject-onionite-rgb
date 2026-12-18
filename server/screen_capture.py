"""Fast screen capture & 16x6 Ambilight downscaler for game lighting sync."""
from __future__ import annotations

import threading
import time
from typing import Any

import numpy as np
from PIL import Image

from server.led_map import COLS, ROWS


def boost_saturation_rgb(grid: np.ndarray, saturation: float = 1.55, gamma: float = 0.88) -> np.ndarray:
    """Boost color vividness on a (ROWS, COLS, 3) float32 0..255 grid."""
    norm = np.clip(grid / 255.0, 0.0, 1.0)
    if gamma != 1.0:
        norm = np.power(norm, gamma)
    lum = (0.299 * norm[..., 0] + 0.587 * norm[..., 1] + 0.114 * norm[..., 2])[..., None]
    boosted = lum + (norm - lum) * saturation
    return np.clip(boosted * 255.0, 0.0, 255.0).astype(np.float32)


def downscale_frame_to_grid(
    img_rgb: Image.Image,
    saturation: float = 1.55,
    crop_black_bars: bool = True,
) -> np.ndarray:
    """Downscale a PIL RGB image to (ROWS, COLS, 3) float32 grid."""
    if crop_black_bars:
        w, h = img_rgb.size
        # Trim outer 4% HUD/letterbox edge lightly when aspect >= 16:9
        mx = int(w * 0.02)
        my = int(h * 0.04)
        if w - 2 * mx >= COLS and h - 2 * my >= ROWS:
            img_rgb = img_rgb.crop((mx, my, w - mx, h - my))
    small = img_rgb.resize((COLS, ROWS), Image.Resampling.BILINEAR)
    arr = np.asarray(small, dtype=np.float32)
    return boost_saturation_rgb(arr, saturation=saturation)


class ScreenCapturer:
    """Background screen capturer producing smoothed 16x6 RGB frames."""

    def __init__(self) -> None:
        self.monitor_index = 1
        self.saturation = 1.55
        self.smoothing = 0.38  # EMA alpha (higher = snappier)
        self.target_fps = 30
        self.capture_enabled = True
        self._grid = np.zeros((ROWS, COLS, 3), dtype=np.float32)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.active = False
        self.error = ""
        self.monitors: list[dict[str, Any]] = []

    def list_monitors(self) -> list[dict[str, Any]]:
        try:
            import mss

            with mss.mss() as sct:
                self.monitors = [
                    {
                        "index": i,
                        "width": m["width"],
                        "height": m["height"],
                        "left": m["left"],
                        "top": m["top"],
                    }
                    for i, m in enumerate(sct.monitors)
                    if i >= 1
                ]
        except Exception as exc:
            self.error = str(exc)
        return self.monitors

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=1.5)

    def get_grid(self) -> np.ndarray:
        with self._lock:
            return self._grid.copy()

    def _run_loop(self) -> None:
        try:
            import mss
        except Exception as exc:
            self.error = f"mss unavailable: {exc}"
            self.active = False
            return

        with mss.mss() as sct:
            self.monitors = [
                {"index": i, "width": m["width"], "height": m["height"], "left": m["left"], "top": m["top"]}
                for i, m in enumerate(sct.monitors)
                if i >= 1
            ]
            while not self._stop.is_set():
                if not self.capture_enabled:
                    self.active = False
                    time.sleep(0.15)
                    continue
                t0 = time.monotonic()
                try:
                    idx = max(1, min(self.monitor_index, len(sct.monitors) - 1))
                    shot = sct.grab(sct.monitors[idx])
                    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
                    raw_grid = downscale_frame_to_grid(img, saturation=self.saturation)
                    alpha = max(0.08, min(1.0, float(self.smoothing)))
                    with self._lock:
                        self._grid = (1.0 - alpha) * self._grid + alpha * raw_grid
                    self.active = True
                    self.error = ""
                except Exception as exc:
                    self.active = False
                    self.error = str(exc)
                    time.sleep(0.5)
                interval = 1.0 / max(10, min(60, self.target_fps))
                elapsed = time.monotonic() - t0
                if elapsed < interval:
                    time.sleep(interval - elapsed)
