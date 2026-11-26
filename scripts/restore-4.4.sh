#!/usr/bin/env bash
set -Eeuo pipefail

STOCK="/home/th157leclaw/rk3188-port/stock_dump"
export STOCK
# Run the original restore script logic against the unpacked stock_dump directory
MISC_IMG="$STOCK/misc.img"
KERNEL_IMG="$STOCK/kernel.img"
BOOT_IMG="$STOCK/boot.img"
SYSTEM_IMG="$STOCK/system.img"

MISC_HASH='41c1055b33d0f8637c8ac19795dd6079c6167a70c03da9fa3ff8e62d509d08a5'
KERNEL_HASH='2caf5916f4e77145f72690890b1b1e4b8decbd8aef2a885a05e3d14ea6f1dc93'
BOOT_HASH='3d71bfdf831c658bf4ddb38f35005a6b2606ed50b6955a1d410d5ae5f5dabd0c'
RECOVERY_HASH='8e7a04df8450f21286e79427d822036cf1680023d24086f6ffc8b508b6181b48'

fail() { echo; echo "СТОП: $*"; exit 1; }

check_image() {
    local file="$1" expected_size="$2" expected_hash="${3:-}"
    [ -f "$file" ] || fail "не найден $file"
    local size hash
    size="$(stat -c '%s' "$file")"
    [ "$size" -eq "$expected_size" ] || fail "неверный размер $file: $size вместо $expected_size"
    hash="$(sha256sum "$file" | awk '{print $1}')"
    if [ -n "$expected_hash" ] && [ "$hash" != "$expected_hash" ]; then
        fail "не совпал контрольный хеш $file"
    fi
    echo "OK: $file ($size bytes)"
}

resolve_partition() {
    local name="$1" fallback="$2"
    if adb shell "[ -e /dev/block/mtd/by-name/$name ]" >/dev/null 2>&1; then
        echo "/dev/block/mtd/by-name/$name"
    else
        echo "$fallback"
    fi
}

remote_hash() {
    local device="$1" bytes="$2" count=$((bytes / 4096))
    adb shell "dd if=$device bs=4096 count=$count 2>/dev/null | sha256sum" | tr -d '\r' | awk '{print $1}'
}

flash_image() {
    local name="$1" image="$2" device="$3"
    local bytes count local_hash remote
    bytes="$(stat -c '%s' "$image")"
    count=$((bytes / 4096))
    local_hash="$(sha256sum "$image" | awk '{print $1}')"
    echo "===== ЗАПИСЬ $name -> $device ====="
    adb exec-out "dd of=$device bs=4096 2>/dev/null; rc=\$?; sync; exit \$rc" < "$image"
    remote="$(remote_hash "$device" "$bytes")"
    [ "$local_hash" = "$remote" ] || fail "$name не прошёл readback-проверку"
    echo "$name восстановлен (SHA-256 совпадает)"
}

check_image "$MISC_IMG"   4194304   "$MISC_HASH"
check_image "$KERNEL_IMG" 12582912  "$KERNEL_HASH"
check_image "$BOOT_IMG"   12582912  "$BOOT_HASH"
check_image "$SYSTEM_IMG" 805306368

adb wait-for-device
TWRP="$(adb shell getprop ro.twrp.version 2>/dev/null | tr -d '\r')"
[ -n "$TWRP" ] || fail 'планшет сейчас не находится в TWRP'
echo "TWRP: $TWRP"

MISC_DEV="$(resolve_partition misc /dev/block/mtdblock1)"
KERNEL_DEV="$(resolve_partition kernel /dev/block/mtdblock2)"
BOOT_DEV="$(resolve_partition boot /dev/block/mtdblock3)"
RECOVERY_DEV="$(resolve_partition recovery /dev/block/mtdblock4)"
SYSTEM_DEV="$(resolve_partition system /dev/block/mtdblock9)"

CURRENT_RECOVERY="$(remote_hash "$RECOVERY_DEV" 33554432)"
[ "$CURRENT_RECOVERY" = "$RECOVERY_HASH" ] || fail 'recovery отличается от сохранённого TWRP'

adb shell 'umount /system 2>/dev/null || true; sync'
flash_image system "$SYSTEM_IMG" "$SYSTEM_DEV"
flash_image kernel "$KERNEL_IMG" "$KERNEL_DEV"
flash_image misc   "$MISC_IMG"   "$MISC_DEV"
flash_image boot   "$BOOT_IMG"   "$BOOT_DEV"

echo "ВОССТАНОВЛЕНИЕ ЗАВЕРШЕНО. Вручную нажми в TWRP: Reboot → System."
