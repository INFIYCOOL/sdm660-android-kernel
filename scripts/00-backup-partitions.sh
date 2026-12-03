#!/usr/bin/env bash
# Read partition images over recovery adb and verify the byte count of each copy.
set -euo pipefail
out="$(mktemp -d "backup-$(date +%Y%m%d-%H%M%S)-XXXXXXXX")"
base=/dev/block/bootdevice/by-name
adb get-state >/dev/null
parts=(persist modemst1 modemst2 fsg modem dsp bluetooth boot recovery misc devinfo sec keystore oem cust splash)
images=()
for part in "${parts[@]}"; do
  block="$base/$part"
  size="$(adb shell "if [ -e '$block' ]; then blockdev --getsize64 '$block'; else echo missing; fi" | tr -d '\r')"
  if [[ "$size" == missing ]]; then echo "Skipping $part (not found)"; continue; fi
  [[ "$size" =~ ^[1-9][0-9]*$ ]] || { echo "Unknown size for $part" >&2; exit 1; }
  echo "Backing up $part ($size bytes)"
  adb exec-out "dd if='$block' bs=1M 2>/dev/null" > "$out/$part.partial"
  [[ "$(stat -c %s "$out/$part.partial")" == "$size" ]] || { echo "Incomplete copy of $part" >&2; exit 1; }
  mv "$out/$part.partial" "$out/$part.img"
  images+=("$part.img")
done
(( ${#images[@]} )) || { echo "No partitions copied" >&2; exit 1; }
(cd "$out" && sha256sum -- "${images[@]}" > SHA256SUMS)
echo "Backup complete: $out"
