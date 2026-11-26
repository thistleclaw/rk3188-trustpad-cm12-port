#!/usr/bin/env python3
"""Patch libsurfaceflinger.so to return 0 instead of calling NULL hwc->blank() at 0x25620."""

import argparse
import struct
from pathlib import Path
import capstone


def main() -> None:
    parser = argparse.ArgumentParser(description="Patch NULL hwc->blank() call in libsurfaceflinger.so.")
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    data = bytearray(args.input.read_bytes())
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)
    insns = list(md.disasm(bytes(data[0x2561E:0x25624]), 0x2561E))
    got = [f"{i.mnemonic} {i.op_str}".strip() for i in insns]
    print("Verify 0x2561e:", got)
    if struct.unpack_from("<H", data, 0x25620)[0] != 0x6CC3:
        raise RuntimeError("Unexpected instruction at 0x25620 (expected ldr r3, [r0, #0x4c])")

    # Replace ldr r3, [r0, #0x4c] with b #0x25634 (movs r0, #0; pop {r4, r5, r6, pc})
    struct.pack_into("<H", data, 0x25620, 0xE008)
    args.output.write_bytes(data)
    print(f"Wrote {args.output} ({len(data)} bytes)")


if __name__ == "__main__":
    main()
