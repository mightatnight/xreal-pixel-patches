#!/usr/bin/env python3
"""8051 execution and integrity tests for early-hdcp and legacy off (nohdcp) modes."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "nyan-real-firmware-kit" / "xreal"))
sys.path.insert(0, str(ROOT / "patches"))

from air2 import build_dp as kit  # noqa: E402
import build_dp                   # noqa: E402


class Mini8051:
    """Minimal exact 8051 interpreter for the instruction subset used by early_hdcp.asm."""

    def __init__(self, code: bytes):
        self.code = code
        self.xdata = bytearray(0x10000)
        self.iram = bytearray(0x100)
        self.a = 0
        self.dptr = 0
        self.r = [0] * 8
        self.c = 0
        self.sp = []
        self.pc = 0

    @staticmethod
    def s8(b: int) -> int:
        return b - 256 if b >= 128 else b

    def call(self, addr: int, max_steps: int = 500) -> None:
        self.sp = [0xFFFF]
        self.pc = addr
        for _ in range(max_steps):
            if self.pc == 0xFFFF:
                return
            op = self.code[self.pc]
            if op == 0x02:  # LJMP a16
                self.pc = (self.code[self.pc + 1] << 8) | self.code[self.pc + 2]
            elif 0x08 <= op <= 0x0F:  # INC Rn
                idx = op - 0x08
                self.r[idx] = (self.r[idx] + 1) & 0xFF
                self.pc += 1
            elif op == 0x22:  # RET
                self.pc = self.sp.pop()
            elif op == 0x60:  # JZ rel
                rel = self.s8(self.code[self.pc + 1])
                self.pc = (self.pc + 2 + rel) if self.a == 0 else (self.pc + 2)
            elif op == 0x70:  # JNZ rel
                rel = self.s8(self.code[self.pc + 1])
                self.pc = (self.pc + 2 + rel) if self.a != 0 else (self.pc + 2)
            elif 0x78 <= op <= 0x7F:  # MOV Rn, #imm
                self.r[op - 0x78] = self.code[self.pc + 1]
                self.pc += 2
            elif op == 0x90:  # MOV DPTR, #imm16
                self.dptr = (self.code[self.pc + 1] << 8) | self.code[self.pc + 2]
                self.pc += 3
            elif op == 0xB4:  # CJNE A, #imm, rel
                imm, rel = self.code[self.pc + 1], self.s8(self.code[self.pc + 2])
                self.c = 1 if self.a < imm else 0
                self.pc = (self.pc + 3 + rel) if self.a != imm else (self.pc + 3)
            elif 0xD8 <= op <= 0xDF:  # DJNZ Rn, rel
                idx = op - 0xD8
                rel = self.s8(self.code[self.pc + 1])
                self.r[idx] = (self.r[idx] - 1) & 0xFF
                self.pc = (self.pc + 2 + rel) if self.r[idx] != 0 else (self.pc + 2)
            elif op == 0xE0:  # MOVX A, @DPTR
                self.a = self.xdata[self.dptr]
                self.pc += 1
            elif op == 0xE4:  # CLR A
                self.a = 0
                self.pc += 1
            elif op in (0xE6, 0xE7):  # MOV A, @Ri
                self.a = self.iram[self.r[op - 0xE6]]
                self.pc += 1
            elif op == 0xF0:  # MOVX @DPTR, A
                self.xdata[self.dptr] = self.a
                self.pc += 1
            elif op in (0xF6, 0xF7):  # MOV @Ri, A
                self.iram[self.r[op - 0xF6]] = self.a
                self.pc += 1
            elif 0xF8 <= op <= 0xFF:  # MOV Rn, A
                self.r[op - 0xF8] = self.a
                self.pc += 1
            else:
                raise AssertionError(f"unsupported opcode 0x{op:02X} at 0x{self.pc:04X}")
        raise AssertionError("max_steps exceeded")


def test_base(base_name: str, src: bytes) -> None:
    expected = build_dp.INPUT_SPECS[build_dp.sha(src)][1]

    # 1. Verify legacy off (nohdcp) build + pinned hash
    off_img = build_dp.build(src, "off")
    build_dp.verify(src, off_img, "off")
    assert build_dp.sha(off_img) == expected["off"]

    # 2. Verify early-hdcp build + pinned hash + 8051 execution
    img = build_dp.build(src, "early-hdcp")
    build_dp.verify(src, img, "early-hdcp")
    assert build_dp.sha(img) == expected["early-hdcp"]

    code = img[build_dp.HDR:]
    # Stock 0x3512 (LCALL 0x91FD) and 0x385E (LCALL 0x9E8B) must stay untouched
    assert code[0x3512:0x3515] == bytes([0x12, 0x91, 0xFD])
    assert code[0x385E:0x3861] == bytes([0x12, 0x9E, 0x8B])
    # Link state 7 wait shortened from 0x03E8 (1000 ms) to 0x00C8 (200 ms)
    assert code[0x37D0:0x37D8] == bytes.fromhex("64007004a3e064c8")

    vm = Mini8051(code)

    # During bring-up (E0:90 != 0x0B or 0666 == 0): 0x6xxxx reads are zeroed, 06F0 cleared
    for st, live in ((0x04, 0), (0x07, 0), (0x08, 0), (0x09, 0), (0x0B, 0)):
        vm.xdata[0xE090] = st
        vm.xdata[0x0666] = live
        vm.xdata[0x06F0] = 1
        vm.iram[0x38], vm.iram[0x39], vm.iram[0x3A], vm.iram[0x29] = 0x06, 0x92, 0x1D, 3
        vm.iram[0x4B:0x4F] = bytes([0x02, 0x00, 0x01, 0xAA])
        vm.call(0x5720)
        assert vm.xdata[0x06F0] == 0
        assert vm.iram[0x4B:0x4F] == bytes([0x00, 0x00, 0x00, 0xAA])

    # Non-HDCP DPCD reads (e.g. 0x00201) stay untouched even during bring-up
    vm.xdata[0xE090] = 0x07
    vm.xdata[0x0666] = 0
    vm.xdata[0x06F0] = 1
    vm.iram[0x38], vm.iram[0x39], vm.iram[0x3A], vm.iram[0x29] = 0x00, 0x02, 0x01, 1
    vm.iram[0x4B] = 0x04
    vm.call(0x5720)
    assert vm.xdata[0x06F0] == 1
    assert vm.iram[0x4B] == 0x04

    # Once video is live (E0:90 == 0x0B, 0666 != 0): RxCaps and Bcaps pass untouched
    vm.xdata[0xE090] = 0x0B
    vm.xdata[0x0666] = 1
    for hi, lo, n, vals in ((0x92, 0x1D, 3, [0x02, 0x00, 0x01]), (0x80, 0x28, 1, [0x01])):
        vm.xdata[0x06F0] = 1
        vm.iram[0x38], vm.iram[0x39], vm.iram[0x3A], vm.iram[0x29] = 0x06, hi, lo, n
        vm.iram[0x4B:0x4B + n] = bytes(vals)
        vm.call(0x5720)
        assert vm.xdata[0x06F0] == 0
        assert vm.iram[0x4B:0x4B + n] == bytes(vals)

    print(f"PASS: {base_name} (early-hdcp + off verified)")


def main() -> None:
    fw_path = ROOT / "nyan-real-firmware-kit" / "firmware" / "air2" / "1140"
    if not fw_path.exists():
        sys.exit(
            f"Missing stock firmware at {fw_path}.\n"
            "Supply official Air 2 DP image '1140' first (see README.md)."
        )
    stock = fw_path.read_bytes()
    nyan = kit.build(stock)
    test_base("official 1140", stock)
    test_base("nyan Air 2 DP", nyan)


if __name__ == "__main__":
    main()
