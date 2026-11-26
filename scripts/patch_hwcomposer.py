#!/usr/bin/env python3
"""Apply verified Thumb binary patches to donor hwcomposer.rk30board.so."""

import argparse
import struct
from pathlib import Path
import capstone


def thumb_b16(addr: int, target: int) -> int:
    pc = addr + 4
    off = target - pc
    if off % 2 != 0:
        raise ValueError(f"Unaligned branch offset: {off}")
    imm11 = (off >> 1) & 0x7FF
    if not (-1024 <= (off >> 1) <= 1023):
        raise ValueError(f"Branch out of 16-bit Thumb range: {off}")
    return 0xE000 | imm11


def disasm_one(buf: bytes, addr: int) -> str:
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    insns = list(md.disasm(buf[addr : addr + 8], addr))
    if not insns:
        return "<invalid>"
    return f"{insns[0].mnemonic} {insns[0].op_str}".strip()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Patch donor hwcomposer.rk30board.so (extension check + Rockchip +16B HWC vtable shift)."
    )
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    data = bytearray(args.input.read_bytes())

    # Verify expected Thumb instructions before patching
    checks = [
        (0x2FC2, "cbnz"),
        (0x2FD0, "cbnz"),
        (0x3184, "str"),   # getDisplayConfigs -> [r4, #0x6c] -> [r4, #0x5c]
        (0x3192, "str"),   # registerProcs     -> [r4, #0x64] -> [r4, #0x54]
        (0x3196, "str"),   # dump              -> [r4, #0x68] -> [r4, #0x58]
        (0x319A, "str"),   # query             -> [r4, #0x60] -> [r4, #0x50]
        (0x319C, "str"),   # query_impl / alt  -> [r4, #0x60..0x64] -> [r4, #0x50..0x54]
        (0x319E, "str"),
        (0x31B0, "str"),   # getDisplayAttributes -> [r4, #0x70] -> [r4, #0x60]
        (0x31B6, "str"),   # extra Rockchip fields clobbering HWC slots -> NOP
        (0x31BE, "str"),
        (0x31C2, "str"),
    ]
    for addr, expected_mnem in checks:
        got = disasm_one(data, addr)
        print(f"Verify 0x{addr:x}: {got}")
        if not got.startswith(expected_mnem):
            raise RuntimeError(f"Unexpected instruction at 0x{addr:x}: got {got!r}, expected {expected_mnem!r}")

    # Patch 1: force branches bypassing 'Extension Not Found for hwcomposer'
    struct.pack_into("<H", data, 0x2FC2, thumb_b16(0x2FC2, 0x2FD0))
    struct.pack_into("<H", data, 0x2FD0, thumb_b16(0x2FD0, 0x2FE6))

    # Patch 2: remap Rockchip +16B HWC vtable offsets in hwc_device_open to AOSP HWC 1.3 layout
    # Shift immediate [r4, #off] stores down by 0x10 (4 Thumb imm5 words -> decrement encoded word+1 byte)
    vtable_imm_patches = {
        0x3185: 0x65,  # 0x66 -> 0x65 (str r6, [r4, #0x5c])
        0x3193: 0x64,  # 0x65 -> 0x64 (str r5, [r4, #0x50..0x54])
        0x3197: 0x65,  # 0x66 -> 0x65 (str r7, [r4, #0x58])
        0x319B: 0x64,  # 0x65 -> 0x64 (str r2, [r4, #0x50])
        0x319D: 0x65,  # 0x66 -> 0x65
        0x319F: 0x65,  # 0x66 -> 0x65
        0x31B1: 0x66,  # 0x67 -> 0x66 (str r7, [r4, #0x60])
    }
    for byte_off, new_val in vtable_imm_patches.items():
        data[byte_off] = new_val

    # NOP extra Rockchip-specific stores that clobber neighboring fields
    for nop_off in (0x31B6, 0x31BE, 0x31C2):
        struct.pack_into("<H", data, nop_off, 0xBF00)

    args.output.write_bytes(data)
    print(f"Patched hwcomposer written to {args.output} ({len(data)} bytes)")


if __name__ == "__main__":
    main()
