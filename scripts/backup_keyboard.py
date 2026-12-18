"""Backup keyboard state (read-only HID queries) and official stock V28 firmware."""
from __future__ import annotations

import ctypes
import hashlib
import json
import time
from ctypes import wintypes
from pathlib import Path

import requests

VID = 0x342D
PID = 0xE40F
TARGET_UP = 0xFF01
TARGET_U = 0x0001
REPORT_ID = 7
REPORT_SIZE = 256

STOCK_FW_URL = "https://fwupdate.darkproject.eu/GSKY/bin/DPKB_ONIONITE_87_ANSI_V28_20250429_171132.bin"
STOCK_FW_SHA256 = "730ab85aaff79e3db5829a3d6156c36c6bb9253abf2dd94e698d8ce8ef46ffb8"
STOCK_FW_SIZE = 41984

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
hid.HidD_GetAttributes.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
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


class HIDD_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("Size", wintypes.ULONG),
        ("VendorID", wintypes.USHORT),
        ("ProductID", wintypes.USHORT),
        ("VersionNumber", wintypes.USHORT),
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


def open_onionite_mi02() -> wintypes.HANDLE:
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
                if f"vid_{VID:04x}&pid_{PID:04x}" in path.lower():
                    h = kernel32.CreateFileW(path, 0xC0000000, 3, None, 3, 0, None)
                    if h == invalid:
                        h = kernel32.CreateFileW(path, 0, 3, None, 3, 0, None)
                    if h != invalid:
                        pp = ctypes.c_void_p()
                        caps = HIDP_CAPS()
                        if hid.HidD_GetPreparsedData(h, ctypes.byref(pp)):
                            hid.HidP_GetCaps(pp, ctypes.byref(caps))
                            hid.HidD_FreePreparsedData(pp)
                            if caps.UsagePage == TARGET_UP and caps.Usage == TARGET_U:
                                return h
                        kernel32.CloseHandle(h)
            idx += 1
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(dev_info)
    raise RuntimeError("Onionite MI_02 (0xFF01:0x0001) HID interface not found")


def query_feature(handle: wintypes.HANDLE, *cmd_bytes: int) -> bytes:
    tx = (ctypes.c_ubyte * REPORT_SIZE)()
    tx[0] = REPORT_ID
    for i, b in enumerate(cmd_bytes):
        tx[1 + i] = b & 0xFF
    if not hid.HidD_SetFeature(handle, tx, REPORT_SIZE):
        raise OSError(f"HidD_SetFeature failed for {cmd_bytes}: err={ctypes.GetLastError()}")
    time.sleep(0.06)
    rx = (ctypes.c_ubyte * REPORT_SIZE)()
    rx[0] = REPORT_ID
    if not hid.HidD_GetFeature(handle, rx, REPORT_SIZE):
        raise OSError(f"HidD_GetFeature failed for {cmd_bytes}: err={ctypes.GetLastError()}")
    return bytes(rx[1:])


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    backup_dir = root / "backup"
    backup_dir.mkdir(parents=True, exist_ok=True)

    # 1. Backup keyboard live state (read-only)
    h = open_onionite_mi02()
    try:
        fw = query_feature(h, 0x88)
        fw_ver = f"{fw[13] & 0x0F:x}{fw[14]:02x}"
        active_prof = query_feature(h, 0x81)[1]
        sleep_deb = query_feature(h, 0x8B)
        profiles = {}
        for p in (1, 2, 3):
            settings = query_feature(h, 0x82, p)
            key_norm = query_feature(h, 0x83, p, 1)
            key_fn = query_feature(h, 0x83, p, 2)
            snaptap = query_feature(h, 0x89, p)
            custom_slots = {}
            for slot in range(1, 6):
                p1 = query_feature(h, 0x8A, p, slot, 1)
                p2 = query_feature(h, 0x8A, p, slot, 2)
                custom_slots[str(slot)] = {"page1_hex": p1.hex(), "page2_hex": p2.hex()}
            profiles[str(p)] = {
                "settings_hex": settings.hex(),
                "active_effect_id": settings[7],
                "custom_slot": settings[51],
                "key_normal_hex": key_norm.hex(),
                "key_fn_hex": key_fn.hex(),
                "snaptap_hex": snaptap.hex(),
                "custom_slots": custom_slots,
            }
        state = {
            "vid": f"0x{VID:04X}",
            "pid": f"0x{PID:04X}",
            "firmware_version_hex": fw_ver,
            "firmware_raw_hex": fw[:32].hex(),
            "active_profile": active_prof,
            "sleep_timer_min": sleep_deb[1],
            "debounce_ms": sleep_deb[2],
            "profiles": profiles,
        }
        state_path = backup_dir / "keyboard_state_backup.json"
        state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
        print(f"Saved state backup: {state_path}")
        print(f"Keyboard FW={fw_ver}, active_profile={active_prof}, debounce={sleep_deb[2]}ms, active_effects={[profiles[str(p)]['active_effect_id'] for p in (1,2,3)]}")
    finally:
        kernel32.CloseHandle(h)

    # 2. Download & verify exact stock V28 firmware binary
    stock_path = backup_dir / "DPKB_ONIONITE_87_ANSI_V28_stock.bin"
    if stock_path.exists():
        data = stock_path.read_bytes()
    else:
        r = requests.get(STOCK_FW_URL, timeout=20)
        r.raise_for_status()
        data = r.content
        stock_path.write_bytes(data)

    sha = hashlib.sha256(data).hexdigest()
    assert len(data) == STOCK_FW_SIZE, f"Unexpected firmware size: {len(data)}"
    assert sha == STOCK_FW_SHA256, f"SHA-256 mismatch: {sha}"
    print(f"Verified stock V28 backup: {stock_path} ({len(data)} bytes, SHA-256 {sha})")


if __name__ == "__main__":
    main()
