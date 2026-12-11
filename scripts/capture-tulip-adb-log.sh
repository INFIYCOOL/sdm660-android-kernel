#!/usr/bin/env bash
# The stock test image exports USB serial; only the keyed diagnostic exports ADB.
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
if [[ ${1:-} == --serial ]]; then
    printf 'Waiting for Tulip USB serial…\n'
    port=
    until [[ -n $port ]]; do
        for sys in /sys/class/tty/ttyACM*; do
            usb="$sys/device/.."
            [[ -r $usb/serial && $(<"$usb/serial") == 0001 && $(<"$usb/product") == 'SDM636 mainline test' && $(<"$usb/idVendor"):$(<"$usb/idProduct") == 1d6b:0104 ]] || continue
            [[ -c /dev/${sys##*/} ]] && { port="/dev/${sys##*/}"; break; }
        done
        [[ -n $port ]] || { (( SECONDS < 300 )) || { printf 'No Tulip USB serial port found.\n' >&2; exit 1; }; sleep 0.5; }
    done
    reader=()
    if [[ ! -r $port || ! -w $port ]]; then
        printf 'Using sudo for %s only.\n' "$port" >&2
        reader=(sudo --)
    fi
    "${reader[@]}" /usr/bin/stty -F "$port" raw -echo
    mkdir -p "$repo/out/tulip-adb"
    log=$(mktemp "$repo/out/tulip-adb/tulip-serial-XXXXXXXX.log")
    printf 'Saving to %s\n' "$log"
    timeout 200s "${reader[@]}" /usr/bin/cat -- "$port" > "$log" || :
    if ! LC_ALL=C awk '/^===== KERNEL LOG BEGIN =====\r?$/ {started=1} /^===== KERNEL LOG END =====\r?$/ && started {complete=1} END {exit !complete}' "$log"; then
        printf 'No complete snapshot received; partial log kept at %s\n' "$log" >&2
        exit 1
    fi
    exit 0
fi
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
