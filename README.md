# Dark Project Onionite Live RGB

> 🇬🇧 **English** | [🇷🇺 Русский](README.ru.md)

[![Windows](https://img.shields.io/badge/OS-Windows%2010%20%2F%2011-0078D6?logo=windows)](https://github.com/carimosh/darkproject-onionite-rgb/releases)
[![CI](https://github.com/carimosh/darkproject-onionite-rgb/actions/workflows/ci.yml/badge.svg)](https://github.com/carimosh/darkproject-onionite-rgb/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Flash Wear](https://img.shields.io/badge/Flash%20Writes-0%20(RAM--only%200x21)-2ecc71)](#zero-flash-wear-architecture)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Real-time **CAVA audio spectrum**, **screen Ambilight**, and **hybrid** RGB lighting controller for the **Dark Project Onionite 87 ANSI** mechanical keyboard (`VID 0x342D`, `PID 0xE40F`) — powered by a standalone Windows desktop app (WebView2 + system tray + native USB HID) with **zero SPI Flash writes** while streaming frames.

<p align="center">
  <img src="docs/ui-en.png" alt="Dark Project Onionite Live RGB — English UI" width="880" />
</p>

---

## Features

- **Audio CAVA Spectrum**: 18-band logarithmic FFT analyzer over Windows WASAPI loopback (`pyaudiowpatch`) mapped directly to the physical 87-key coordinates, with `Center Out` and `Left to Right` layouts, 3 palettes (`Green → Red`, `White (CAVA)`, `Rainbow`), and pure black (`#000000`) background on inactive keys.
- **Audio Bass Pulse**: Reactive low/high-frequency bass impact and beat flash across the matrix.
- **Game / Screen Ambilight**: Low-latency monitor capture (`mss`) with monitor selector (`Monitor 1..N`), downscaled to the 16×6 LED grid with configurable saturation and EMA smoothing.
- **Hybrid Mode**: Combines live screen Ambilight colors with audio bass impulses.
- **Bilingual UI & System Tray (`EN / RU`)**: Instant language toggle in the WebView2 UI, flasher page, and system tray menu. Closing the window minimizes it to the system tray while live RGB continues running smoothly.
- **Persistent Settings**: Saved automatically in `%LOCALAPPDATA%\OnioniteRGB\config.json` with safe bounds validation.
- **Built-in Native HID Flasher**: Safely backup state, flash the RAM-Direct V28 patch, or restore the exact official V28 stock firmware in one click via Windows HID (`0x2442:0xB071` bootloader).

---

## Zero Flash Wear Architecture

The stock keyboard firmware writes custom LED profiles directly to the MCU's internal SPI Flash, which has limited write endurance and is too slow for 45+ FPS effects.

This project builds a minimal V28 binary patch ([`firmware/build_patch.py`](firmware/build_patch.py), verified by [`firmware/verify_patch.py`](firmware/verify_patch.py)) that adds two **SRAM-only** HID commands:

```text
  App (45–60 FPS) ──▶ Native Windows HID ──▶ Opcode 0x21 (199 bytes RGB565)
                                                  │
                                                  ▼
                                         Keyboard SRAM Buffer
                                      (0 SPI Flash write calls)
                                                  │
                         ┌────────────────────────┴────────────────────────┐
                         ▼                                                 ▼
             Frames arriving (< 1.5s)                         App exits / Opcode 0x22
          Matrix renders live SRAM frames                  Watchdog restores stock Flash profile
```

- **`0x21` (RAM Frame)**: Writes 96 RGB565 pixels straight into the live LED framebuffer in SRAM and resets a ~1.5 s watchdog timer. **Zero Flash erase/program paths are touched.**
- **`0x22` (Exit Live Mode)**: Immediately hands lighting control back to the stored Flash profile without unplugging the keyboard.
- **Auto-Recovery**: If the app closes or USB pauses, the keyboard firmware watchdog automatically reverts to your stock Flash lighting profile within ~1.5 seconds.

---

## Quick Start

### Option 1: Standalone EXE (Recommended)

1. Download **`OnioniteRGB.exe`** from [GitHub Releases](https://github.com/carimosh/darkproject-onionite-rgb/releases).
2. Run `OnioniteRGB.exe` (no Python installation required; requires Windows 10/11 WebView2 Runtime, preinstalled on Windows).
3. On first use, open **Firmware / Backup** in the top-right corner and click **Flash RAM-Direct V28 Patch** (you can click **Restore STOCK V28 Backup** at any time to revert).
   > **Note:** Before flashing custom firmware for the first time from source, consider backing up your profiles with `python scripts/backup_keyboard.py`.

### Option 2: Run & Build from Source

```powershell
git clone https://github.com/carimosh/darkproject-onionite-rgb.git
cd darkproject-onionite-rgb
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Build the verified RAM-Direct patch and standalone executable:

```powershell
.\scripts\build_exe.ps1
```

Or run directly from source after `build_exe.ps1` downloads & patches V28:

```powershell
python app_main.py
```

The build script automatically:
1. Downloads official `DPKB_ONIONITE_87_ANSI_V28` firmware if missing and verifies its SHA-256 (`730ab85aaff79e3db5829a3d6156c36c6bb9253abf2dd94e698d8ce8ef46ffb8`).
2. Builds `firmware/onionite_v28_ram_direct.bin` and runs `firmware/verify_patch.py` (`0 Flash-write paths`).
3. Packages `OnioniteRGB.exe` via PyInstaller (`OnioniteRGB.spec`).

---

## Hardware Compatibility

| Component | Identifier / Spec |
| --- | --- |
| Keyboard | Dark Project Onionite 87 ANSI (`VID 0x342D`, `PID 0xE40F`) |
| Bootloader | `VID 0x2442`, `PID 0xB071` |
| Stock Firmware Base | `DPKB_ONIONITE_87_ANSI_V28` (`41,984` bytes, SHA-256 `730ab85a...`) |
| HID Usage Page | `0xFF01 : 0x0001` (Report ID `7`, 256-byte feature report) |

---

## Project Structure

```text
app_main.py              # Entry point: WebView2 window, system tray (pystray), FastAPI server
server/
  app.py                 # REST API (/api/status, /api/config, /api/flash/*) & /ws/stream preview
  audio_capture.py       # WASAPI loopback capture & 18-band CAVA logarithmic FFT analyzer
  config_store.py        # Persistent JSON config in %LOCALAPPDATA%\OnioniteRGB\config.json
  effects.py             # Effect renderers (audio_spectrum, audio_pulse, screen_ambilight, hybrid)
  hid_flasher.py         # Native Windows HID flasher (reboot to 2442:B071, flash & verify)
  hid_transport.py       # Low-level HID streamer for RAM-only 0x21 / 0x22 opcodes
  led_map.py             # Physical 87-key / 96-LED matrix layout & RGB565 packet packer
  screen_capture.py      # Multi-monitor screen capture (mss) downscaled to 16x6 grid
web/
  index.html, app.js     # WebView2 lighting control UI + live 87-key preview
  flasher.html, flasher.js
  i18n.js                # Shared RU / EN localization dictionary
firmware/
  build_patch.py         # Deterministic RAM-Direct V28 binary patcher
  verify_patch.py        # Static invariant & Flash-safety verifier
scripts/
  backup_keyboard.py     # Read-only keyboard profile/state backup & stock V28 verification
  build_exe.ps1          # End-to-end download, patch verification, and PyInstaller build
tests/
  test_all.py            # Automated pytest suite
```

---

## Tests

```powershell
python -m pytest -v tests/test_all.py
python firmware/verify_patch.py
```

---

## Disclaimer

Custom firmware patching carries inherent hardware risk. While the RAM-Direct V28 patch is statically verified (`0` Flash writes during live streaming) and includes full stock V28 recovery via native HID, **use at your own risk**.

## License

See [CONTRIBUTING.md](CONTRIBUTING.md) for development guidelines and [SECURITY.md](SECURITY.md) for reporting issues.  
[MIT](LICENSE)
