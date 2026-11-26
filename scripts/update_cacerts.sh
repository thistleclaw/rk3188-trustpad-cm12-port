#!/usr/bin/env bash
# Конвертирует актуальные системные CA-сертификаты хоста (/etc/ssl/certs/ca-certificates.crt)
# в формат Android /system/etc/security/cacerts/*.0 (-subject_hash_old) и заливает на устройство по ADB.
set -euo pipefail

OUT_DIR="${1:-/tmp/android_cacerts}"
rm -rf "$OUT_DIR"
mkdir -p "$OUT_DIR"

python3 - "$OUT_DIR" << 'PYEOF'
import pathlib, subprocess, sys

out_dir = pathlib.Path(sys.argv[1])
bundle = pathlib.Path("/etc/ssl/certs/ca-certificates.crt").read_text()
certs = [c + "-----END CERTIFICATE-----\n" for c in bundle.split("-----END CERTIFICATE-----\n") if "-----BEGIN CERTIFICATE-----" in c]

written = 0
for pem in certs:
    pem_clean = "-----BEGIN CERTIFICATE-----" + pem.split("-----BEGIN CERTIFICATE-----", 1)[1]
    res = subprocess.run(["openssl", "x509", "-inform", "PEM", "-subject_hash_old", "-noout"], input=pem_clean, text=True, capture_output=True)
    if res.returncode != 0:
        continue
    h = res.stdout.strip()
    idx = 0
    while (out_dir / f"{h}.{idx}").exists():
        idx += 1
    (out_dir / f"{h}.{idx}").write_text(pem_clean)
    written += 1

print(f"Generated {written} .0 certificates in {out_dir}")
PYEOF

TAR_PATH="${OUT_DIR}.tar"
tar -C "$OUT_DIR" -cf "$TAR_PATH" .
adb push "$TAR_PATH" /data/local/tmp/cacerts.tar
adb shell "su -c 'mount -o remount,rw /system && tar -xf /data/local/tmp/cacerts.tar -C /system/etc/security/cacerts/ && chmod 644 /system/etc/security/cacerts/*.0 && chown 0:0 /system/etc/security/cacerts/*.0 && mount -o remount,ro /system && rm -f /data/local/tmp/cacerts.tar'"
rm -f "$TAR_PATH"
echo "Done."
