#!/usr/bin/env python3
"""Patch only the cmdline field of an Android boot.img, keeping kernel and ramdisk bytes intact."""

import argparse
import hashlib
import struct
from pathlib import Path


def pad_to_page(data: bytes, page_size: int) -> bytes:
    rem = len(data) % page_size
    return data if rem == 0 else data + b"\x00" * (page_size - rem)


def main() -> None:
    parser = argparse.ArgumentParser(description="Update boot.img cmdline without touching ramdisk gzip bytes.")
    parser.add_argument("input", type=Path, help="Input stock boot.img")
    parser.add_argument("output", type=Path, help="Output patched boot.img")
    parser.add_argument("--cmdline", required=True, help="New cmdline string (max 511 bytes)")
    parser.add_argument(
        "--recompute-id",
        action="store_true",
        help="Recompute standard AOSP SHA-1 id field (default keeps original idhash)",
    )
    args = parser.parse_args()

    cmdline_bytes = args.cmdline.encode("ascii")
    if len(cmdline_bytes) >= 512:
        raise ValueError(f"cmdline too long ({len(cmdline_bytes)} >= 512)")

    raw = args.input.read_bytes()
    if raw[:8] != b"ANDROID!":
        raise ValueError("Input file does not start with ANDROID! magic")

    k_size, k_addr, r_size, r_addr, s_size, s_addr, tags_addr, page_size = struct.unpack_from("<8I", raw, 8)
    os_ver = struct.unpack_from("<I", raw, 44)[0]
    name_bytes = raw[48:64]
    orig_id = raw[576:608]

    def pages(sz: int) -> int:
        return (sz + page_size - 1) // page_size if sz > 0 else 0

    k_off = page_size
    r_off = k_off + pages(k_size) * page_size
    s_off = r_off + pages(r_size) * page_size

    kernel_blob = raw[k_off : k_off + k_size]
    ramdisk_blob = raw[r_off : r_off + r_size]
    second_blob = raw[s_off : s_off + s_size] if s_size > 0 else b""

    header = bytearray(page_size)
    header[0:8] = b"ANDROID!"
    struct.pack_into("<8I", header, 8, k_size, k_addr, r_size, r_addr, s_size, s_addr, tags_addr, page_size)
    struct.pack_into("<I", header, 44, os_ver)
    header[48:64] = name_bytes
    header[64 : 64 + len(cmdline_bytes)] = cmdline_bytes

    if args.recompute_id:
        h = hashlib.sha1()
        h.update(kernel_blob)
        h.update(struct.pack("<I", k_size))
        h.update(ramdisk_blob)
        h.update(struct.pack("<I", r_size))
        h.update(second_blob)
        h.update(struct.pack("<I", s_size))
        header[576:596] = h.digest()
    else:
        header[576:608] = orig_id

    out = bytes(header) + pad_to_page(kernel_blob, page_size) + pad_to_page(ramdisk_blob, page_size)
    if second_blob:
        out += pad_to_page(second_blob, page_size)
    # Pad to original raw length if input was a full partition dump
    if len(out) < len(raw):
        out += b"\x00" * (len(raw) - len(out))

    args.output.write_bytes(out)
    print(f"Wrote {args.output} ({len(out)} bytes), cmdline={args.cmdline!r}, recompute_id={args.recompute_id}")


if __name__ == "__main__":
    main()
