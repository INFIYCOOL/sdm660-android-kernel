#!/usr/bin/env bash
# A PC-only capture test through a boot, temporary disconnect and ring-buffer wrap.
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/bin" "$work/bundle"
export FIXTURE="$work"
echo fixture > "$work/bundle/adbkey"
cat > "$work/bin/adb" <<'ADB'
#!/usr/bin/env bash
set -eu
case "$*" in
    kill-server|"--one-device tulip-diag start-server") exit 0 ;;
    "-s tulip-diag pull /run/kernel.log "*) ;;
    *) echo "Unexpected arguments: $*" >&2; exit 2 ;;
esac
n=$(cat "$FIXTURE/count")
echo "$((n + 1))" > "$FIXTURE/count"
case "$n" in
    0) echo "device not found" >&2; exit 1 ;;
    1|2) printf 'boot\n' > "$5" ;;
    3) echo truncated > "$5"; exit 1 ;;
    4) printf 'boot\nstorage ready\n' > "$5" ;;
    5) printf 'storage ready\nrestarting\n' > "$5" ;;
    *) exit 1 ;;
esac
ADB
chmod +x "$work/bin/adb"
echo 0 > "$work/count"
PATH="$work/bin:$PATH" timeout 75 "$repo/scripts/capture-tulip-adb-log.sh" "$work/bundle" > "$work/status" 2>&1
logs=("$work"/bundle/tulip-kernel-*.log)
[[ ${#logs[@]} == 2 ]]
printf 'boot\nstorage ready\nstorage ready\nrestarting\n' > "$work/expected"
# The order of the randomly named files is irrelevant.
cat "${logs[@]}" | sort > "$work/actual"
sort "$work/expected" | cmp - "$work/actual"
[[ $(grep -c '^Saved ' "$work/status") == 3 ]]
grep -q 'Last log:' "$work/status"
echo 'PASS: capture preserves complete snapshots across disconnect and rollover'
