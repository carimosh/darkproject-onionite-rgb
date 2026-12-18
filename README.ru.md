# Dark Project Onionite Live RGB

> [🇬🇧 English](README.md) | 🇷🇺 **Русский**

[![Windows](https://img.shields.io/badge/ОС-Windows%2010%20%2F%2011-0078D6?logo=windows)](https://github.com/carimosh/darkproject-onionite-rgb/releases)
[![CI](https://github.com/carimosh/darkproject-onionite-rgb/actions/workflows/ci.yml/badge.svg)](https://github.com/carimosh/darkproject-onionite-rgb/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Flash Wear](https://img.shields.io/badge/Запись%20во%20Flash-0%20(RAM--only%200x21)-2ecc71)](#безопасность-flash-памяти-zero-flash-wear)
[![License: MIT](https://img.shields.io/badge/Лицензия-MIT-yellow.svg)](LICENSE)

Настольное Windows-приложение (**WebView2 + системный трей + нативный USB HID**) для динамической подсветки клавиатуры **Dark Project Onionite 87 ANSI** (`VID 0x342D`, `PID 0xE40F`) в реальном времени — **спектральный эквалайзер CAVA**, **игровой Ambilight** и **гибридный режим** без единой записи во встроенную Flash-память при стриминге кадров.

<p align="center">
  <img src="docs/ui-ru.png" alt="Dark Project Onionite Live RGB — Русский интерфейс" width="880" />
</p>

---

## Возможности

- **Звук: CAVA (Аудио-спектр)**: 18-полосный логарифмический FFT-анализатор через Windows WASAPI Loopback (`pyaudiowpatch`), привязанный к реальной геометрии 87 клавиш. Поддерживает раскладки `Из центра` и `Слева направо`, 3 палитры (`Зелёный → Красный`, `Белый (CAVA)`, `Радуга`) и строго чёрный (`#000000`) фон на неактивных клавишах.
- **Звук: Бас-пульс**: динамическая реакция на низкие/высокие частоты и вспышка по всей матрице в такт битам.
- **Игры: Ambilight**: захват выбранного монитора через `mss` с выбором дисплея (`Монитор 1..N`), даунскейлом в сетку 16×6, настройкой насыщенности и плавности (EMA).
- **Гибрид (Игра + Бас)**: живые цвета экрана с наложением аудио-импульсов.
- **Двуязычный интерфейс и трей (`RU / EN`)**: мгновенное переключение языка в окне WebView2, на странице прошивальщика и в меню трея. Закрытие окна сворачивает программу в системный трей, не прерывая работу подсветки.
- **Сохранение настроек**: все параметры автоматически сохраняются в `%LOCALAPPDATA%\OnioniteRGB\config.json` с валидацией диапазонов.
- **Встроенный нативный HID-прошивальщик**: резервная копия состояния, прошивка RAM-Direct V28 патча и откат на оригинальный сток V28 в один клик внутри приложения (через bootloader `0x2442:0xB071`).

---

## Безопасность Flash-памяти (Zero Flash Wear)

Стоковая прошивка при записи пользовательской подсветки пишет данные во внутреннюю SPI Flash контроллера — у неё ограниченный ресурс циклов перезаписи и низкая скорость для эффектов 45+ FPS.

Патч V28 ([`firmware/build_patch.py`](firmware/build_patch.py), проверяемый [`firmware/verify_patch.py`](firmware/verify_patch.py)) добавляет два **исключительно RAM-ориентированных** HID-опкода:

```text
  Приложение (45–60 FPS) ──▶ Нативный HID ──▶ Опкод 0x21 (199 байт RGB565)
                                                  │
                                                  ▼
                                         Буфер SRAM контроллера
                                       (0 вызовов записи во Flash)
                                                  │
                         ┌────────────────────────┴────────────────────────┐
                         ▼                                                 ▼
              Кадры приходят (< 1.5 с)                        Выход / Опкод 0x22
          Клавиатура рисует кадры из SRAM              Watchdog возвращает стоковый профиль
```

- **`0x21` (RAM-кадр)**: записывает 96 пикселей в формате RGB565 напрямую в видеобуфер в SRAM и сбрасывает watchdog-таймер (~1.5 с). **Функции записи/стирания Flash не вызываются.**
- **`0x22` (Выход из live-режима)**: мгновенно возвращает клавиатуру к текущему профилю во Flash без переподключения кабеля.
- **Автовозврат**: при закрытии приложения или паузе watchdog сам возвращает стоковую подсветку через ~1.5 секунды.

---

## Быстрый старт

### Вариант 1: Готовый EXE (Рекомендуется)

1. Скачайте **`OnioniteRGB.exe`** со страницы [GitHub Releases](https://github.com/carimosh/darkproject-onionite-rgb/releases).
2. Запустите `OnioniteRGB.exe` (Python не требуется; используется встроенный в Windows 10/11 Microsoft Edge WebView2 Runtime).
3. При первом запуске откройте **Прошивка / Бэкап** в правом верхнем углу и нажмите **Прошить RAM-Direct V28 патч** (в любой момент можно вернуться на сток кнопкой **Откатиться на STOCK V28 бэкап**).
   > **Совет:** Перед первой прошивкой при желании сохраните текущие профили клавиатуры скриптом `python scripts/backup_keyboard.py`.

### Вариант 2: Запуск и сборка из исходников

```powershell
git clone https://github.com/carimosh/darkproject-onionite-rgb.git
cd darkproject-onionite-rgb
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Автоматическая загрузка/проверка стока V28, сборка патча и компиляция автономного `OnioniteRGB.exe`:

```powershell
.\scripts\build_exe.ps1
```

Либо запуск напрямую из исходников (после того как `build_exe.ps1` подготовил прошивки):

```powershell
python app_main.py
```

Скрипт `scripts\build_exe.ps1` автоматически:
1. Проверит наличие и SHA-256 официальной прошивки `DPKB_ONIONITE_87_ANSI_V28` (`730ab85aaff79e3db5829a3d6156c36c6bb9253abf2dd94e698d8ce8ef46ffb8`), при необходимости скачает её.
2. Соберёт патч `firmware/onionite_v28_ram_direct.bin` и запустит `firmware/verify_patch.py` (`0` путей записи во Flash).
3. Соберёт единый `OnioniteRGB.exe` через PyInstaller (`OnioniteRGB.spec`).

---

## Совместимое оборудование

| Компонент | Идентификатор / Параметры |
| --- | --- |
| Клавиатура | Dark Project Onionite 87 ANSI (`VID 0x342D`, `PID 0xE40F`) |
| Bootloader | `VID 0x2442`, `PID 0xB071` |
| База прошивки | `DPKB_ONIONITE_87_ANSI_V28` (`41 984` байта, SHA-256 `730ab85a...`) |
| HID Usage | `0xFF01 : 0x0001` (Report ID `7`, feature report 256 байт) |

---

## Структура проекта

```text
app_main.py              # Точка входа: окно WebView2, системный трей (pystray), сервер FastAPI
server/
  app.py                 # HTTP API (/api/status, /api/config, /api/flash/*) и WebSocket /ws/stream
  audio_capture.py       # Захват WASAPI Loopback и 18-полосный CAVA FFT-анализатор
  config_store.py        # Хранилище конфигурации в %LOCALAPPDATA%\OnioniteRGB\config.json
  effects.py             # Рендереры (audio_spectrum, audio_pulse, screen_ambilight, hybrid)
  hid_flasher.py         # Нативный HID-прошивальщик (переход в 2442:B071, прошивка и проверка)
  hid_transport.py       # Низкоуровневый HID-транспорт для RAM-опкодов 0x21 / 0x22
  led_map.py             # Физическая раскладка 87 клавиш (96 LED-слотов, 16x6) и RGB565-пакеты
  screen_capture.py      # Мультимониторный захват экрана (mss) и даунскейл в 16x6
web/
  index.html, app.js     # Интерфейс управления WebView2 и живое превью матрицы
  flasher.html, flasher.js
  i18n.js                # Общий словарь локализации RU / EN
firmware/
  build_patch.py         # Детерминированный генератор RAM-Direct патча V28
  verify_patch.py        # Статический верификатор инвариантов и отсутствия записи во Flash
scripts/
  backup_keyboard.py     # Резервная копия настроек клавиатуры (read-only) и проверка стока V28
  build_exe.ps1          # Полная сборка и проверка OnioniteRGB.exe
tests/
  test_all.py            # Модульные тесты (pytest)
```

---

## Тесты

```powershell
python -m pytest -v tests/test_all.py
python firmware/verify_patch.py
```

---

## Отказ от ответственности

Прошивка модифицированного ПО контроллера всегда несёт потенциальный риск. Патч RAM-Direct V28 проходит автоматическую статическую проверку (`0` записей во Flash в live-режиме), а в приложение встроен полный откат на стоковую прошивку V28, однако **вы используете программу на свой страх и риск**.

## Лицензия

Рекомендации для контрибьюторов: [CONTRIBUTING.md](CONTRIBUTING.md) | Политика безопасности: [SECURITY.md](SECURITY.md)  
[MIT](LICENSE)
