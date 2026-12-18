"""Static & safety verification of onionite_v28_ram_direct.bin."""
from __future__ import annotations

import hashlib
import struct
from pathlib import Path

from build_patch import CAVE_ADDR, CAVE_END, IMAGE_BASE, STOCK_SHA256, STOCK_SIZE

FLASH_WRITE_FUNCS = {
    0x080084AE,
    0x0800C34C,
    0x0800C404,
    0x0800C594,
    0x0800C740,
    0x0800C7F4,
    0x0800CBE0,
    0x0800CD16,
}

ALLOWED_HOOK_ADDRS = {
    0x080071EC,
    0x0800905A,
    0x08009498,
    0x080094AC,
    0x080094C4,
    0x08009B20,
    0x0800CE38,
}


def decode_branch32(addr: int, h1: int, h2: int) -> int:
    s = (h1 >> 10) & 1
    j1 = (h2 >> 13) & 1
    j2 = (h2 >> 11) & 1
    i1 = (~(j1 ^ s)) & 1
    i2 = (~(j2 ^ s)) & 1
    imm = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    if s:
        imm -= 1 << 25
    return addr + 4 + imm


def verify_patched_image(stock_path: Path, patched_path: Path) -> None:
    stock = stock_path.read_bytes()
    patched = patched_path.read_bytes()

    assert len(stock) == STOCK_SIZE
    assert hashlib.sha256(stock).hexdigest() == STOCK_SHA256
    assert len(patched) == STOCK_SIZE

    allowed_offsets = set(range(CAVE_ADDR - IMAGE_BASE, CAVE_END - IMAGE_BASE))
    for addr in ALLOWED_HOOK_ADDRS:
        off = addr - IMAGE_BASE
        allowed_offsets.update(range(off, off + 4))

    changed = [i for i, (a, b) in enumerate(zip(stock, patched)) if a != b]
    outside = [i for i in changed if i not in allowed_offsets]
    assert not outside, f"Unexpected modified offsets outside patch regions: {[hex(IMAGE_BASE+i) for i in outside[:10]]}"

    # Verify all hooks decode cleanly to CAVE_ADDR..CAVE_END (or 0x08008f24 for Effect 11)
    for addr in ALLOWED_HOOK_ADDRS:
        off = addr - IMAGE_BASE
        h1, h2 = struct.unpack_from("<HH", patched, off)
        assert (h1 & 0xF800) == 0xF000 and (h2 & 0xD000) in (0x9000, 0xD000), f"Invalid Thumb-2 branch at 0x{addr:08x}"
        tgt = decode_branch32(addr, h1, h2)
        if addr == 0x0800905A:
            assert tgt == 0x08008F24, f"Effect 11 target mismatch: 0x{tgt:08x}"
        else:
            assert CAVE_ADDR <= tgt < CAVE_END, f"Hook at 0x{addr:08x} points outside cave: 0x{tgt:08x}"

    # Verify ZERO calls or branches from the patch cave to any Flash/SPI write function
    cave = patched[CAVE_ADDR - IMAGE_BASE : CAVE_END - IMAGE_BASE]
    for o in range(0, len(cave) - 3, 2):
        h1, h2 = struct.unpack_from("<HH", cave, o)
        if (h1 & 0xF800) == 0xF000 and (h2 & 0xD000) in (0x9000, 0xD000):
            tgt = decode_branch32(CAVE_ADDR + o, h1, h2)
            assert tgt not in FLASH_WRITE_FUNCS, f"FORBIDDEN Flash write call from 0x{CAVE_ADDR+o:08x} -> 0x{tgt:08x}"

    # Verify no Flash/SPI peripheral base literals inside the patch cave
    for o in range(0, len(cave) - 3, 4):
        w = struct.unpack_from("<I", cave, o)[0]
        assert not (0x40000000 <= w <= 0x400FFFFF), f"Unexpected peripheral pointer 0x{w:08x} in cave"

    print(f"VERIFICATION PASSED: {len(changed)} bytes changed, 0 Flash-write paths, all hooks valid.")


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    verify_patched_image(
        root / "backup" / "DPKB_ONIONITE_87_ANSI_V28_stock.bin",
        root / "firmware" / "onionite_v28_ram_direct.bin",
    )


if __name__ == "__main__":
    main()
