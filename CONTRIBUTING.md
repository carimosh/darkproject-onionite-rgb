# Contributing to Dark Project Onionite Live RGB

Contributions are welcome! / Будем рады pull request'ам и баг-репортам!

## Development Setup / Среда разработки (Windows 10/11)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Mandatory Checks / Обязательные проверки

Before opening a pull request, run:

```powershell
python -m pytest -v tests/test_all.py
python firmware/verify_patch.py   # once stock V28 is downloaded
```

If you touch `OnioniteRGB.spec`, PyInstaller packaging, or firmware build scripts, also verify the full executable build:

```powershell
.\scripts\build_exe.ps1
```

## Hard Safety Rules / Правила безопасности

1. **Zero Flash writes on live streaming (`0x21`):** Any firmware change must pass `firmware/verify_patch.py` and never call SPI Flash erase/write routines from the `0x21` live-frame handler.
2. **Never commit secrets, personal backups, or blobs:** Keep `backup/*.bin`, `firmware/*.bin`, `backup/keyboard_state_backup.json`, and build artifacts ignored via `.gitignore`.
3. **Bilingual UI (`RU` + `EN`):** Add any new UI strings to `web/i18n.js` (`ru` and `en`) and tray translations in `app_main.py`.
