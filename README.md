# RK3188 / Aquarius KMP ST471 TrustPad — Порт Android 5.1.1 (CM 12.1)

Набор скриптов, бинарных патчей и инструментов для запуска **CyanogenMod 12.1 (Android 5.1.1)** на планшете **Aquarius KMP ST471 TrustPad** (SoC **RK3188**, стоковое ядро `3.0.36+`, PMIC **Richtek RT5025**, кодек `rk616`, тачскрин `[ZET]`).

- **Донор прошивки:** Oma / CrewRKTablets V88 CM12.1 v1.1 (Android 5.1.1).
- **Цель:** полная работоспособность на стоковом ядре `3.0.36+` (экран `1280×800`, GPU Mali-400MP4, Wi-Fi, звук, тачскрин, стабильная зарядка и актуальные корневые SSL-сертификаты).

---

## Структура репозитория

- `scripts/` — воспроизводимые скрипты патчинга, сборки образа и утилит:
  - `build_port_system.sh` — сборка патченного `system.img` из стока и донора.
  - `patch_boot_cmdline.py` — патч `cmdline` в `boot.img` (`androidboot.selinux=permissive` с сохранением/пересчётом `id`).
  - `pack_parameter.py` — перепаковка `parameter` для Rockchip через `rkcrc -p`.
  - `patch_hwcomposer.py` — бинарный патч донорского `hwcomposer.rk30board.so`.
  - `patch_ump.py` — патч `ump.ko.3.0.36+` (`offsetof(inode, i_rdev)` `0x74 → 0x78` под `CONFIG_SECURITY=y`).
  - `patch_libmali.py` — патч `libMali.so` против утечки `sync_fence` в `SurfaceFlinger`.
  - `patch_libsurfaceflinger.py`, `patch_servicemanager.py`, `build_helpers.py` — фиксы системных сервисов и запускных врапперов (`logd`, `lmkd`, `netd`, `servicemanager`).
  - `build_rt5025_tools.py` — генератор статических ARM-утилит `i2c_dump` и `rt5025_chg_fix` для PMIC RT5025 (`/dev/i2c-1`, `0x35`).
  - `update_cacerts.sh` — конвертация актуальных системных CA-сертификатов хоста в формат Android `.0` (`-subject_hash_old`) и установка в `/system/etc/security/cacerts/`.
  - `restore-4.4.sh` — скрипт отката на стоковый Android 4.4.2 из TWRP.

---

## Карта разделов (после репартиции `/data` = 3 ГБ)

```text
mtdparts=rk29xxnand:0x00002000@0x00002000(misc),0x00006000@0x00004000(kernel),0x00006000@0x0000a000(boot),0x00010000@0x00010000(recovery),0x00020000@0x00020000(backup),0x00040000@0x00040000(cache),0x00002000@0x00080000(metadata),0x00002000@0x00082000(kpanic),0x00180000@0x00084000(system),0x00600000@0x00204000(userdata),-@0x00804000(user)
```

> **Важно:** в TWRP нумерация `/dev/block/mtdblockN` сдвинута относительно Android на `+1` из-за раздела `parameter`. Всегда проверяйте разделы через `/proc/mtd` или `/dev/block/mtd/by-name/*`.
>
> **Важно про перезагрузку из TWRP:** на данном устройстве `adb reboot` из TWRP может не перезагружать планшет или сбрасывать в `Boot mode: RECOVERY (2) flag: RECOVER`. Для выхода в систему используйте `twrp reboot system`.

---

## Решённые проблемы и ключевые патчи

### 1. Графика, HWC, UMP и утечка `sync_fence`
- **`/system/bin/servicemanager`**: заменён на стоковый/патченный без SELinux (`patch_servicemanager.py`), чтобы `system_server` не падал на `addService()`.
- **`/system/lib/hw/hwcomposer.rk30board.so`**: патч `scripts/patch_hwcomposer.py`:
  - `0x2fc2`, `0x2fd0`: `cbnz → b` (обход `"Extension Not Found for hwcomposer"`).
  - `0xde0`, `0xdf8..0xdfa`: `NOP` (обход NULL-deref в `query()`).
- **`/system/lib/modules/ump.ko.3.0.36+`**: патч `scripts/patch_ump.py` (`0x74 → 0x78` для `i_rdev`, устраняет `Minor not zero`).
- **Утечка `anon_inode:sync_fence` в SurfaceFlinger**: при загрузке `SurfaceFlinger` упирался в лимит `1024` FD, что приводило к крашу `system_server` (`DisplayEventReceiver status=-2147483648`). Исправлено патчем `scripts/patch_libmali.py` (ожидание завершения GPU без плодящихся fence).

### 2. Зарядка и лимиты PMIC RT5025 по microUSB
При подключении к обычным USB-портам или современным блокам питания (где `D+`/`D-` не закорочены по стандарту USB BC1.2 DCP) контроллер `dwc_otg` на RK3188 определяет зарядку как USB SDP, из-за чего драйвер `rt5025` каждые 1 с в течение 60 с сбрасывает регистр `0x04` в `0x03` (`AICR = 500 мА`, `CC = 500 мА`), а в регистре `0x05` стоит порог VBUS DPM `0x20`.

- Генератор `scripts/build_rt5025_tools.py` создаёт:
  - `i2c_dump` — чтение 16 регистров `RT5025` (`0x00..0x0f`) по `/dev/i2c-1` (`0x35`).
  - `rt5025_chg_fix` — фоновый демон (`fork() + setsid()`, 356/456 байт, цикл 100 мс), который при включённой зарядке выставляет `reg[0x04] = 0x7f` (`AICR = 2000 мА`, `CC = 2000 мА`) и `reg[0x05] = 0x00` (минимальный порог VBUS DPM).
- Запускается при старте через `/system/etc/install-recovery-2.sh`. Ток заряда батареи при погашенном экране возрастает с `~355 мА` до `+692..+696 мА` даже на USB-порту ПК (примечание: физический вход `rt5025-usb` на самой плате всё равно имеет аппаратное ограничение ~0.4–0.5 А по линии 5 В, полные 1–2 А рассчитаны на отдельный вход `rt5025-dc`).

### 3. Актуальные корневые SSL-сертификаты (Android 5.1.1)
Родные CA-сертификаты 2015 года в Android 5.1.1 не содержат `ISRG Root X1` (Let's Encrypt) и современных корней.
Скрипт `scripts/update_cacerts.sh` переводит системный бандл хоста `/etc/ssl/certs/ca-certificates.crt` в `.0`-файлы (`openssl x509 -subject_hash_old`) и устанавливает их в `/system/etc/security/cacerts/`.

### 4. SuperSU и режим «экран всегда включён»
- Отключение спама `am broadcast ... NativeAccess` (либо через `supersu.cfg` с `access=1`, либо отключением приёмников автозапуска):
  ```sh
  adb shell "su -c 'pm disable eu.chainfire.supersu/.BootCompleteReceiver && pm disable eu.chainfire.supersu/.UserPresentReceiver && am force-stop eu.chainfire.supersu'"
  ```
- Постоянная работа экрана от питания:
  ```sh
  adb shell "settings put global stay_on_while_plugged_in 3"
  ```

---

## Откат на стоковый Android 4.4.2
- Из TWRP: `scripts/restore-4.4.sh`
- Из MaskROM (`rkdeveloptool`): `wl 0x4000 kernel.img`, `wl 0xa000 boot.img`, `wl 0x84000 system.img` (с учётом смещения `system = 0x84000` после репартиции).
