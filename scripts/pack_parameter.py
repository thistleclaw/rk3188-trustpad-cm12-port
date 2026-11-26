#!/usr/bin/env python3
"""Pack a Rockchip PARM binary block (with exact RK CRC32) from a parameter text file."""

import argparse
import struct
from pathlib import Path


def rk_crc32(data: bytes) -> int:
    # Polynomial 0x04C10DB7, MSB-first, init 0, xorout 0 (matches Rockchip rkdeveloptool CRC_32)
    crc = 0
    for b in data:
        crc ^= (b << 24) & 0xFFFFFFFF
        for _ in range(8):
            if crc & 0x80000000:
                crc = ((crc << 1) ^ 0x04C10DB7) & 0xFFFFFFFF
            else:
                crc = (crc << 1) & 0xFFFFFFFF
    return crc


def main() -> None:
    parser = argparse.ArgumentParser(description="Pack Rockchip parameter text into PARM binary sector(s).")
    parser.add_argument("input", type=Path, help="Input parameter text file (CRLF)")
    parser.add_argument("output", type=Path, help="Output binary PARM file (512-byte aligned)")
    args = parser.parse_args()

    body = args.input.read_bytes()
    crc = rk_crc32(body)
    raw = b"PARM" + struct.pack("<I", len(body)) + body + struct.pack("<I", crc)
    rem = len(raw) % 512
    if rem:
        raw += b"\x00" * (512 - rem)

    args.output.write_bytes(raw)
    print(f"Packed {args.output}: body={len(body)} bytes, crc=0x{crc:08x}, total={len(raw)} bytes")


if __name__ == "__main__":
    main()
