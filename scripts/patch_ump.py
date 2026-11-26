#!/usr/bin/env python3
"""Patch ump.ko.3.0.36+ inode->i_rdev offset (0x74 -> 0x78 for CONFIG_SECURITY=y)."""

import argparse
from pathlib import Path
import capstone
import keystone
from elftools.elf.elffile import ELFFile


INSN_VADDR = 0x1AD8


def main() -> None:
    parser = argparse.ArgumentParser(description="Patch ump.ko.3.0.36+ i_rdev offset from 0x74 to 0x78.")
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--offset", type=lambda x: int(x, 0), default=0x78, help="Target i_rdev offset (default 0x78)")
    args = parser.parse_args()

    raw = bytearray(args.input.read_bytes())
    if b"ump_kernel_linux.c" not in raw:
        raise RuntimeError("Input file does not contain 'ump_kernel_linux.c' (wrong .ko file?)")

    with args.input.open("rb") as f:
        elf = ELFFile(f)
        text = elf.get_section_by_name(".text")
        if text is None:
            raise RuntimeError("Missing .text section")
        foff = text["sh_offset"] + (INSN_VADDR - text["sh_addr"])

    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_ARM)
    insns = list(md.disasm(bytes(raw[foff : foff + 4]), INSN_VADDR))
    if not insns:
        raise RuntimeError(f"Failed to disassemble ARM instruction at vaddr 0x{INSN_VADDR:x} (file 0x{foff:x})")
    orig_str = f"{insns[0].mnemonic} {insns[0].op_str}".strip()
    print(f"Original at 0x{INSN_VADDR:x} (file 0x{foff:x}): {orig_str}")
    if "r3, [r0, #0x74]" not in orig_str:
        raise RuntimeError(f"Unexpected instruction: {orig_str!r}")

    ks = keystone.Ks(keystone.KS_ARCH_ARM, keystone.KS_MODE_ARM)
    enc, _ = ks.asm(f"ldr r3, [r0, #{args.offset}]", INSN_VADDR)
    raw[foff : foff + 4] = bytes(enc)

    insns_new = list(md.disasm(bytes(raw[foff : foff + 4]), INSN_VADDR))
    print(f"Patched  at 0x{INSN_VADDR:x} (file 0x{foff:x}): {insns_new[0].mnemonic} {insns_new[0].op_str}")

    args.output.write_bytes(raw)
    print(f"Wrote {args.output} ({len(raw)} bytes)")


if __name__ == "__main__":
    main()
