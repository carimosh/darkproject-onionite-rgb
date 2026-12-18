"""Native Windows HID firmware flasher & backup restorer (no browser required)."""
from __future__ import annotations

import ctypes
import hashlib
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from server.hid_transport import PID, REPORT_ID, TARGET_U, TARGET_UP, VID, hid, kernel32, open_hid_interface

BL_VID = 0x2442
BL_PID = 0xB071
FW_SIZE = 41984
STOCK_SHA256 = "730ab85aaff79e3db5829a3d6156c36c6bb9253abf2dd94e698d8ce8ef46ffb8"


@dataclass
class FlashStatus:
    busy: bool = False
    progress: int = 0
    stage: str = "Готово"
    error: str = ""
    logs: list[str] = field(default_factory=list)


class NativeFlasher:
    """Flashes stock backup or RAM-Direct firmware over native hid.dll."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._lock = threading.Lock()
        self.status = FlashStatus()

    def _log(self, msg: str) -> None:
        ts = time.strftime("%H:%M:%S")
        with self._lock:
            self.status.logs.append(f"[{ts}] {msg}")
            if len(self.status.logs) > 80:
                self.status.logs = self.status.logs[-80:]

    def get_status(self) -> dict:
        with self._lock:
            return {
                "busy": self.status.busy,
                "progress": self.status.progress,
                "stage": self.status.stage,
                "error": self.status.error,
                "logs": list(self.status.logs),
            }

    def read_device_info(self) -> dict:
        kb = open_hid_interface(VID, PID, TARGET_UP, TARGET_U)
        if kb is None:
            bl = open_hid_interface(BL_VID, BL_PID, TARGET_UP, TARGET_U)
            if bl is not None:
                kernel32.CloseHandle(bl[0])
                return {"connected": False, "bootloader": True}
            return {"connected": False, "bootloader": False}

        h, rep_len = kb
        try:
            def query(*cmd: int) -> bytes:
                tx = (ctypes.c_ubyte * rep_len)()
                tx[0] = REPORT_ID
                for i, b in enumerate(cmd):
                    tx[1 + i] = b & 0xFF
                if not hid.HidD_SetFeature(h, tx, rep_len):
                    raise OSError(f"HidD_SetFeature err={ctypes.GetLastError()}")
                time.sleep(0.06)
                rx = (ctypes.c_ubyte * rep_len)()
                rx[0] = REPORT_ID
                if not hid.HidD_GetFeature(h, rx, rep_len):
                    raise OSError(f"HidD_GetFeature err={ctypes.GetLastError()}")
                return bytes(rx[1:])

            fw = query(0x88)
            prof = query(0x81)
            fw_ver = f"{fw[13] & 0x0F:x}{fw[14]:02x}"
            return {
                "connected": True,
                "bootloader": False,
                "firmware_version": fw_ver,
                "active_profile": prof[1],
            }
        finally:
            kernel32.CloseHandle(h)

    def start_flash(self, target: str, pause_streaming_cb, resume_streaming_cb) -> None:
        with self._lock:
            if self.status.busy:
                raise RuntimeError("Прошивка уже выполняется")
            self.status = FlashStatus(busy=True, progress=0, stage="Подготовка...", error="", logs=[])

        t = threading.Thread(
            target=self._flash_worker,
            args=(target, pause_streaming_cb, resume_streaming_cb),
            daemon=True,
        )
        t.start()

    def _flash_worker(self, target: str, pause_streaming_cb, resume_streaming_cb) -> None:
        was_streaming = pause_streaming_cb()
        try:
            if target == "stock":
                fw_path = self.root / "backup" / "DPKB_ONIONITE_87_ANSI_V28_stock.bin"
                expected_sha = STOCK_SHA256
                label = "STOCK V28 бэкап"
            elif target == "patch":
                fw_path = self.root / "firmware" / "onionite_v28_ram_direct.bin"
                expected_sha = None
                label = "RAM-Direct V28 патч"
            else:
                raise ValueError(f"Неизвестная цель прошивки: {target}")

            data = fw_path.read_bytes()
            sha = hashlib.sha256(data).hexdigest()
            self._log(f"Файл: {fw_path.name} ({len(data)} байт, SHA-256 {sha[:12]}...)")
            if len(data) != FW_SIZE:
                raise RuntimeError(f"Неверный размер: {len(data)} (ожидалось {FW_SIZE})")
            if expected_sha and sha != expected_sha:
                raise RuntimeError("Контрольная сумма стокового бэкапа не совпала")

            # Enter bootloader if keyboard is currently in normal mode
            bl = open_hid_interface(BL_VID, BL_PID, TARGET_UP, TARGET_U)
            if bl is None:
                kb = open_hid_interface(VID, PID, TARGET_UP, TARGET_U)
                if kb is None:
                    raise RuntimeError("Клавиатура 342D:E40F не найдена")
                h_kb, rep_len = kb
                self._log("Перевод клавиатуры в Bootloader (0x30)...")
                tx = (ctypes.c_ubyte * rep_len)()
                tx[0] = REPORT_ID
                tx[1] = 0x30
                hid.HidD_SetFeature(h_kb, tx, rep_len)
                kernel32.CloseHandle(h_kb)

                for _ in range(40):
                    time.sleep(0.25)
                    bl = open_hid_interface(BL_VID, BL_PID, TARGET_UP, TARGET_U)
                    if bl is not None:
                        break
                if bl is None:
                    raise RuntimeError("Bootloader 2442:B071 не появился")

            h_bl, bl_len = bl
            try:
                self._log(f"Подключён Bootloader 2442:B071 (ReportLen={bl_len})")
                chunk_size = 2048
                total_chunks = len(data) // chunk_size  # 20 (0..20)
                checksum = sum(data)
                pkt = (ctypes.c_ubyte * bl_len)()

                for idx in range(total_chunks + 1):
                    ctypes.memset(pkt, 0, bl_len)
                    pkt[0] = REPORT_ID
                    pkt[1] = 0x32
                    pkt[2] = idx
                    pkt[3] = total_chunks
                    if idx == total_chunks:
                        pkt[4] = (checksum >> 8) & 0xFF
                        pkt[5] = checksum & 0xFF
                    start = idx * chunk_size
                    end = min(len(data), start + chunk_size)
                    for j, val in enumerate(data[start:end]):
                        pkt[8 + j] = val
                    if not hid.HidD_SetFeature(h_bl, pkt, bl_len):
                        raise OSError(f"Ошибка записи блока {idx}: err={ctypes.GetLastError()}")
                    time.sleep(0.1)
                    pct = round((idx / total_chunks) * 100)
                    with self._lock:
                        self.status.progress = pct
                        self.status.stage = f"Запись {label}: блок {idx + 1}/{total_chunks + 1} ({pct}%)"

                self._log("Запись завершена, выход из Bootloader (0x30)...")
                ctypes.memset(pkt, 0, bl_len)
                pkt[0] = REPORT_ID
                pkt[1] = 0x30
                hid.HidD_SetFeature(h_bl, pkt, bl_len)
            finally:
                kernel32.CloseHandle(h_bl)

            # Wait for keyboard to re-enumerate in normal mode
            for _ in range(30):
                time.sleep(0.25)
                kb_back = open_hid_interface(VID, PID, TARGET_UP, TARGET_U)
                if kb_back is not None:
                    kernel32.CloseHandle(kb_back[0])
                    break

            with self._lock:
                self.status.progress = 100
                self.status.stage = f"Готово: {label} успешно прошит!"
                self.status.busy = False
            self._log(f"Успешно: {label} активен.")
        except Exception as exc:
            with self._lock:
                self.status.error = str(exc)
                self.status.stage = f"Ошибка: {exc}"
                self.status.busy = False
            self._log(f"ERROR: {exc}")
        finally:
            if was_streaming:
                resume_streaming_cb()
