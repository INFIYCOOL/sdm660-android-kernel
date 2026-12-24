#!/usr/bin/env bash
# Download a kernel release from GitHub and install it into the Android device tree.
# usage: scripts/fetch-prebuilt-kernel.sh [artifact_dir|release_tag] [aosp_device_dir]
#   default source   ./out-neutron, or pass an extracted CI artifact directory
#   aosp_device_dir  default ./android/device/generic/sdm660   (or $AOSP/device/generic/sdm660)
# Needs: curl, tar, zstd, sha256sum. Does not compile anything.
set -euo pipefail
for t in curl tar zstd sha256sum flock python3; do
  command -v "$t" >/dev/null || { echo "missing dependency: $t" >&2; exit 1; }
done
source="${1:-./out-neutron}"
if [[ "$source" == */* && ! -d "$source" ]]; then echo "Missing artifact directory: $source" >&2; exit 1; fi
DEV="${2:-android/device/generic/sdm660}"
REPO="${REPO:-INFIYOP/sdm660-android-kernel}"
BASE="https://github.com/$REPO/releases/download/$source"
OUT="$DEV/shared/prebuilt-kernel/android-mainline"
parent="$(dirname "$OUT")"
mkdir -p "$parent"
exec {lock}<"$parent"
flock "$lock"
WORK="$(mktemp -d "$parent/.prebuilt.XXXXXXXX")"; trap 'rm -rf "$WORK"' EXIT
stage="$WORK/new"
mkdir "$stage"
if [[ -d "$OUT" ]]; then
  cp -a --reflink=auto "$OUT/." "$stage/"
  rm -rf "$stage/modules"
fi
mkdir "$stage/modules"

fetch_file() {
  if [[ -d "$source" ]]; then
    cp "$source/$1" "$WORK/"
  else
    curl -fsSL -o "$WORK/$1" "$BASE/$1"
  fi
}
files=(Image.gz sdm636-xiaomi-tulip.dtb sdm636-xiaomi-whyred-tianma.dtb sdm636-xiaomi-whyred-shenchao.dtb modules.tar)
fetch_file SHA256SUMS
shenchao=sdm636-xiaomi-tulip-shenchao.dtb
if awk -v file="$shenchao" '$2 == file {found=1} END {exit !found}' "$WORK/SHA256SUMS"; then
  files+=("$shenchao")
else
  # Older releases lack this panel; never pair a DTB from the previous staging tree with a new kernel.
  rm -f -- "$stage/$shenchao"
fi
for f in "${files[@]}"; do
  fetch_file "$f"
  (cd "$WORK" && awk -v file="$f" '$2 == file {print; count++} END {exit count != 1}' SHA256SUMS | sha256sum -c -)
done

cp "$WORK"/Image.gz "$WORK"/sdm636-*.dtb "$stage/"
mkdir -p "$WORK/m" && tar -xf "$WORK/modules.tar" -C "$WORK/m"
MODROOT="$(dirname "$(find "$WORK/m" -name modules.dep | head -1)")"

# decompress only the modules the devices need
for dev in tulip whyred; do
  while read -r name; do
    [ -n "$name" ] || continue
    src="$(find "$MODROOT/kernel" \( -name "$name.ko.zst" -o -name "$name.ko" \) | head -1)"
    [ -n "$src" ] || { echo "MISSING module $name (needed by $dev)"; exit 1; }
    case "$src" in *.zst) zstd -dqf "$src" -o "$stage/modules/$name.ko" ;; *) cp "$src" "$stage/modules/$name.ko" ;; esac
  done < "$DEV/$dev/modules.all"
done
python3 "$(dirname "$0")/publish-tree.py" "$stage" "$OUT"
echo "installed: $(ls "$OUT/modules" | wc -l) modules, kernel + dtbs in $OUT"
echo "kernel release in the modules: $(basename "$MODROOT")"
