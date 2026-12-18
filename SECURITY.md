# Security Policy / Политика безопасности

## Supported Versions

Only the latest release on the `main` branch (`v1.x`) receives updates and security fixes.

## Reporting a Vulnerability or Firmware Safety Issue

If you discover a Flash-wear bug, bootloader issue, or vulnerability in the local HTTP/WebSocket host or native HID flasher:

- **Do not** open a public issue with exploit details if it could damage user hardware or compromise a running host.
- Open a private security advisory via the repository's **Security → Advisories → New draft security advisory** tab on GitHub, or contact the maintainer directly via GitHub.
- Include:
  1. Keyboard model / PID & firmware version (`0x88` readout).
  2. Steps to reproduce and expected vs actual HID behavior.
