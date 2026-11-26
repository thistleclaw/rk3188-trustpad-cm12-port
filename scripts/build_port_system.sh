#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="/home/th157leclaw/rk3188-port"
DONOR_IMG="$ROOT/donor/extracted/rockdev/Image/system.img"
WORK="$ROOT/work"
SCRIPTS="$ROOT/scripts"

[ -f "$DONOR_IMG" ] || { echo "Missing donor system.img at $DONOR_IMG"; exit 1; }
[ -f "$ROOT/stock_dump/system.img" ] || { echo "Missing stock system.img at $ROOT/stock_dump/system.img"; exit 1; }
[ -f "$WORK/stock_ump_suffixed.ko" ] || { echo "Missing $WORK/stock_ump_suffixed.ko"; exit 1; }
[ -f "$WORK/stock_mali_suffixed.ko" ] || { echo "Missing $WORK/stock_mali_suffixed.ko"; exit 1; }
[ -f "$WORK/donor_rd/sbin/healthd" ] || { echo "Missing $WORK/donor_rd/sbin/healthd"; exit 1; }

STOCK_IMG="$ROOT/stock_dump/system.img"
OUT_IMG="$WORK/system_port_511.img"
cp -f "$DONOR_IMG" "$OUT_IMG"

# Trim donor 1GiB padded file to actual ext4 size (~677MB) so it fits TrustPad's 768MB system partition
BLOCK_COUNT="$(dumpe2fs -h "$OUT_IMG" 2>/dev/null | awk -F: '/Block count:/ {gsub(/ /,"",$2); print $2}')"
BLOCK_SIZE="$(dumpe2fs -h "$OUT_IMG" 2>/dev/null | awk -F: '/Block size:/ {gsub(/ /,"",$2); print $2}')"
REAL_BYTES=$((BLOCK_COUNT * BLOCK_SIZE))
echo "Donor ext4: ${BLOCK_COUNT} * ${BLOCK_SIZE} = ${REAL_BYTES} bytes"
truncate -s "$REAL_BYTES" "$OUT_IMG"

# Extract donor binaries for patching
debugfs -R "dump /lib/hw/hwcomposer.rk30board.so $WORK/donor_hwcomposer.so" "$OUT_IMG"
debugfs -R "dump /bin/servicemanager $WORK/donor_servicemanager" "$OUT_IMG"
debugfs -R "dump /bin/app_process32_original $WORK/donor_app_process32_real" "$OUT_IMG"
debugfs -R "dump /bin/dex2oat $WORK/donor_dex2oat_real" "$OUT_IMG"
debugfs -R "dump /bin/netd $WORK/donor_netd_real" "$OUT_IMG"
debugfs -R "dump /build.prop $WORK/donor_build.prop" "$OUT_IMG"

# Extract matching TrustPad stock Mali-400 r4p0 user-space libraries (eglDupNativeFenceFDANDROID)
debugfs -R "dump /lib/libMali.so $WORK/stock_libMali.so" "$STOCK_IMG"
debugfs -R "dump /lib/libUMP.so $WORK/stock_libUMP.so" "$STOCK_IMG"
debugfs -R "dump /lib/egl/libEGL_mali.so $WORK/stock_libEGL_mali.so" "$STOCK_IMG"
debugfs -R "dump /lib/egl/libGLESv1_CM_mali.so $WORK/stock_libGLESv1_CM_mali.so" "$STOCK_IMG"
debugfs -R "dump /lib/egl/libGLESv2_mali.so $WORK/stock_libGLESv2_mali.so" "$STOCK_IMG"
debugfs -R "dump /lib/hw/gralloc.rk30board.so $WORK/stock_gralloc.so" "$STOCK_IMG"

# Build patched binaries & static socket-launcher helpers
python3 "$SCRIPTS/patch_hwcomposer.py" "$WORK/donor_hwcomposer.so" "$WORK/donor_hwcomposer_patched.so"
python3 "$SCRIPTS/patch_servicemanager.py" "$WORK/donor_servicemanager" "$WORK/donor_servicemanager_noselinux"
python3 "$SCRIPTS/patch_libmali.py" "$WORK/stock_libMali.so" "$WORK/stock_libMali_patched.so" --queue-wait
python3 "$SCRIPTS/build_helpers.py" "$WORK/helpers"

