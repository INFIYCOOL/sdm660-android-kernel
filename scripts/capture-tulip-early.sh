#!/usr/bin/env bash
# Host reader for the retrofit serial image only. No ADB or phone-side commands.
set -euo pipefail
umask 077
repo=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$repo/out/tulip-adb"
log=$(mktemp "$repo/out/tulip-adb/early-XXXXXXXX.log")
echo "Log: $log"
echo "Waiting for Tulip Android early log USB serial. Press Ctrl+C to stop."
trap 'printf "\nSaved %s bytes in %s\n" "$(wc -c < "$log")" "$log"' EXIT
trap 'exit 130' INT
next_status=30
while :; do
    if (( SECONDS >= next_status )); then
        echo "Waiting for tulip-initlog. Check the serial image and USB data connection."
        next_status=$((SECONDS + 30))
    fi
    for sys in /sys/class/tty/ttyACM*; do
        usb="$sys/device/.."
        [[ -r $usb/serial && -r $usb/product && -r $usb/idVendor && -r $usb/idProduct ]] || continue
        [[ $(<"$usb/serial") == tulip-initlog && $(<"$usb/product") == 'Tulip Android early log' &&
           $(<"$usb/idVendor"):$(<"$usb/idProduct") == 1d6b:0104 ]] || continue
        port=/dev/${sys##*/}
        [[ -c $port ]] || continue
        reader=()
        if [[ ! -r $port || ! -w $port ]]; then
            echo "Serial port needs sudo for stty and cat."
            reader=(sudo --)
        fi
        "${reader[@]}" /usr/bin/stty -F "$port" raw -echo || continue
        echo "Connected: $port"
        "${reader[@]}" /usr/bin/cat -- "$port" | tee -a "$log" || :
        next_status=$((SECONDS + 30))
        echo "Stream closed. Waiting for reconnect."
    done
    sleep 0.2
done
