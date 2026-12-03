#!/usr/bin/env bash
# Run on the PC. Select the keyed USB diagnostic, then collect snapshots through the countdown.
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
trap 'exit 130' INT
trap 'exit 143' TERM
echo "Waiting for the Tulip diagnostic image over USB (up to 5 minutes)."
partial=$(mktemp "$bundle/.kernel-log.XXXXXXXX")
output=
last_ok=$SECONDS
started=$SECONDS
previous_error=
while true; do
    if message=$(timeout -k 1 5 adb -s tulip-diag pull /run/kernel.log "$partial" 2>&1) && [[ -s $partial ]]; then
        last_ok=$SECONDS
        previous_error=
        if [[ -z $output ]] || ! cmp -s "$output" "$partial"; then
            # Each pull is a complete kernel ring buffer. If older lines have
            # rotated out or a new boot starts, keep the previous file too.
            if [[ -z $output ]] || ! cmp -s -n "$(stat -c %s "$output")" "$output" "$partial"; then
                output=$(mktemp "$bundle/tulip-kernel-XXXXXXXX.log")
            fi
            chmod 600 "$partial"
            mv -f -- "$partial" "$output"
            echo "Saved $(wc -l < "$output") lines to $output (still capturing)"
        fi
    else
        message=${message:-"Snapshot unavailable or transfer timed out."}
        if [[ $message != "$previous_error" ]]; then
            echo "Waiting for a complete snapshot: $message" >&2
            previous_error=$message
        fi
        if [[ -n $output ]] && (( SECONDS - last_ok >= 25 )); then
            echo "Capture ended after 25 seconds without a successful pull. Last log: $output"
            exit 0
        fi
        if [[ -z $output ]] && (( SECONDS - started >= 300 )); then
            echo "No kernel snapshot received in five minutes." >&2
            exit 1
        fi
    fi
    sleep 2
done