# Patch build.prop for TrustPad display rotation, GLES 2.0, 1GB RAM heap tuning, & Russian locale
cp -f "$WORK/donor_build.prop" "$WORK/port_build.prop"
sed -i 's/^ro\.sf\.hwrotation=.*/ro.sf.hwrotation=0/' "$WORK/port_build.prop"
sed -i 's/^ro\.opengles\.version=.*/ro.opengles.version=131072/' "$WORK/port_build.prop"
sed -i 's/^dalvik\.vm\.heapstartsize=.*/dalvik.vm.heapstartsize=8m/' "$WORK/port_build.prop"
sed -i 's/^dalvik\.vm\.heapgrowthlimit=.*/dalvik.vm.heapgrowthlimit=96m/' "$WORK/port_build.prop"
sed -i 's/^dalvik\.vm\.heapsize=.*/dalvik.vm.heapsize=256m/' "$WORK/port_build.prop"
sed -i 's/^ro\.product\.locale\.language=.*/ro.product.locale.language=ru/' "$WORK/port_build.prop"
sed -i 's/^ro\.product\.locale\.region=.*/ro.product.locale.region=RU/' "$WORK/port_build.prop"
sed -i 's/^persist\.sys\.language=.*/persist.sys.language=ru/' "$WORK/port_build.prop"
sed -i 's/^persist\.sys\.country=.*/persist.sys.country=RU/' "$WORK/port_build.prop"

# Generate environment wrapper scripts and install-recovery-2.sh boot hook
cat << 'EOF' > "$WORK/app_process32_wrap.sh"
#!/system/bin/sh
export BOOTCLASSPATH=/system/framework/core-libart.jar:/system/framework/conscrypt.jar:/system/framework/okhttp.jar:/system/framework/core-junit.jar:/system/framework/bouncycastle.jar:/system/framework/ext.jar:/system/framework/framework.jar:/system/framework/telephony-common.jar:/system/framework/voip-common.jar:/system/framework/ims-common.jar:/system/framework/mms-common.jar:/system/framework/android.policy.jar:/system/framework/apache-xml.jar
export SYSTEMSERVERCLASSPATH=/system/framework/org.cyanogenmod.platform.jar:/system/framework/org.cyanogenmod.hardware.jar:/system/framework/services.jar:/system/framework/ethernet-service.jar:/system/framework/wifi-service.jar
export LD_PRELOAD=libsigchain.so
export EXTERNAL_STORAGE=/storage/emulated/legacy
export EMULATED_STORAGE_SOURCE=/mnt/shell/emulated
export EMULATED_STORAGE_TARGET=/storage/emulated
exec /system/bin/app_process32_real "$@"
EOF

cat << 'EOF' > "$WORK/dex2oat_wrap.sh"
#!/system/bin/sh
export BOOTCLASSPATH=/system/framework/core-libart.jar:/system/framework/conscrypt.jar:/system/framework/okhttp.jar:/system/framework/core-junit.jar:/system/framework/bouncycastle.jar:/system/framework/ext.jar:/system/framework/framework.jar:/system/framework/telephony-common.jar:/system/framework/voip-common.jar:/system/framework/ims-common.jar:/system/framework/mms-common.jar:/system/framework/android.policy.jar:/system/framework/apache-xml.jar
export SYSTEMSERVERCLASSPATH=/system/framework/org.cyanogenmod.platform.jar:/system/framework/org.cyanogenmod.hardware.jar:/system/framework/services.jar:/system/framework/ethernet-service.jar:/system/framework/wifi-service.jar
export LD_PRELOAD=libsigchain.so
exec /system/bin/dex2oat_real "$@"
EOF

cat << 'EOF' > "$WORK/install-recovery-2.sh"
#!/system/bin/sh
mkdir -p /dev/cpuctl/bg_non_interactive
chown 1000:1000 /dev/cpuctl/bg_non_interactive /dev/cpuctl/bg_non_interactive/tasks
chmod 0755 /dev/cpuctl/bg_non_interactive
chmod 0666 /dev/cpuctl/tasks /dev/cpuctl/bg_non_interactive/tasks

