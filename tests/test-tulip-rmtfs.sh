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
# Link the source lists in Android.bp with the Android paths enabled. The host
# fixtures below never execute these daemons or contact a QRTR endpoint.
qrtr=("$vendor"/qrtr/lib/{logging,qrtr,qmi}.c -I"$vendor/qrtr/src")
"${CC:-cc}" "${cc_opts[@]}" "${qrtr[@]}" \
    "$vendor"/rmtfs/{qmi_rmtfs,rmtfs,rproc,sharedmem,storage,util}.c -o "$work/rmtfs"
"${CC:-cc}" "${cc_opts[@]}" "${qrtr[@]}" \
    "$vendor"/tqftpserv/{tqftpserv,translate}.c -o "$work/tqftpserv"
"${CC:-cc}" "${cc_opts[@]}" "$vendor"/qrtr/{lib/logging,src/lookup,src/util}.c -o "$work/qrtr-lookup"
"${CC:-cc}" "${cc_opts[@]}" tests/tulip-qmi-tlv.c -o "$work/qmi-tlv"
"$work/qmi-tlv"
"${CC:-cc}" "${cc_opts[@]}" "${qrtr[@]}" tests/tulip-qmi-wire.c "$vendor/rmtfs/qmi_rmtfs.c" -o "$work/qmi-wire"
"$work/qmi-wire"
"${CC:-cc}" "${cc_opts[@]}" -DTQFTP_FIXTURE -I"$vendor/tqftpserv" \
    tests/tulip-tqftp.c "$vendor/tqftpserv/translate.c" -o "$work/tqftp"
(cd "$work" && timeout 5 ./tqftp)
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
