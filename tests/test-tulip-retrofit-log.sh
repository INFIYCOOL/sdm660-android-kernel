#!/usr/bin/env bash
# Exercise transport transitions without contacting an ADB server or phone.
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$repo/out"
tmp=$(mktemp -d "$repo/out/log-test.XXXXXXXX")
trap 'rm -r -- "$tmp"' EXIT
mkdir "$tmp/scripts" "$tmp/bin"
cp "$repo/scripts/capture-tulip-retrofit.sh" "$tmp/scripts/"
export FAKE="$tmp" PATH="$tmp/bin:$PATH"
cat > "$tmp/bin/adb" <<'ADB'
#!/usr/bin/env bash
set -eu
if [[ $1 == devices ]]; then
    n=$(cat "$FAKE/step")
    echo "$((n+1))" >"$FAKE/step"
    echo "unrelated device"
    case "$n" in
        0) echo "test recovery" ;;
        1|4) : ;;
        2) echo "test unauthorized" ;;
        3) echo "test device" ;;
        *) echo "test recovery" ;;
    esac
    exit
fi
[[ $1 == -s && $2 == test && $3 == shell ]] || exit 9
case "$4" in
    getprop) echo normal ;;
    logcat) echo android-startup ;;
    dmesg) echo 'permission denied' >&2; exit 1 ;;
    *console-ramoops*) echo old-kernel ;;
    *) exit 9 ;;
esac
ADB
printf '#!/usr/bin/env bash\n/bin/sleep 0.15\n' >"$tmp/bin/sleep"
chmod +x "$tmp/bin/"*
echo 0 >"$tmp/step"
script="$tmp/scripts/capture-tulip-retrofit.sh"
rc=0
timeout -k 2 3 bash "$script" test >"$tmp/watch.log" || rc=$?
test "$rc" = 124
grep -q 'ADB: unauthorized' "$tmp/watch.log"
grep -q 'Kernel ring buffer unavailable' "$tmp/watch.log"
grep -qx android-startup "$tmp"/out/tulip-adb/*/logcat-1.log
grep -qx old-kernel "$tmp"/out/tulip-adb/*/previous-kernel-*.log
test "$(grep -c 'Saved previous-kernel' "$tmp/watch.log")" = 1
bash "$script" --pstore test >"$tmp/manual.log"
grep -q 'Saved previous-kernel' "$tmp/manual.log"
echo 'PASS: recovery, disconnect, authorization, Android logcat, denied dmesg, recovery pstore'
