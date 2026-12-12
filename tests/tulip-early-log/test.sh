#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p ../../out
work=$(mktemp -d ../../out/log-shim.XXXXXXXX)
trap 'rm -r -- "$work"' EXIT
export TMPDIR="$work"
flags=(-Wall -Wextra -Werror -O1)
wrap=()
for f in getpid open close rename mkdir symlink mount umount2 write read sleep usleep execv; do
    wrap+=("-Wl,--wrap=$f")
done
"${CC:-cc}" "${flags[@]}" -static -DTULIP_TEST init.c mock.c "${wrap[@]}" -o "$work/mock"
"${RUNNER:-env}" "$work/mock"
mkdir -p "$work/dev/block/platform/soc@0/c0c4000.mmc/by-name"
"${CC:-cc}" "${flags[@]}" -static -DTULIP_TEST -DTULIP_QCOM init.c qcom.c mock.c \
    "${wrap[@]}" -Wl,--wrap=access,--wrap=fork,--wrap=pause -o "$work/mock-qcom"
"${RUNNER:-env}" "$work/mock-qcom" "$work/dev"
