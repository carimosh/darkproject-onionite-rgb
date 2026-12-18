"""Physical 16x6 LED matrix & true TKL X/Y coordinates for DPKB_ONIONITE_87_ANSI."""
from __future__ import annotations

import struct
from typing import Iterable

# Exact Matrix_LEDCode (96 slots: 16 columns x 6 rows, column-major) from software.darkproject.eu (0x342D0xE40F)
LED_CODES: list[str] = [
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
]

COLS = 16
ROWS = 6
PIXEL_COUNT = 96
CAVA_BANDS = 18

# True TKL physical layout (74 grid units wide: 1u = 4 units) used to compute exact X/Y per key
_TKL_ROWS: list[list[tuple[str, int]]] = [
    [
        ("Escape", 4), ("", 4),
        ("F1", 4), ("F2", 4), ("F3", 4), ("F4", 4), ("", 2),
        ("F5", 4), ("F6", 4), ("F7", 4), ("F8", 4), ("", 2),
        ("F9", 4), ("F10", 4), ("F11", 4), ("F12", 4), ("", 2),
        ("PrintScreen", 4), ("ScrollLock", 4), ("Pause", 4),
    ],
    [
        ("Backquote", 4), ("Digit1", 4), ("Digit2", 4), ("Digit3", 4), ("Digit4", 4),
        ("Digit5", 4), ("Digit6", 4), ("Digit7", 4), ("Digit8", 4), ("Digit9", 4),
        ("Digit0", 4), ("Minus", 4), ("Equal", 4), ("Backspace", 8), ("", 2),
        ("Insert", 4), ("Home", 4), ("PageUp", 4),
    ],
    [
        ("Tab", 6), ("KeyQ", 4), ("KeyW", 4), ("KeyE", 4), ("KeyR", 4),
        ("KeyT", 4), ("KeyY", 4), ("KeyU", 4), ("KeyI", 4), ("KeyO", 4),
        ("KeyP", 4), ("BracketLeft", 4), ("BracketRight", 4), ("Backslash", 6), ("", 2),
        ("Delete", 4), ("End", 4), ("PageDown", 4),
    ],
    [
        ("CapsLock", 7), ("KeyA", 4), ("KeyS", 4), ("KeyD", 4), ("KeyF", 4),
        ("KeyG", 4), ("KeyH", 4), ("KeyJ", 4), ("KeyK", 4), ("KeyL", 4),
        ("Semicolon", 4), ("Quote", 4), ("Enter", 9), ("", 14),
    ],
    [
        ("ShiftLeft", 9), ("KeyZ", 4), ("KeyX", 4), ("KeyC", 4), ("KeyV", 4),
        ("KeyB", 4), ("KeyN", 4), ("KeyM", 4), ("Comma", 4), ("Period", 4),
        ("Slash", 4), ("ShiftRight", 11), ("", 6), ("ArrowUp", 4), ("", 4),
    ],
    [
        ("ControlLeft", 5), ("MetaLeft", 5), ("AltLeft", 5), ("Space", 25),
        ("AltRight", 5), ("Custom_Fnkey", 5), ("Menu", 5), ("ControlRight", 5),
        ("", 2), ("ArrowLeft", 4), ("ArrowDown", 4), ("ArrowRight", 4),
    ],
]

_CODE_POS: dict[str, tuple[float, int]] = {}
for _r_idx, _row_items in enumerate(_TKL_ROWS):
    _x = 0.0
    for _code, _span in _row_items:
        if _code:
            _CODE_POS[_code] = ((_x + _span * 0.5) / 74.0, _r_idx)
        _x += _span

# Precomputed physical X (0..1), Y row (0..5), and CAVA band (0..17) for every LED index 0..95
PHYS_X: list[float] = []
PHYS_ROW: list[int] = []
PHYS_BAND: list[int] = []
for _idx, _code in enumerate(LED_CODES):
    if _code in _CODE_POS:
        _nx, _ny = _CODE_POS[_code]
    else:
        _nx, _ny = ((_idx // ROWS) + 0.5) / COLS, _idx % ROWS
    PHYS_X.append(_nx)
    PHYS_ROW.append(_ny)
    PHYS_BAND.append(max(0, min(CAVA_BANDS - 1, int(_nx * CAVA_BANDS))))

VALID_MASK: list[bool] = [bool(code and code != "K64") for code in LED_CODES]


def col_row(index: int) -> tuple[int, int]:
    return index // ROWS, index % ROWS


def rgb_to_rgb565(r: int, g: int, b: int) -> int:
    r5 = (max(0, min(255, int(r))) >> 3) & 0x1F
    g6 = (max(0, min(255, int(g))) >> 2) & 0x3F
    b5 = (max(0, min(255, int(b))) >> 3) & 0x1F
    return (r5 << 11) | (g6 << 5) | b5


def rgb565_to_rgb(px: int) -> tuple[int, int, int]:
    r5 = (px >> 11) & 0x1F
    g6 = (px >> 5) & 0x3F
    b5 = px & 0x1F
    return ((r5 << 3) | (r5 >> 2), (g6 << 2) | (g6 >> 4), (b5 << 3) | (b5 >> 2))


def pack_rgb565_frame(pixels: Iterable[tuple[int, int, int]]) -> bytes:
    """Pack 96 (R, G, B) pixels into 192 bytes little-endian RGB565."""
    out = bytearray(PIXEL_COUNT * 2)
    idx = 0
    for r, g, b in pixels:
        if idx >= PIXEL_COUNT:
            break
        struct.pack_into("<H", out, idx * 2, rgb_to_rgb565(r, g, b))
        idx += 1
    return bytes(out)


def build_hid_packet(pixels: Iterable[tuple[int, int, int]], brightness: int = 4) -> bytes:
    """Build payload for Feature Report 7 opcode 0x21 (RAM-only)."""
    b_clamped = max(1, min(4, int(brightness)))
    return bytes([0x21, b_clamped, 0, 0, 0, 0, 0]) + pack_rgb565_frame(pixels)
