#!/usr/bin/env python3
"""Генератор крошечных статических ARM EABI бинарников для работы с PMIC RT5025 (/dev/i2c-1, 0x35):
- i2c_dump: читает и выводит в stdout первые 16 регистров (0x00..0x0f) RT5025
- rt5025_chg_fix: демон (fork + setsid, цикл 100 мс), который снимает программные
  лимиты зарядки в регистрах RT5025 (reg[0x04]=0x7f, reg[0x05]=0x00)
"""
import argparse
import os
import struct
from pathlib import Path


def make_elf(code: bytes) -> bytes:
    entry = 0x10054
    filesz = 0x54 + len(code)
    ehdr = struct.pack(
        "<16sHHIIIIIHHHHHH",
        b"\x7fELF\x01\x01\x01\x00" + b"\x00" * 8,
        2, 40, 1, entry, 52, 0, 0x05000002, 52, 32, 1, 0, 0, 0,
    )
    phdr = struct.pack("<IIIIIIII", 1, 0, 0x10000, 0x10000, filesz, filesz, 5, 0x1000)
    return ehdr + phdr + code


def build_i2c_dump() -> bytes:
    code = bytearray()
    def emit(w): code.extend(struct.pack("<I", w))

    str_off = 0x90
    emit(0xe28f0000 | (str_off - 8))  # add r0, pc, ...
    emit(0xe3a01002)  # O_RDWR
    emit(0xe3a02000)
    emit(0xe3a07005)  # sys_open
    emit(0xef000000)
    emit(0xe1a04000)  # r4 = fd
    emit(0xe1a00004)
    emit(0xe3001706)  # I2C_SLAVE_FORCE
    emit(0xe3a02035)  # 0x35 (RT5025)
    emit(0xe3a07036)  # sys_ioctl
    emit(0xef000000)
    emit(0xe3a05000)  # reg = 0
    emit(0xe24dd020)  # sub sp, sp, #32
    # loop @ 0x34:
    emit(0xe5cd5000)
    emit(0xe1a00004)
    emit(0xe1a0100d)
    emit(0xe3a02001)
    emit(0xe3a07004)  # sys_write
    emit(0xef000000)
    emit(0xe1a00004)
    emit(0xe28d1010)
    emit(0xe0811005)
    emit(0xe3a02001)
    emit(0xe3a07003)  # sys_read
    emit(0xef000000)
    emit(0xe2855001)
    emit(0xe3550010)
    emit(0xba000000 | ((-16) & 0xffffff))
    emit(0xe3a00001)
    emit(0xe28d1010)
    emit(0xe3a02010)
    emit(0xe3a07004)  # sys_write(stdout, buf, 16)
    emit(0xef000000)
    emit(0xe3a00000)
    emit(0xe3a07001)  # sys_exit
    emit(0xef000000)
    code.extend(b"/dev/i2c-1\x00\x00")
    return make_elf(bytes(code))


def build_rt5025_chg_fix() -> bytes:
    code = bytearray()
    labels = {}
    fixups = []

    def emit(w): code.extend(struct.pack("<I", w))
    def label(name): labels[name] = len(code)
    def b_cond(cond_bits, target):
        fixups.append((len(code), cond_bits, target))
        emit(0)

    # fork()
    emit(0xe3a07002); emit(0xef000000); emit(0xe3500000)
    b_cond(0x0a000000, "child")
    emit(0xe3a00000); emit(0xe3a07001); emit(0xef000000)

    label("child")
    emit(0xe3a07042); emit(0xef000000)  # setsid
    for fd in (0, 1, 2):
        emit(0xe3a00000 | fd); emit(0xe3a07006); emit(0xef000000)

    fixups.append((len(code), "ADR_STR", "dev_str"))
    emit(0xe28f0000); emit(0xe3a01002); emit(0xe3a02000); emit(0xe3a07005); emit(0xef000000)
    emit(0xe1a04000)  # r4 = fd

    emit(0xe1a00004); emit(0xe3001706); emit(0xe3a02035); emit(0xe3a07036); emit(0xef000000)

    # timespec(0s, 100ms)
    emit(0xe24dd010)
    emit(0xe3a00000); emit(0xe58d0008)
    emit(0xe30e0100); emit(0xe34005f5); emit(0xe58d000c)

    label("loop")
    # Check reg 0x04 -> set 0x7f if charging enabled (bit0=1) and != 0x7f
    emit(0xe3a00004); emit(0xe5cd0000)
    emit(0xe1a00004); emit(0xe1a0100d); emit(0xe3a02001); emit(0xe3a07004); emit(0xef000000)
    emit(0xe1a00004); emit(0xe28d1004); emit(0xe3a02001); emit(0xe3a07003); emit(0xef000000)

    emit(0xe5dd0004)
    emit(0xe350007f)
    b_cond(0x0a000000, "check_05")
    emit(0xe3100001)
    b_cond(0x0a000000, "check_05")

    emit(0xe3a00004); emit(0xe5cd0000)
    emit(0xe3a0007f); emit(0xe5cd0001)
    emit(0xe1a00004); emit(0xe1a0100d); emit(0xe3a02002); emit(0xe3a07004); emit(0xef000000)

    label("check_05")
    # Check reg 0x05 -> set 0x00 (lowest VBUS DPM threshold)
    emit(0xe3a00005); emit(0xe5cd0000)
    emit(0xe1a00004); emit(0xe1a0100d); emit(0xe3a02001); emit(0xe3a07004); emit(0xef000000)
    emit(0xe1a00004); emit(0xe28d1004); emit(0xe3a02001); emit(0xe3a07003); emit(0xef000000)

    emit(0xe5dd0004)
    emit(0xe3500000)
    b_cond(0x0a000000, "sleep")

    emit(0xe3a00005); emit(0xe5cd0000)
    emit(0xe3a00000); emit(0xe5cd0001)
    emit(0xe1a00004); emit(0xe1a0100d); emit(0xe3a02002); emit(0xe3a07004); emit(0xef000000)

    label("sleep")
    emit(0xe28d0008); emit(0xe3a01000); emit(0xe3a070a2); emit(0xef000000)
    b_cond(0xea000000, "loop")

    label("dev_str")
    code.extend(b"/dev/i2c-1\x00\x00")

    for off, kind, target in fixups:
        tgt = labels[target]
        if kind == "ADR_STR":
            delta = tgt - (off + 8)
            struct.pack_into("<I", code, off, 0xe28f0000 | delta)
        else:
            delta_w = ((tgt - (off + 8)) >> 2) & 0xffffff
            struct.pack_into("<I", code, off, kind | delta_w)

    return make_elf(bytes(code))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", type=Path, default=Path("work"))
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for name, data in [("i2c_dump", build_i2c_dump()), ("rt5025_chg_fix", build_rt5025_chg_fix())]:
        p = args.out_dir / name
        p.write_bytes(data)
        os.chmod(p, 0o755)
        print(f"Wrote {p} ({len(data)} bytes)")


if __name__ == "__main__":
    main()
