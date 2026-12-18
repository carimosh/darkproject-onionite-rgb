"""Persistent user configuration store in %LOCALAPPDATA%\\OnioniteRGB\\config.json."""
from __future__ import annotations

import json
import os
from dataclasses import asdict
from pathlib import Path

from server.effects import VALID_CAVA_COLORS, VALID_CAVA_LAYOUTS, VALID_LANGS, VALID_MODES, EffectConfig


def get_config_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "OnioniteRGB"
    base.mkdir(parents=True, exist_ok=True)
    return base / "config.json"


def load_config(path: Path | None = None) -> EffectConfig:
    cfg = EffectConfig()
    target = path or get_config_path()
    if not target.exists():
        return cfg
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return cfg
        if raw.get("mode") in VALID_MODES:
            cfg.mode = raw["mode"]
        if raw.get("cava_layout") in VALID_CAVA_LAYOUTS:
            cfg.cava_layout = raw["cava_layout"]
        if raw.get("cava_color") in VALID_CAVA_COLORS:
            cfg.cava_color = raw["cava_color"]
        if isinstance(raw.get("fps"), (int, float)):
            cfg.fps = max(15, min(60, int(raw["fps"])))
        if isinstance(raw.get("brightness"), (int, float)):
            cfg.brightness = max(1, min(4, int(raw["brightness"])))
        if isinstance(raw.get("gain"), (int, float)):
            cfg.gain = max(0.3, min(3.0, float(raw["gain"])))
        if isinstance(raw.get("saturation"), (int, float)):
            cfg.saturation = max(0.8, min(2.6, float(raw["saturation"])))
        if isinstance(raw.get("smoothing"), (int, float)):
            cfg.smoothing = max(0.10, min(0.95, float(raw["smoothing"])))
        if isinstance(raw.get("hue_shift"), (int, float)):
            cfg.hue_shift = float(raw["hue_shift"]) % 1.0
        if isinstance(raw.get("monitor"), (int, float)):
            cfg.monitor = max(1, int(raw["monitor"]))
        if isinstance(raw.get("streaming"), bool):
            cfg.streaming = raw["streaming"]
        if raw.get("lang") in VALID_LANGS:
            cfg.lang = raw["lang"]
    except Exception:
        return EffectConfig()
    return cfg


def save_config(cfg: EffectConfig, path: Path | None = None) -> None:
    target = path or get_config_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(asdict(cfg), indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
