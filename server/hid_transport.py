"""Native Windows HID transport (RAM-only 0x21/0x22) for background streaming without browser."""
from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes

from server.led_map import PIXEL_COUNT, pack_rgb565_frame

VID = 0x342D
PID = 0xE40F
TARGET_UP = 0xFF01
TARGET_U = 0x0001
REPORT_ID = 7
REPORT_SIZE = 256

setupapi = ctypes.windll.setupapi
hid = ctypes.windll.hid
kernel32 = ctypes.windll.kernel32

kernel32.CreateFileW.restype = wintypes.HANDLE
kernel32.CreateFileW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
setupapi.SetupDiGetClassDevsW.restype = wintypes.HANDLE
setupapi.SetupDiEnumDeviceInterfaces.argtypes = [
    wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
]
setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [
    wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p,
]
setupapi.SetupDiDestroyDeviceInfoList.argtypes = [wintypes.HANDLE]
hid.HidD_GetPreparsedData.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
hid.HidD_SetFeature.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
hid.HidD_GetFeature.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("InterfaceClassGuid", GUID),
        ("Flags", wintypes.DWORD),
        ("Reserved", ctypes.POINTER(ctypes.c_ulong)),
    ]


class HIDP_CAPS(ctypes.Structure):
    _fields_ = [
        ("Usage", wintypes.USHORT),
        ("UsagePage", wintypes.USHORT),
        ("InputReportByteLength", wintypes.USHORT),
        ("OutputReportByteLength", wintypes.USHORT),
        ("FeatureReportByteLength", wintypes.USHORT),
        ("Reserved", wintypes.USHORT * 17),
        ("NumberLinkCollectionNodes", wintypes.USHORT),
        ("NumberInputButtonCaps", wintypes.USHORT),
        ("NumberInputValueCaps", wintypes.USHORT),
        ("NumberInputDataIndices", wintypes.USHORT),
        ("NumberOutputButtonCaps", wintypes.USHORT),
        ("NumberOutputValueCaps", wintypes.USHORT),
        ("NumberOutputDataIndices", wintypes.USHORT),
        ("NumberFeatureButtonCaps", wintypes.USHORT),
        ("NumberFeatureValueCaps", wintypes.USHORT),
        ("NumberFeatureDataIndices", wintypes.USHORT),
    ]


def open_hid_interface(
    vid: int = VID,
    pid: int = PID,
    usage_page: int = TARGET_UP,
    usage: int = TARGET_U,
) -> tuple[wintypes.HANDLE, int] | None:
    """Find and open matching HID interface, returning (handle, feature_report_bytes)."""
    hid_guid = GUID()
    hid.HidD_GetHidGuid(ctypes.byref(hid_guid))
    dev_info = setupapi.SetupDiGetClassDevsW(ctypes.byref(hid_guid), None, None, 0x12)
    idx = 0
    if_data = SP_DEVICE_INTERFACE_DATA()
    if_data.cbSize = ctypes.sizeof(SP_DEVICE_INTERFACE_DATA)
    invalid = wintypes.HANDLE(-1).value
    try:
        while setupapi.SetupDiEnumDeviceInterfaces(dev_info, None, ctypes.byref(hid_guid), idx, ctypes.byref(if_data)):
            req = wintypes.DWORD()
            setupapi.SetupDiGetDeviceInterfaceDetailW(dev_info, ctypes.byref(if_data), None, 0, ctypes.byref(req), None)
            buf = ctypes.create_string_buffer(req.value)
            ctypes.cast(buf, ctypes.POINTER(wintypes.DWORD))[0] = 8
            if setupapi.SetupDiGetDeviceInterfaceDetailW(dev_info, ctypes.byref(if_data), buf, req.value, None, None):
                path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
                if f"vid_{vid:04x}&pid_{pid:04x}" in path.lower():
                    h = kernel32.CreateFileW(path, 0xC0000000, 3, None, 3, 0, None)
                    if h == invalid:
                        h = kernel32.CreateFileW(path, 0, 3, None, 3, 0, None)
                    if h != invalid:
                        pp = ctypes.c_void_p()
                        caps = HIDP_CAPS()
                        if hid.HidD_GetPreparsedData(h, ctypes.byref(pp)):
                            hid.HidP_GetCaps(pp, ctypes.byref(caps))
                            hid.HidD_FreePreparsedData(pp)
                            if caps.UsagePage == usage_page and caps.Usage == usage:
                                return h, int(caps.FeatureReportByteLength)
                        kernel32.CloseHandle(h)
            idx += 1
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(dev_info)
    return None


def find_and_open_mi02() -> wintypes.HANDLE | None:
    res = open_hid_interface(VID, PID, TARGET_UP, TARGET_U)
    return res[0] if res else None


class OnioniteNativeHID:
    """Thread-safe RAM-only HID sender for Onionite (0x21 / 0x22)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._handle: wintypes.HANDLE | None = None
        self._tx = (ctypes.c_ubyte * REPORT_SIZE)()
        self.connected = False
        self.last_error = ""
        self.sent_frames = 0
        self.fps = 0
        self._fps_count = 0
        self._fps_t0 = time.monotonic()

    def _ensure_open(self) -> bool:
        if self._handle is not None:
            return True
        h = find_and_open_mi02()
        if h is None:
            self.connected = False
            self.last_error = "Клавиатура 342D:E40F не найдена"
            return False
        self._handle = h
        self.connected = True
        self.last_error = ""
        return True

    def close(self) -> None:
        with self._lock:
            if self._handle is not None:
                kernel32.CloseHandle(self._handle)
                self._handle = None
            self.connected = False
            self.fps = 0

    def send_ram_frame(self, rgb565_bytes: bytes, brightness: int = 4) -> bool:
        """Send 192-byte RGB565 frame via RAM-only opcode 0x21 (0 Flash writes)."""
        if len(rgb565_bytes) < PIXEL_COUNT * 2:
            return False
        with self._lock:
            if not self._ensure_open():
                return False
            ctypes.memset(self._tx, 0, REPORT_SIZE)
            self._tx[0] = REPORT_ID
            self._tx[1] = 0x21
            self._tx[2] = max(1, min(4, int(brightness)))
            # Copy 192 bytes into payload offset 7 (report byte index 8)
            ctypes.memmove(ctypes.byref(self._tx, 8), rgb565_bytes, PIXEL_COUNT * 2)
            ok = bool(hid.HidD_SetFeature(self._handle, self._tx, REPORT_SIZE))
            if not ok:
                err = ctypes.GetLastError()
                kernel32.CloseHandle(self._handle)
                self._handle = None
                self.connected = False
                self.last_error = f"HID error {err}"
                self.fps = 0
                return False
            self.sent_frames += 1
            self._fps_count += 1
            now = time.monotonic()
            if now - self._fps_t0 >= 0.5:
                self.fps = round(self._fps_count / (now - self._fps_t0))
                self._fps_count = 0
                self._fps_t0 = now
            return True

    def send_pixels(self, pixels, brightness: int = 4) -> bool:
        return self.send_ram_frame(pack_rgb565_frame(pixels), brightness=brightness)

    def send_exit(self) -> bool:
        """Send RAM-only exit opcode 0x22 and release HID handle."""
        with self._lock:
            if not self._ensure_open():
                return False
            ctypes.memset(self._tx, 0, REPORT_SIZE)
            self._tx[0] = REPORT_ID
            self._tx[1] = 0x22
            ok = bool(hid.HidD_SetFeature(self._handle, self._tx, REPORT_SIZE))
            kernel32.CloseHandle(self._handle)
            self._handle = None
            self.connected = False
            self.fps = 0
            return ok
