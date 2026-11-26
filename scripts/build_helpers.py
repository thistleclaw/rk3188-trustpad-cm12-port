#!/usr/bin/env python3
"""Generate tiny static ARM EABI socket-launcher ELF helpers for stock-ramdisk Variant A boot."""

import argparse
import struct
from pathlib import Path
from keystone import KS_ARCH_ARM, KS_MODE_ARM, Ks


def build_elf(code_asm: str, blobs: list[bytes], code_off: int, data_off: int, out_path: Path) -> None:
    base = 0x10000
    ehdr_sz = 52
    phdr_sz = 32
    assert code_off == ehdr_sz + phdr_sz
    code_vaddr = base + code_off

    ks = Ks(KS_ARCH_ARM, KS_MODE_ARM)
    enc, _ = ks.asm(code_asm, code_vaddr)
    code_bytes = bytes(enc)
    assert code_off + len(code_bytes) <= data_off, f"Code section overflow: {len(code_bytes)} > {data_off - code_off}"

    data_bytes = b"".join(blobs)
    total_sz = data_off + len(data_bytes)
    ehdr = struct.pack(
        "<16sHHIIIIIHHHHHH",
        b"\x7fELF\x01\x01\x01\x00" + b"\x00" * 8,
        2, 40, 1, code_vaddr, ehdr_sz, 0, 0x05000200,
        ehdr_sz, phdr_sz, 1, 0, 0, 0,
    )
    phdr = struct.pack("<IIIIIIII", 1, 0, base, base, total_sz, total_sz, 7, 0x1000)

    buf = bytearray(total_sz)
    buf[0:ehdr_sz] = ehdr
    buf[ehdr_sz : ehdr_sz + phdr_sz] = phdr
    buf[code_off : code_off + len(code_bytes)] = code_bytes
    buf[data_off : data_off + len(data_bytes)] = data_bytes
    out_path.write_bytes(buf)
    out_path.chmod(0o755)
    print(f"Wrote {out_path} ({len(buf)} bytes, code={len(code_bytes)}B)")


def make_sock_launcher(out_path: Path, bin_path: str, sockets: list[tuple[str, int, bool, int, int, int]]) -> None:
    """Create static launcher that binds /dev/socket/<name> on fds 3.. and execs bin_path.

    sockets entries: (name, sock_type, do_listen, mode, uid, gid)
    """
    base = 0x10000
    data_off = 0x500
    cur = base + data_off
    blobs: list[bytes] = []

    def add_blob(raw: bytes) -> int:
        nonlocal cur
        addr = cur
        blobs.append(raw)
        cur += len(raw)
        return addr

    sock_meta = []
    for name, stype, do_listen, mode, uid, gid in sockets:
        path = f"/dev/socket/{name}"
        sa = struct.pack("<H", 1) + path.encode() + b"\x00"
        ap = add_blob(path.encode() + b"\x00")
        asa = add_blob(sa)
        aenv = add_blob(f"ANDROID_SOCKET_{name}={3 + len(sock_meta)}\x00".encode())
        sock_meta.append((ap, asa, len(sa), stype, do_listen, mode, uid, gid, aenv))

    a_bin = add_blob(bin_path.encode() + b"\x00")
    a_path_env = add_blob(b"PATH=/system/bin:/sbin\x00")
    while cur % 4 != 0:
        blobs.append(b"\x00")
        cur += 1
    a_argv = add_blob(struct.pack("<II", a_bin, 0))
    env_ptrs = [m[8] for m in sock_meta] + [a_path_env, 0]
    a_envp = add_blob(struct.pack("<" + "I" * len(env_ptrs), *env_ptrs))

    lines = [f"mov r0, #{3 + i}\nmov r7, #6\nsvc #0" for i in range(len(sock_meta))]
    for ap, asa, salen, stype, do_listen, mode, uid, gid, _ in sock_meta:
        lines.append(f"""
        ldr r0, ={ap}
        mov r7, #10
        svc #0
        mov r0, #1
        mov r1, #{stype}
        mov r2, #0
        movw r7, #281
        svc #0
        mov r4, r0
        ldr r1, ={asa}
        mov r2, #{salen}
        movw r7, #282
        svc #0
        cmp r0, #0
        blt fail
        """)
        if do_listen:
            lines.append("""
            mov r0, r4
            mov r1, #16
            movw r7, #284
            svc #0
            """)
        lines.append(f"""
        ldr r0, ={ap}
        movw r1, #{mode}
        mov r7, #15
        svc #0
        """)
        if uid != 0 or gid != 0:
            lines.append(f"""
            ldr r0, ={ap}
            movw r1, #{uid}
            movw r2, #{gid}
            movw r7, #212
            svc #0
            """)

    lines.append(f"""
    ldr r0, ={a_bin}
    ldr r1, ={a_argv}
    ldr r2, ={a_envp}
    mov r7, #11
    svc #0
fail:
    neg r0, r0
    mov r7, #1
    svc #0
    """)
    build_elf("\n".join(lines), blobs, 52 + 32, data_off, out_path)


