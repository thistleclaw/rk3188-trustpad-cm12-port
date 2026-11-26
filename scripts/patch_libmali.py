#!/usr/bin/env python3
"""Patch stock TrustPad libMali.so for the Android 5.1 graphics stack."""

import argparse
import struct
from pathlib import Path
import capstone


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Cap Mali max_allowed_dequeued_buffers at 2 to match AOSP 5.1 BufferQueueProducer."
    )
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--queue-wait", action="store_true",
                        help="Wait for GPU completion before queueing a native buffer.")
    args = parser.parse_args()

    data = bytearray(args.input.read_bytes())
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_ARM)

    insns = list(md.disasm(data[0x0E038:0x0E040], 0x0E038))
    assert insns and insns[0].mnemonic == "rsb", f"Unexpected at 0x0e038: {insns}"
    assert data[0x0E038:0x0E03C] == b"\x03\x90\x69\xe0", data[0x0E038:0x0E03C].hex()

    # Replace 'rsb r9, r9, r3' (which yields 3 for 4-buffer app windows and triggers -38 INVALID_OPERATION)
    # with 'mov r9, #2' so both 3-buffer FB and 4-buffer app windows stay within minUndequeued=1.
    struct.pack_into("<I", data, 0x0E038, 0xE3A09002)

    if args.queue_wait:
        # Change the immediate queue path's fence wait from a poll to an
        # infinite wait. On success it queues without allocating a new fence.
        offset = 0x0F020
        if data[offset:offset + 4] != bytes.fromhex("0010a0e3"):
            parser.error("Unexpected fence wait instruction in input libMali.so")
        struct.pack_into("<I", data, offset, 0xE3E01000)

    args.output.write_bytes(data)
    print(f"Patched libMali written to {args.output} ({len(data)} bytes)")


if __name__ == "__main__":
    main()