mkdir -p /data/misc/user /data/dalvik-cache/profiles /data/misc/shared_relro /data/misc/ethernet /data/misc/net /data/misc/p2p_supplicant /data/misc/wifi/wpa_supplicant /mnt/media_rw /mnt/media_rw/sdcard1 /mnt/media_rw/usb0
chmod 0771 /data/misc/user /data/misc/shared_relro
chown 0:0 /data/misc/user
chmod 0711 /data/dalvik-cache/profiles
chown 1000:1000 /data/dalvik-cache/profiles
chmod 0770 /data/misc/ethernet /data/misc/p2p_supplicant /data/misc/wifi/wpa_supplicant
chown 1000:1000 /data/misc/ethernet
chown 1010:1010 /data/misc/p2p_supplicant /data/misc/wifi/wpa_supplicant
chmod 0750 /data/misc/net
chown 0:2000 /data/misc/net

echo "2048,4096,12288,24576" > /sys/module/lowmemorykiller/parameters/minfree 2>/dev/null

/system/bin/logd_launch </dev/null >/dev/null 2>&1 &
/system/bin/lmkd_launch </dev/null >/dev/null 2>&1 &
/system/bin/healthd_lp </dev/null >/dev/null 2>&1 &
EOF

# Helper to replace a file in ext4 via debugfs cleanly
inject_file() {
  local src="$1" dst="$2" mode="$3" gid="$4"
  debugfs -w -R "rm $dst" "$OUT_IMG" 2>/dev/null || true
  debugfs -w -R "write $src $dst" "$OUT_IMG"
  debugfs -w -R "sif $dst mode $mode" "$OUT_IMG"
  debugfs -w -R "sif $dst gid $gid" "$OUT_IMG"
}

inject_file "$WORK/donor_servicemanager_noselinux" "/bin/servicemanager" 0100755 2000
inject_file "$WORK/donor_hwcomposer_patched.so" "/lib/hw/hwcomposer.rk30board.so" 0100644 0
inject_file "$WORK/stock_libMali_patched.so" "/lib/libMali.so" 0100644 0
inject_file "$WORK/stock_libUMP.so" "/lib/libUMP.so" 0100644 0
inject_file "$WORK/stock_libEGL_mali.so" "/lib/egl/libEGL_mali.so" 0100644 0
inject_file "$WORK/stock_libGLESv1_CM_mali.so" "/lib/egl/libGLESv1_CM_mali.so" 0100644 0
inject_file "$WORK/stock_libGLESv2_mali.so" "/lib/egl/libGLESv2_mali.so" 0100644 0
inject_file "$WORK/stock_gralloc.so" "/lib/hw/gralloc.rk30board.so" 0100644 0
inject_file "$WORK/stock_ump_suffixed.ko" "/lib/modules/ump.ko.3.0.36+" 0100644 0
inject_file "$WORK/stock_mali_suffixed.ko" "/lib/modules/mali.ko.3.0.36+" 0100644 0
inject_file "$WORK/port_build.prop" "/build.prop" 0100644 0
inject_file "$WORK/donor_rd/sbin/healthd" "/bin/healthd_lp" 0100755 2000
inject_file "$WORK/helpers/logd_launch" "/bin/logd_launch" 0100755 2000
inject_file "$WORK/helpers/lmkd_launch" "/bin/lmkd_launch" 0100755 2000
inject_file "$WORK/donor_netd_real" "/bin/netd_real" 0100755 2000
inject_file "$WORK/helpers/netd_wrap" "/bin/netd" 0100755 2000
inject_file "$WORK/donor_app_process32_real" "/bin/app_process32_real" 0100755 2000
inject_file "$WORK/app_process32_wrap.sh" "/bin/app_process32_original" 0100755 2000
inject_file "$WORK/donor_dex2oat_real" "/bin/dex2oat_real" 0100755 2000
inject_file "$WORK/dex2oat_wrap.sh" "/bin/dex2oat" 0100755 2000
inject_file "$WORK/install-recovery-2.sh" "/etc/install-recovery-2.sh" 0100755 0

e2fsck -fy "$OUT_IMG"
echo "Done: $OUT_IMG ($(stat -c '%s' "$OUT_IMG") bytes)"
