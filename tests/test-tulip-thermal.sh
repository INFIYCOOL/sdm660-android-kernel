#!/usr/bin/env bash
# Pure host tests: no Android tree, device, downloads or kernel build required.
set -euo pipefail
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
mkdir -p -- "${TMPDIR:-/tmp/opencode}"
work=$(mktemp -d "${TMPDIR:-/tmp/opencode}/tulip-thermal.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
export TMPDIR="$work"
# Keep compiler caches out of the shared workspace and scarce /tmp quota.
export CCACHE_DISABLE=1 SCCACHE_DISABLE=1
backend="$repo/android/device/generic/sdm660/tulip/thermal"
compiler=${CXX:-c++}
flags=(-std=c++17 -O1 -g -Wall -Wextra -Werror -fno-omit-frame-pointer
       -fsanitize=address,undefined -fno-sanitize-recover=all)
"$compiler" "${flags[@]}" -I"$backend" \
    "$repo/tests/tulip-thermal.cpp" "$backend/Backend.cpp" -o "$work/tulip-thermal"
export ASAN_OPTIONS="${ASAN_OPTIONS:+$ASAN_OPTIONS:}detect_leaks=1:halt_on_error=1"
export UBSAN_OPTIONS="${UBSAN_OPTIONS:+$UBSAN_OPTIONS:}halt_on_error=1:print_stacktrace=1"
# This harness may forbid direct exec of binaries built under temporary paths.
# An explicit loader also works when TMPDIR is supplied as /dev/shm by the caller.
if [[ $(uname -m) == x86_64 && -x /lib64/ld-linux-x86-64.so.2 ]]; then
    timeout 60 /lib64/ld-linux-x86-64.so.2 "$work/tulip-thermal"
else
    timeout 60 "$work/tulip-thermal"
fi
