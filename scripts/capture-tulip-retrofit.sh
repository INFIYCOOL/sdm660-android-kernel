#!/usr/bin/env bash
# Run on the host. No reboot, mount, property changes, root request or phone-side files.
set -eu
umask 077
repo=$(cd "$(dirname "$0")/.." && pwd)
mode=watch
if [[ ${1:-} == --pstore ]]; then mode=pstore; shift; fi
if (( $# != 1 )); then
    echo "Usage: bash $0 [--pstore] ADB_SERIAL" >&2
    exit 2
fi
serial=$1
mkdir -p "$repo/out/tulip-adb"
out=$(mktemp -d "$repo/out/tulip-adb/retrofit-XXXXXXXX")
echo "Logs: $out"
note() { printf '%s  %s\n' "$(date -Is)" "$*" | tee -a "$out/status.log"; }
read_phone() { timeout -k 1 6 adb -s "$serial" shell "$@" 2>>"$out/errors.log"; }
pstore() {
    dest=$(mktemp "$out/previous-kernel-XXXXXXXX.log")
    read_phone 'for f in /sys/fs/pstore/console-ramoops* /sys/fs/pstore/dmesg-ramoops* /proc/last_kmsg; do
        if [ -r "$f" ]; then cat "$f"; fi
    done' >"$dest" || :
    if [[ -s $dest ]]; then
        note "Saved previous-kernel data to $dest. Check its Linux version and boot time."
        return 0
    fi
    rm -- "$dest"
    note "No readable previous-kernel log. Recovery may not expose pstore."
    return 1
}
if [[ $mode == pstore ]]; then pstore; exit 0; fi

# Recovery may already be attached at launch. Never substitute its dmesg for the guest.
note "Watching $serial. Leave this running through boot and recovery. Stop with Ctrl+C."
seen=0
previous=
attempt=0
stream=
stop_stream() {
    if [[ -n $stream ]]; then
        kill "$stream" 2>/dev/null || :
        wait "$stream" 2>/dev/null || :
        stream=
    fi
}
trap 'stop_stream' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
while :; do
    state=$(timeout -k 1 5 adb devices 2>>"$out/errors.log" | awk -v id="$serial" '$1==id {print $2}')
    state=${state:-disconnected}
    if [[ $state == device ]]; then
        # Some recovery builds advertise the normal ADB transport state.
        bootmode=$(read_phone getprop ro.bootmode | tr -d '\r')
        if [[ $bootmode == recovery ]]; then state=recovery; fi
    fi
    if [[ $state != "$previous" ]]; then
        note "ADB: $state"
        if [[ $state == unauthorized ]]; then note "Android needs USB debugging authorization."; fi
        if [[ $state == recovery && $seen == 1 ]]; then pstore || :; fi
        previous=$state
    fi
    if [[ $state == device ]]; then
        seen=1
        if [[ -z $stream ]] || ! kill -0 "$stream" 2>/dev/null; then
            stop_stream
            attempt=$((attempt+1))
            note "Starting Android logcat $attempt"
            adb -s "$serial" shell logcat -b all -v threadtime >"$out/logcat-$attempt.log" 2>>"$out/errors.log" &
            stream=$!
            if ! read_phone dmesg >"$out/dmesg-$attempt.log" || [[ ! -s $out/dmesg-$attempt.log ]]; then
                note "Kernel ring buffer unavailable. Continuing to watch ADB."
            fi
        fi
    else
        stop_stream
        if [[ $state != recovery ]]; then seen=1; fi
    fi
    sleep 2
done
