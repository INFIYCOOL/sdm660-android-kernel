#!/usr/bin/env bash
# Run on the PC. Select the keyed USB diagnostic, then pull one complete snapshot.
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
bundle=$(realpath "${1:-$repo/out/tulip-adb}")
[[ -s "$bundle/adbkey" ]] || { echo "Missing diagnostic key: $bundle/adbkey" >&2; exit 1; }
export ADB_VENDOR_KEYS="$bundle/adbkey"
export ADB_MDNS_AUTO_CONNECT=0
# The host server reads its keys at startup. A second server can lose the USB
# interface to the first, so use one short-lived server for this capture.
echo "Restarting the PC's ADB server for the Tulip diagnostic."
adb kill-server
adb --one-device tulip-diag start-server
partial=
cleanup() {
    adb kill-server >/dev/null 2>&1 || true
    if [[ -n $partial ]]; then rm -f -- "$partial"; fi
}
trap cleanup EXIT
echo "Waiting for the Tulip diagnostic image over USB (up to 5 minutes)."
timeout 300 adb -s tulip-diag wait-for-device
partial=$(mktemp "$bundle/.kernel-log.XXXXXXXX")
for ((i=0; i<20; ++i)); do
    if timeout 10 adb -s tulip-diag pull /run/kernel.log "$partial" && [[ -s $partial ]]; then
        output=$(mktemp "$bundle/tulip-kernel-XXXXXXXX.log")
        mv -- "$partial" "$output"
        partial=
        echo "Saved $output"
        exit 0
    fi
    sleep 1
done
echo "The diagnostic connected, but I could not read a complete snapshot." >&2
exit 1
