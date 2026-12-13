#!/usr/bin/env bash
# Only fixture files under out/. No real remote processors or block devices.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p out
work=$(mktemp -d "$PWD/out/tulip-rmtfs.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
export TMPDIR="$work"
vendor=android/device/generic/sdm660/shared/vendor
cc_opts=(-DANDROID -Wall -Wextra -Werror -O1 -pthread -I"$vendor/rmtfs" -I"$vendor/qrtr/lib")
"${CC:-cc}" "${cc_opts[@]}" -fsyntax-only "$vendor/rmtfs/rmtfs.c"
"${CC:-cc}" "${cc_opts[@]}" tests/tulip-rmtfs.c "$vendor"/rmtfs/{storage,rproc,sharedmem}.c \
    -Wl,--wrap=open -o "$work/test"
cd "$work"
mkdir -p class/remoteproc{0,3}/device driver
printf 'of:NremoteprocT(null)Cqcom,sdm660-adsp-pas\n' > class/remoteproc0/device/modalias
printf 'of:NremoteprocT(null)Cqcom,sdm660-mss-pil\n' > class/remoteproc3/device/modalias
touch class/remoteproc{0,3}/state
printf 'stock' > modemst1
truncate -s 4096 region
printf '0x0000000085e00000\n' > phys_addr
printf '0x0000000000001000\n' > size
timeout 5 ./test
test "$(cat modemst1)" = stock
test ! -s class/remoteproc0/state
test "$(cat class/remoteproc3/state)" = start
test "$(stat -c %s region)" -eq 4096
echo 'PASS modem remoteproc selection, shared region bounds and RAM-only storage changes'