def make_netd_wrap(out_path: Path) -> None:
    """Create /system/bin/netd wrapper adding ANDROID_SOCKET_fwmarkd while preserving init sockets."""
    base = 0x10000
    data_off = 0x400
    cur = base + data_off
    blobs: list[bytes] = []

    def add_blob(raw: bytes) -> int:
        nonlocal cur
        addr = cur
        blobs.append(raw)
        cur += len(raw)
        return addr

    path = "/dev/socket/fwmarkd"
    sa = struct.pack("<H", 1) + path.encode() + b"\x00"
    a_p = add_blob(path.encode() + b"\x00")
    a_sa = add_blob(sa)
    a_env = add_blob(b"ANDROID_SOCKET_fwmarkd=9\x00")
    a_bin = add_blob(b"/system/bin/netd_real\x00")
    while cur % 4 != 0:
        blobs.append(b"\x00")
        cur += 1
    a_envbuf = cur
    blobs.append(b"\x00" * (256 * 4))

    asm = f"""
    mov r11, sp
    ldr r8, [r11]
    add r9, r11, #4
    add r0, r8, #1
    add r10, r9, r0, lsl #2

    ldr r4, ={a_envbuf}
    mov r5, r10
copy_env:
    ldr r0, [r5], #4
    cmp r0, #0
    beq done_env
    str r0, [r4], #4
    b copy_env
done_env:
    ldr r0, ={a_env}
    str r0, [r4], #4
    mov r0, #0
    str r0, [r4]

    mov r0, #9
    mov r7, #6
    svc #0

    ldr r0, ={a_p}
    mov r7, #10
    svc #0

    mov r0, #1
    mov r1, #1
    mov r2, #0
    movw r7, #281
    svc #0
    cmp r0, #0
    blt fail
    cmp r0, #9
    beq fd_ok
    mov r4, r0
    mov r1, #9
    mov r7, #63
    svc #0
    mov r0, r4
    mov r7, #6
    svc #0
fd_ok:
    mov r0, #9
    ldr r1, ={a_sa}
    mov r2, #{len(sa)}
    movw r7, #282
    svc #0
    cmp r0, #0
    blt fail

    mov r0, #9
    mov r1, #16
    movw r7, #284
    svc #0

    ldr r0, ={a_p}
    movw r1, #0660
    mov r7, #15
    svc #0

    ldr r0, ={a_p}
    mov r1, #0
    movw r2, #3003
    movw r7, #212
    svc #0

    ldr r0, ={a_bin}
    mov r1, r9
    ldr r2, ={a_envbuf}
    mov r7, #11
    svc #0

fail:
    neg r0, r0
    mov r7, #1
    svc #0
    """
    build_elf(asm, blobs, 52 + 32, data_off, out_path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate static ARM socket-launcher helpers.")
    parser.add_argument("out_dir", type=Path)
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    make_sock_launcher(
        args.out_dir / "logd_launch",
        "/system/bin/logd",
        [
            ("logd", 1, True, 0o666, 0, 0),
            ("logdr", 5, True, 0o666, 0, 0),
            ("logdw", 2, False, 0o222, 0, 0),
        ],
    )
    make_sock_launcher(
        args.out_dir / "lmkd_launch",
        "/system/bin/lmkd",
        [
            ("lmkd", 5, True, 0o660, 1000, 1000),
        ],
    )
    make_netd_wrap(args.out_dir / "netd_wrap")


if __name__ == "__main__":
    main()
