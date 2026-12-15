#!/usr/bin/env bash
# Stage stock firmware and its Android makefile together.
set -euo pipefail
ROOT="$(realpath -e "${1:?stock_root}")"
dev="${2:?tulip|whyred}"
case "$dev" in tulip|whyred) ;; *) echo "unknown device: $dev" >&2; exit 2;; esac
[[ -d "$ROOT" ]]
parent="${3:-android/device/generic/sdm660}/$dev"
mkdir -p "$parent"
parent="$(realpath "$parent")"
target="$parent/firmware"
exec {lock}<"$parent"
flock "$lock"
work="$(mktemp -d "$parent/.firmware.XXXXXXXX")"
trap 'rm -rf "$work"' EXIT
stage="$work/new"
mkdir "$stage"
if [[ -d "$target" ]]; then cp -a "$target/." "$stage/"; fi
out="$stage/vendor-firmware"
rm -rf "$out"
mkdir "$out"
missing=0

# Match only stock input, even when the staging destination is below ROOT.
stock_matches() {
  find "$ROOT" \( -path "$parent" -o -path "$work" \) -prune -o -type f -name "$1" -print0 | sort -z
}

# Match a group of files in the directory containing its header.
copy_set() {
  local dest="$1" pattern="$2" first dir sibling
  shift 2
  local -a matches
  stock_matches "$pattern" > "$work/matches"
  if ! IFS= read -r -d '' first < "$work/matches"; then
    echo "MISSING  $pattern"
    missing=$((missing + 1))
    return
  fi
  dir="$(dirname "$first")"
  mkdir -p "$out/$dest"
  for sibling in "$pattern" "$@"; do
    # The wildcard is supplied by this script. Restrict it to this firmware set.
    shopt -s nullglob
    matches=( "$dir"/$sibling )
    shopt -u nullglob
    if (( ${#matches[@]} == 0 )); then
      echo "MISSING  $sibling alongside $first"
      missing=$((missing + 1))
      continue
    fi
    cp -- "${matches[@]}" "$out/$dest/"
  done
}
copy_set '' mba.mbn
if [[ $dev == tulip ]]; then
  for pattern in modem.mdt adsp.mdt venus.mdt cmnlib.mdt cmnlib64.mdt keymaster.mdt keymaster64.mdt gatekeeper.mdt \
                 tas2557_uCDSP.bin tas2557_pg1p0_uCDSP.bin sns.reg sns.reg-xiaomi,tulip \
                 'crbtfw*.tlv' 'crnv*.bin'; do
    stock_matches "$pattern"
  done > "$work/tulip-inputs"
  python3 -I -B "$(dirname "$0")/tulip-firmware-sets.py" "$work/tulip-inputs" "$out" "$work/missing"
  missing=$((missing + $(<"$work/missing")))
  for name in keymaster.mdt keymaster64.mdt gatekeeper.mdt cmnlib.mdt cmnlib64.mdt tas2557_uCDSP.bin tas2557_pg1p0_uCDSP.bin; do
    if [[ -f "$target/vendor-firmware/$name" && ! -f "$out/$name" ]]; then
      echo "Incomplete Tulip input would discard $name" >&2
      exit 1
    fi
  done
else
  copy_set '' modem.mdt 'modem.b[0-9][0-9]'
  copy_set '' adsp.mdt 'adsp.b[0-9][0-9]'
  copy_set qcom/venus-4.4 venus.mdt 'venus.b[0-9][0-9]'
fi
# Tulip vendor dumps can label the combined, signed ELF as .elf. Prefer the
# canonical file if the dump carries both names. An MDT alone is incomplete.
stock_matches a512_zap.mbn > "$work/zap-mbn"
if [[ $dev == tulip && ! -s "$work/zap-mbn" ]]; then
  stock_matches a512_zap.elf > "$work/zap-elf"
fi
if [[ -s "$work/zap-elf" ]]; then
  IFS= read -r -d '' zap < "$work/zap-elf"
  cp -- "$zap" "$out/a512_zap.mbn"
else
  copy_set '' a512_zap.mbn
fi
if [[ $dev == tulip ]]; then
  copy_set qcom a530_pm4.fw a530_pfp.fw
fi
wifi=ath10k/WCN3990/hw1.0
if [[ $dev == tulip ]]; then
  # tqftpserv resolves /readonly/firmware/image/ beside mba.mbn and adsp.mdt.
  copy_set '' wlanmdsp.mbn
  if [[ -f "$out/wlanmdsp.mbn" && ! -s "$out/wlanmdsp.mbn" ]]; then
    echo 'Empty Tulip wlanmdsp.mbn' >&2
    exit 1
  fi
  # Accept the Tulip vendor's raw board records or an existing ath10k set.
  for pattern in board-2.bin firmware-5.bin 'bdwlan.*'; do
    stock_matches "$pattern"
  done > "$work/wifi-inputs"
  python3 "$(dirname "$0")/tulip-ath10k.py" "$work/wifi-inputs" "$out/$wifi"
  for file in board-2.bin firmware-5.bin; do
    if [[ ! -f "$out/$wifi/$file" ]]; then
      echo "MISSING  $file"
      missing=$((missing + 1))
    fi
  done
else
  copy_set "$wifi" wlanmdsp.mbn
  copy_set "$wifi" board-2.bin
  copy_set "$wifi" firmware-5.bin
fi
if [[ $dev != tulip ]]; then
  copy_set qca 'crbtfw*.tlv'
  copy_set qca 'crnv*.bin'
fi

# Legacy userspace pd-mapper scans the directory containing each remoteproc's firmware.
find "$ROOT" -path "$parent" -prune -o -type f -iname '*.jsn' -print0 | sort -z > "$work/maps"
if [[ $dev != tulip && ! -s "$work/maps" ]]; then echo 'MISSING  *.jsn'; missing=$((missing + 1)); fi
while IFS= read -r -d '' file; do
  name="$(basename "$file")"; map="$out/${name%.*}.jsn"
  if [[ -f "$map" ]] && ! cmp -s "$map" "$file"; then
    echo "Conflicting service maps: $name" >&2; exit 1
  fi
  cp -- "$file" "$map"
done < "$work/maps"

if ((missing)) && [[ -d "$target/vendor-firmware" ]]; then
  # A partial stock dump can add files, but must never discard prior firmware.
  while IFS= read -r -d '' old; do
    relative=${old#"$target/vendor-firmware/"}
    # Older Tulip trees staged the WLAN DSP image under ath10k.
    if [[ $dev == tulip && $relative == "$wifi/wlanmdsp.mbn" ]]; then
      relative=wlanmdsp.mbn
    fi
    [[ -f "$out/$relative" ]] || {
      echo "Incomplete input would discard existing firmware: $old" >&2; exit 1;
    }
  done < <(find "$target/vendor-firmware" -type f -print0)
fi
{
  echo '# Generated by scripts/stage-firmware.sh - do not edit'
  echo 'PRODUCT_COPY_FILES += \'
  (cd "$out" && find . -type f -printf '%P\n' | sort) | while IFS= read -r f; do
    printf '    device/generic/sdm660/%s/firmware/vendor-firmware/%s:$(TARGET_COPY_OUT_VENDOR)/firmware/%s \\\n' "$dev" "$f" "$f"
  done
  echo
  if [[ $dev == tulip ]]; then
    # Some product builds carry QTI HALs but lack a separate modem VFAT
    # mount. Keep the kernel's /vendor/firmware layout intact in both cases.
    echo 'ifeq ($(TULIP_QSEE_LOADER_FILES),true)'
    if [[ ! -f "$out/keymaster.mdt" && ! -f "$out/keymaster64.mdt" ]]; then
      echo '$(error Tulip QTI loader requires a complete Keymaster firmware set)'
    else
      echo '_tulip_loader_staged := true'
      echo 'PRODUCT_COPY_FILES += \'
      for file in "$out"/{keymaster,keymaster64,gatekeeper,cmnlib,cmnlib64}.{mdt,b[0-9][0-9]}; do
        [[ -f $file ]] || continue
        f=$(basename "$file")
        printf '    device/generic/sdm660/tulip/firmware/vendor-firmware/%s:$(TARGET_COPY_OUT_VENDOR)/firmware_mnt/image/%s \\\n' "$f" "$f"
      done
      echo
    fi
    echo 'endif'
  fi
} > "$stage/device.mk"
count="$(find "$out" -type f | wc -l)"
python3 "$(dirname "$0")/publish-tree.py" "$stage" "$target"
echo "staged $count files; missing patterns=$missing"
