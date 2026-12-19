#!/usr/bin/env bash
# One-shot setup + build for the Tulip LineageOS 24 / Android 17 product.
# Run on a build host with >= 400 GB disk and >= 32 GB RAM. This script does
# not run here; it prepares a checkout, overlays the device tree and builds.
set -euo pipefail

TULIP_REPO=${TULIP_REPO:-https://github.com/INFIYCOOL/sdm660-android-kernel.git}
TULIP_REF=${TULIP_REF:-mainline-android-port}
TOP=${TOP:-$HOME/android/lineage24}
JOBS=${JOBS:-$(nproc)}
OUT_DIR=${OUT_DIR:-out}
SOFTWARE_KEYMASTER=${SDM660_SOFTWARE_KEYMASTER:-true}
TULIP_PANEL=${TULIP_PANEL:-shenchao}
KERNEL_ARTIFACT=${KERNEL_ARTIFACT:-}   # v18 kernel artifact directory or ZIP
TRACEFS_PATCH=${TRACEFS_PATCH:-}       # optional path to the init tracefs patch

log() { printf '\n=== %s ===\n' "$*"; }

command -v repo >/dev/null || { echo 'error: repo tool missing; install the LineageOS repo launcher' >&2; exit 1; }
command -v git >/dev/null || { echo 'error: git missing' >&2; exit 1; }
[ "$(stat -f -c %T "$(dirname "$TOP")" 2>/dev/null)" ] || true
avail_gb=$(( $(df -Pk "$(dirname "$TOP")" | awk 'NR==2{print $4}') / 1024 / 1024 ))
[ "$avail_gb" -ge 350 ] || { echo "error: only ${avail_gb} GB free; need >= 350 GB" >&2; exit 1; }

mkdir -p "$TOP"
cd "$TOP"

log "1/8 repo init (lineage-24.0, AOSP android-17.0.0_r1)"
if [ ! -f .repo/manifest.xml ]; then
  repo init --depth=1 -u https://github.com/LineageOS/android.git -b lineage-24.0
  repo sync -c --force-sync --no-clone-bundle --no-tags -j"$JOBS"
else
  repo sync -c --force-sync --no-clone-bundle --no-tags -j"$JOBS"
fi
repo manifest -r > manifest-pinned.xml

log "2/8 device tree"
rm -rf device/generic/sdm660
git clone --depth=1 -b "$TULIP_REF" "$TULIP_REPO" /tmp/tulip-port
cp -a /tmp/tulip-port/android/device/generic/sdm660 device/generic/
mkdir -p device/generic/sdm660/shared/prebuilt-kernel/android-mainline
cp -a /tmp/tulip-port/dtbs/sdm636-xiaomi-tulip.dtb \
      /tmp/tulip-port/dtbs/sdm636-xiaomi-tulip-shenchao.dtb \
      device/generic/sdm660/shared/prebuilt-kernel/android-mainline/

log "3/8 kernel artifact"
if [ -n "$KERNEL_ARTIFACT" ]; then
  if [ -d "$KERNEL_ARTIFACT" ]; then
    cp -a "$KERNEL_ARTIFACT"/. device/generic/sdm660/shared/prebuilt-kernel/android-mainline/
  else
    python3 - "$KERNEL_ARTIFACT" <<'PYEOF'
import sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as z:
    z.extractall('device/generic/sdm660/shared/prebuilt-kernel/android-mainline/')
PYEOF
  fi
else
  echo 'warning: KERNEL_ARTIFACT unset; build/tasks/kernel.mk will fail without Image.gz'
fi
[ -f device/generic/sdm660/shared/prebuilt-kernel/android-mainline/Image.gz ] \
  || echo 'warning: Image.gz not staged'

log "4/8 init tracefs patch (optional)"
if [ -n "$TRACEFS_PATCH" ]; then
  ( cd system/core && git apply --check "$TRACEFS_PATCH" && git apply "$TRACEFS_PATCH" )
else
  echo 'skipped: TRACEFS_PATCH unset'
fi

log "5/8 envsetup"
set +u
. build/envsetup.sh
lunch lineage_tulip-cp2a-userdebug
set -u

log "6/8 build (SDM660_SOFTWARE_KEYMASTER=$SOFTWARE_KEYMASTER, TULIP_PANEL=$TULIP_PANEL)"
SDM660_SOFTWARE_KEYMASTER="$SOFTWARE_KEYMASTER" TULIP_PANEL="$TULIP_PANEL" \
  m target-files-package check-vintf-all otatools -j"$JOBS" 2>&1 | tee "build-$(date +%Y%m%d-%H%M).log"

log "7/8 target-files VINTF check"
target_files=$(ls -t "$OUT_DIR"/target/product/lineage_tulip/*target_files*.zip | head -1)
export PATH="$ANDROID_HOST_OUT/bin:$PATH"
check_target_files_vintf -p "$ANDROID_HOST_OUT" "$target_files" | tee target-files-vintf.log
unzip -p "$target_files" META/misc_info.txt > misc_info.txt
grep -E 'vintf_enforce|kernel_version|kernel_configs' misc_info.txt || true

log "8/8 done"
printf 'target_files=%s\nbuild_log=%s\n' "$target_files" "$(ls -t build-*.log | head -1)"
printf 'Next: flash the images with fastboot (requires an unlocked Tulip) and\n'
printf 'capture dmesg/logcat on first UI boot. Do not claim boot success before that.\n'
