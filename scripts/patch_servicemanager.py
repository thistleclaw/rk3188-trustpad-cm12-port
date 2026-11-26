#!/usr/bin/env python3
"""Patch donor Android 5.1.1 servicemanager to run without /service_contexts in stock KitKat ramdisk."""

import argparse
from pathlib import Path
import capstone


def main() -> None:
    parser = argparse.ArgumentParser(description="Bypass /service_contexts check in donor servicemanager.")
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    data = bytearray(args.input.read_bytes())
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB)

    insns_18 = list(md.disasm(data[0x0A18:0x0A1C], 0x0A18))
    insns_20 = list(md.disasm(data[0x0A20:0x0A24], 0x0A20))
    assert insns_18 and insns_18[0].mnemonic == "blx", f"Unexpected at 0x0a18: {insns_18}"
    assert insns_20 and insns_20[0].mnemonic == "blx", f"Unexpected at 0x0a20: {insns_20}"

    # Replace is_selinux_enabled() and selinux_android_service_context_handle() calls with movs r0, #0; nop
    data[0x0A18:0x0A1C] = b"\x00\x20\x00\xbf"
    data[0x0A20:0x0A24] = b"\x00\x20\x00\xbf"

    args.output.write_bytes(data)
    print(f"Patched servicemanager written to {args.output} ({len(data)} bytes)")


if __name__ == "__main__":
    main()
