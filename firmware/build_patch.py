"""Build the RAM-only Direct RGB micro-patch on top of stock DPKB_ONIONITE_87_ANSI V28."""
from __future__ import annotations

import hashlib
import struct
from pathlib import Path

IMAGE_BASE = 0x08007000
STOCK_SIZE = 41984
STOCK_SHA256 = "730ab85aaff79e3db5829a3d6156c36c6bb9253abf2dd94e698d8ce8ef46ffb8"

# Unused 256-byte heap area between _ebss (0x20004358) and stack limit (0x20004458)
SRAM_DIRECT_TTL = 0x20004358
SRAM_DIRECT_FLAGS = 0x2000435C

# Free patch cave: Effect 11 (Color Discharge) helper at 0x0800bdd0..0x0800bf0c (316 bytes)
# Effect 11 entry at 0x0800905a is redirected to Effect 9 (Ripples) at 0x08008f24.
CAVE_ADDR = 0x0800BDD0
CAVE_END = 0x0800BF0C


class ThumbAsm:
    """Minimal deterministic ARMv7-M Thumb-1 / Thumb-2 assembler."""

    def __init__(self, org: int) -> None:
        self.org = org
        self.buf = bytearray()
        self.labels: dict[str, int] = {}
        self.fixups: list[tuple[int, str, str]] = []

    @property
    def pc(self) -> int:
        return self.org + len(self.buf)

    def label(self, name: str) -> None:
        self.labels[name] = self.pc

    def u16(self, hw: int) -> None:
        self.buf += struct.pack("<H", hw & 0xFFFF)

    def u32(self, w: int) -> None:
        self.buf += struct.pack("<I", w & 0xFFFFFFFF)

    def align4(self) -> None:
        if self.pc % 4 != 0:
            self.u16(0xBF00)  # NOP

    def movs(self, rd: int, imm8: int) -> None:
        assert 0 <= rd <= 7 and 0 <= imm8 <= 255
        self.u16(0x2000 | (rd << 8) | imm8)

    def mov(self, rd: int, rm: int) -> None:
        d = (rd >> 3) & 1
        self.u16(0x4600 | (d << 7) | (rm << 3) | (rd & 7))

    def adds_imm(self, rd: int, imm8: int) -> None:
        assert 0 <= rd <= 7 and 0 <= imm8 <= 255
        self.u16(0x3000 | (rd << 8) | imm8)

    def subs_imm(self, rd: int, imm8: int) -> None:
        assert 0 <= rd <= 7 and 0 <= imm8 <= 255
        self.u16(0x3800 | (rd << 8) | imm8)

    def cmp_imm(self, rn: int, imm8: int) -> None:
        assert 0 <= rn <= 7 and 0 <= imm8 <= 255
        self.u16(0x2800 | (rn << 8) | imm8)

    def lsls(self, rd: int, rm: int, imm5: int) -> None:
        assert 0 <= rd <= 7 and 0 <= rm <= 7 and 0 <= imm5 <= 31
        self.u16(0x0000 | (imm5 << 6) | (rm << 3) | rd)

    def lsrs(self, rd: int, rm: int, imm5: int) -> None:
        assert 0 <= rd <= 7 and 0 <= rm <= 7 and 1 <= imm5 <= 31
        self.u16(0x0800 | (imm5 << 6) | (rm << 3) | rd)

    def orrs(self, rdn: int, rm: int) -> None:
        assert 0 <= rdn <= 7 and 0 <= rm <= 7
        self.u16(0x4300 | (rm << 3) | rdn)

    def ands(self, rdn: int, rm: int) -> None:
        assert 0 <= rdn <= 7 and 0 <= rm <= 7
        self.u16(0x4000 | (rm << 3) | rdn)

    def ldr_imm(self, rt: int, rn: int, imm_bytes: int) -> None:
        assert 0 <= rt <= 7 and 0 <= rn <= 7 and imm_bytes % 4 == 0 and 0 <= imm_bytes <= 124
        self.u16(0x6800 | ((imm_bytes // 4) << 6) | (rn << 3) | rt)

    def str_imm(self, rt: int, rn: int, imm_bytes: int) -> None:
        assert 0 <= rt <= 7 and 0 <= rn <= 7 and imm_bytes % 4 == 0 and 0 <= imm_bytes <= 124
        self.u16(0x6000 | ((imm_bytes // 4) << 6) | (rn << 3) | rt)

    def ldrb_imm(self, rt: int, rn: int, imm5: int) -> None:
        assert 0 <= rt <= 7 and 0 <= rn <= 7 and 0 <= imm5 <= 31
        self.u16(0x7800 | (imm5 << 6) | (rn << 3) | rt)

    def ldrb_reg(self, rt: int, rn: int, rm: int) -> None:
        assert 0 <= rt <= 7 and 0 <= rn <= 7 and 0 <= rm <= 7
        self.u16(0x5C00 | (rm << 6) | (rn << 3) | rt)

    def ldrh_imm(self, rt: int, rn: int, imm_bytes: int) -> None:
        assert 0 <= rt <= 7 and 0 <= rn <= 7 and imm_bytes % 2 == 0 and 0 <= imm_bytes <= 62
        self.u16(0x8800 | ((imm_bytes // 2) << 6) | (rn << 3) | rt)

    def strb_imm(self, rt: int, rn: int, imm5: int) -> None:
        assert 0 <= rt <= 7 and 0 <= rn <= 7 and 0 <= imm5 <= 31
        self.u16(0x7000 | (imm5 << 6) | (rn << 3) | rt)

    def strb_w(self, rt: int, rn: int, imm12: int) -> None:
        assert 0 <= rt <= 15 and 0 <= rn <= 15 and 0 <= imm12 <= 4095
        self.u16(0xF880 | rn)
        self.u16((rt << 12) | imm12)

    def movw(self, rd: int, imm16: int) -> None:
        assert 0 <= rd <= 15 and 0 <= imm16 <= 0xFFFF
        imm4 = (imm16 >> 12) & 0xF
        i = (imm16 >> 11) & 1
        imm3 = (imm16 >> 8) & 0x7
        imm8 = imm16 & 0xFF
        self.u16(0xF240 | (i << 10) | imm4)
        self.u16((imm3 << 12) | (rd << 8) | imm8)

    def push(self, reg_mask: int, lr: bool = False) -> None:
        self.u16(0xB400 | (0x0100 if lr else 0) | (reg_mask & 0xFF))

    def pop(self, reg_mask: int, pc: bool = False) -> None:
        self.u16(0xBC00 | (0x0100 if pc else 0) | (reg_mask & 0xFF))

    def blx(self, rm: int) -> None:
        self.u16(0x4780 | (rm << 3))

    def bx(self, rm: int) -> None:
        self.u16(0x4700 | (rm << 3))

    def ldr_lit(self, rt: int, label: str) -> None:
        assert 0 <= rt <= 7
        self.fixups.append((len(self.buf), "ldr_lit", f"{rt}:{label}"))
        self.u16(0x4800 | (rt << 8))

    def bcc(self, cond: int, label: str) -> None:
        assert 0 <= cond <= 13
        self.fixups.append((len(self.buf), "bcc", f"{cond}:{label}"))
        self.u16(0xD000 | (cond << 8))

    def beq(self, label: str) -> None:
        self.bcc(0, label)

    def bne(self, label: str) -> None:
        self.bcc(1, label)

    def bls(self, label: str) -> None:
        self.bcc(9, label)

    def b_abs(self, target_addr: int) -> None:
        self.buf += encode_branch32(self.pc, target_addr, link=False)

    def bl_abs(self, target_addr: int) -> None:
        self.buf += encode_branch32(self.pc, target_addr, link=True)

    def resolve(self) -> bytes:
        for off, kind, arg in self.fixups:
            pc_addr = self.org + off
            if kind == "ldr_lit":
                rt_s, lbl = arg.split(":")
                target = self.labels[lbl]
                assert target % 4 == 0, f"Literal {lbl} not 4-byte aligned: 0x{target:08x}"
                base_pc = (pc_addr + 4) & ~3
                delta = target - base_pc
                assert 0 <= delta <= 1020 and delta % 4 == 0, f"LDR literal out of range: {delta}"
                hw = 0x4800 | (int(rt_s) << 8) | (delta // 4)
                struct.pack_into("<H", self.buf, off, hw)
            elif kind == "bcc":
                cond_s, lbl = arg.split(":")
                target = self.labels[lbl]
                delta = target - (pc_addr + 4)
                assert -256 <= delta <= 254 and delta % 2 == 0, f"Bcc out of range: {delta}"
                hw = 0xD000 | (int(cond_s) << 8) | ((delta >> 1) & 0xFF)
                struct.pack_into("<H", self.buf, off, hw)
        return bytes(self.buf)


def encode_branch32(pc_addr: int, target_addr: int, link: bool) -> bytes:
    imm = target_addr - (pc_addr + 4)
    assert -(1 << 24) <= imm < (1 << 24) and (imm & 1) == 0
    s = (imm >> 24) & 1
    i1 = (imm >> 23) & 1
    i2 = (imm >> 22) & 1
    j1 = (~(i1 ^ s)) & 1
    j2 = (~(i2 ^ s)) & 1
    imm10 = (imm >> 12) & 0x3FF
    imm11 = (imm >> 1) & 0x7FF
    h1 = 0xF000 | (s << 10) | imm10
    h2 = (0xD000 if link else 0x9000) | (j1 << 13) | (j2 << 11) | imm11
    return struct.pack("<HH", h1, h2)


def build_patch_bytes(stock: bytes) -> tuple[bytes, dict[str, int]]:
    asm = ThumbAsm(CAVE_ADDR)

    # 1. boot_init: zero direct_ttl_ms & direct_flags before calling stock SystemInit (0x0800cef5)
    asm.label("boot_init")
    asm.push(0, lr=True)
    asm.movs(0, 0)
    asm.ldr_lit(1, "lit_sram_ttl")
    asm.str_imm(0, 1, 0)
    asm.str_imm(0, 1, 4)
    asm.ldr_lit(0, "lit_sysinit")
    asm.blx(0)
    asm.pop(0, pc=True)

    # 2. tick_hook: decrement direct_ttl_ms every 1ms, then run stock tick increment
    asm.label("tick_hook")
    asm.push(1 << 1)
    asm.ldr_lit(0, "lit_sram_ttl")
    asm.ldr_imm(1, 0, 0)
    asm.cmp_imm(1, 0)
    asm.beq("tick_done")
    asm.subs_imm(1, 1)
    asm.str_imm(1, 0, 0)
    asm.label("tick_done")
    asm.pop(1 << 1)
    asm.ldr_imm(0, 4, 0x2C)
    asm.adds_imm(0, 1)
    asm.b_abs(0x0800CE3C)

    # 3. cadence_hook: when direct_ttl_ms > 0, force 4ms LED refresh cadence (r0 = 4)
    asm.label("cadence_hook")
    asm.ldr_lit(3, "lit_sram_ttl")
    asm.ldr_imm(5, 3, 0)
    asm.cmp_imm(5, 0)
    asm.beq("cadence_stock")
    asm.movs(0, 4)
    asm.label("cadence_stock")
    asm.ldr_lit(3, "lit_cadence_cnt")
    asm.ldr_imm(5, 3, 0)
    asm.b_abs(0x0800949C)

    # 4. effect_hook: skip stock EffectDispatcher while direct_ttl_ms > 0
    asm.label("effect_hook")
    asm.ldr_lit(0, "lit_sram_ttl")
    asm.ldr_imm(0, 0, 0)
    asm.cmp_imm(0, 0)
    asm.beq("effect_stock")
    asm.bx(14)  # return without overwriting RGB_FRAME
    asm.label("effect_stock")
    asm.b_abs(0x08008F9C)

    # 5. brightness_hook: apply requested direct brightness (1..4) or safe stock clamp
    asm.label("brightness_hook")
    asm.mov(10, 7)
    asm.ldrb_reg(6, 0, 6)
    asm.ldr_lit(0, "lit_sram_ttl")
    asm.ldr_imm(3, 0, 0)
    asm.cmp_imm(3, 0)
    asm.beq("bright_done")
    asm.ldr_imm(3, 0, 4)  # direct_flags
    asm.movs(0, 7)
    asm.ands(3, 0)
    asm.beq("bright_clamp")
    asm.cmp_imm(3, 4)
    asm.bls("bright_set")
    asm.movs(3, 4)
    asm.label("bright_set")
    asm.mov(6, 3)
    asm.b_abs(0x080094C8)
    asm.label("bright_clamp")
    asm.cmp_imm(6, 4)
    asm.bls("bright_done")
    asm.movs(6, 4)
    asm.label("bright_done")
    asm.b_abs(0x080094C8)

    # 6. hid_hook: handle opcodes 0x21 (RAM RGB565 frame) & 0x22 (exit direct), fallback 0x30/done
    asm.label("hid_hook")
    asm.cmp_imm(2, 0x21)
    asm.beq("hid_direct_frame")
    asm.cmp_imm(2, 0x22)
    asm.beq("hid_direct_exit")
    asm.cmp_imm(2, 0x30)
    asm.bne("hid_exit")
    asm.b_abs(0x08009B24)

    asm.label("hid_direct_exit")
    asm.ldr_lit(0, "lit_sram_ttl")
    asm.movs(1, 0)
    asm.str_imm(1, 0, 0)
    asm.label("hid_exit")
    asm.b_abs(0x08009B2A)

    asm.label("hid_direct_frame")
    asm.ldr_lit(0, "lit_hid_flags")
    asm.ldrb_imm(1, 0, 0)
    asm.ldr_lit(0, "lit_sram_ttl")
    asm.movw(2, 1500)  # 1.5s watchdog
    asm.str_imm(2, 0, 0)
    asm.str_imm(1, 0, 4)
    asm.ldr_lit(0, "lit_rgb_r")
    asm.mov(1, 11)  # r11 = 0x20000794 (buf[7])
    asm.movs(2, 96)
    asm.label("px_loop")
    asm.ldrh_imm(3, 1, 0)
    asm.adds_imm(1, 2)
    # R = (px >> 11) & 0x1F -> (R << 3) | (R >> 2)
    asm.lsrs(4, 3, 11)
    asm.lsls(5, 4, 3)
    asm.lsrs(4, 4, 2)
    asm.orrs(4, 5)
    asm.strb_imm(4, 0, 0)
    # G = (px >> 5) & 0x3F -> (G << 2) | (G >> 4)
    asm.lsls(4, 3, 21)
    asm.lsrs(4, 4, 26)
    asm.lsls(5, 4, 2)
    asm.lsrs(4, 4, 4)
    asm.orrs(4, 5)
    asm.strb_w(4, 0, 0x60)
    # B = px & 0x1F -> (B << 3) | (B >> 2)
    asm.lsls(4, 3, 27)
    asm.lsrs(4, 4, 27)
    asm.lsls(5, 4, 3)
    asm.lsrs(4, 4, 2)
    asm.orrs(4, 5)
    asm.strb_w(4, 0, 0xC0)
    asm.adds_imm(0, 1)
    asm.subs_imm(2, 1)
    asm.bne("px_loop")
    asm.b_abs(0x08009B2A)

    # Literal pool (4-byte aligned)
    asm.align4()
    asm.label("lit_sram_ttl")
    asm.u32(SRAM_DIRECT_TTL)
    asm.label("lit_sysinit")
    asm.u32(0x0800CEF5)
    asm.label("lit_cadence_cnt")
    asm.u32(0x2000009C)
    asm.label("lit_hid_flags")
    asm.u32(0x2000078E)
    asm.label("lit_rgb_r")
    asm.u32(0x20000A94)

    cave_bytes = asm.resolve()
    assert CAVE_ADDR + len(cave_bytes) <= CAVE_END, (
        f"Patch cave overflow: {len(cave_bytes)} > {CAVE_END - CAVE_ADDR}"
    )

    out = bytearray(stock)
    # Place cave code
    cave_off = CAVE_ADDR - IMAGE_BASE
    out[cave_off : cave_off + len(cave_bytes)] = cave_bytes

    # Install hooks
    hooks = {
        0x080071EC: encode_branch32(0x080071EC, asm.labels["boot_init"], link=True),
        0x0800CE38: encode_branch32(0x0800CE38, asm.labels["tick_hook"], link=False),
        0x08009498: encode_branch32(0x08009498, asm.labels["cadence_hook"], link=False),
        0x080094AC: encode_branch32(0x080094AC, asm.labels["effect_hook"], link=True),
        0x080094C4: encode_branch32(0x080094C4, asm.labels["brightness_hook"], link=False),
        0x08009B20: encode_branch32(0x08009B20, asm.labels["hid_hook"], link=False),
        0x0800905A: encode_branch32(0x0800905A, 0x08008F24, link=False),
    }
    for addr, patch in hooks.items():
        off = addr - IMAGE_BASE
        out[off : off + len(patch)] = patch

    meta = {k: v for k, v in asm.labels.items() if not k.startswith("lit_")}
    meta["cave_used_bytes"] = len(cave_bytes)
    meta["cave_capacity_bytes"] = CAVE_END - CAVE_ADDR
    return bytes(out), meta


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    stock_path = root / "backup" / "DPKB_ONIONITE_87_ANSI_V28_stock.bin"
    out_path = root / "firmware" / "onionite_v28_ram_direct.bin"
    stock = stock_path.read_bytes()
    assert len(stock) == STOCK_SIZE
    assert hashlib.sha256(stock).hexdigest() == STOCK_SHA256

    patched, meta = build_patch_bytes(stock)
    assert len(patched) == STOCK_SIZE
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(patched)
    print(f"Built {out_path} ({len(patched)} bytes, SHA-256 {hashlib.sha256(patched).hexdigest()})")
    print(f"Cave usage: {meta['cave_used_bytes']}/{meta['cave_capacity_bytes']} bytes")
    for k, v in meta.items():
        if not k.startswith("cave_"):
            print(f"  {k}: 0x{v:08x}")


if __name__ == "__main__":
    main()
