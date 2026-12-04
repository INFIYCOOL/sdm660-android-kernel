#!/usr/bin/env bash
# Reuse an existing Neutron/GCC kernel artifact and add a PC-keyed USB diagnostic ramdisk.
set -euo pipefail
if (( $# < 3 || $# > 4 )); then
    echo "Usage: $0 KERNEL_ARTIFACT_DIR ADB_PUBLIC_KEY OUTPUT.img [tianma|shenchao]" >&2
    exit 2
fi
repo=$(cd "$(dirname "$0")/.." && pwd)
kernel=$(realpath "$1")
key=$(realpath "$2")
out=$(realpath -m "$3")
case "${4:-tianma}" in
    tianma) dtb="$kernel/sdm636-xiaomi-tulip.dtb" ;;
    shenchao) dtb="$kernel/sdm636-xiaomi-tulip-shenchao.dtb" ;;
    *) echo "Unknown Tulip panel: $4" >&2; exit 2 ;;
esac
[[ -s $dtb ]] || { echo "Missing panel DTB: $dtb" >&2; exit 1; }
mkdir -p "$(dirname "$out")"
stage=$(mktemp -d "$(dirname "$out")/.tulip-adb.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
ramdisk="$stage/root"
jail="$ramdisk/adb"
mkdir -p "$jail"/{bin,run,dev/usb-ffs/adb}

for option in USB_CONFIGFS_F_FS USB_CONFIGFS_ACM; do
    grep -Fxq "CONFIG_${option}=y" "$kernel/sdm660_android_defconfig.built"
done

# Normalize to the Android RSA public-key format with a non-identifying comment.
# The device daemon expects a comment separator and enables auth when it loads a valid key.
python3 - "$key" "$jail/adb_keys" <<'PY'
import base64
import pathlib
import struct
import sys

lines = pathlib.Path(sys.argv[1]).read_text().strip().splitlines()
if len(lines) != 1:
    sys.exit("Expected one adbkey.pub public key")
token = lines[0].split()[0]
raw = base64.b64decode(token, validate=True)
if len(raw) != 524:
    sys.exit("Invalid Android public key size")
words, inverse, modulus, rr, exponent = struct.unpack("<II256s256sI", raw)
n = int.from_bytes(modulus, "little")
if (words != 64 or n.bit_length() != 2048 or exponent not in (3, 65537)
        or (n * inverse) % 2**32 != 2**32 - 1 or int.from_bytes(rr, "little") != 2**4096 % n):
    sys.exit("Invalid Android RSA public key")
pathlib.Path(sys.argv[2]).write_text(token + " tulip-diagnostic\n")
PY

fetch() {
    local name=$1 url=$2 digest=$3
    if [[ -n ${ADB_BUILD_CACHE:-} && -f "$ADB_BUILD_CACHE/$name" ]]; then
        cp "$ADB_BUILD_CACHE/$name" "$stage/$name"
    else
        curl --fail --location --silent --show-error --retry 2 "$url" -o "$stage/$name"
    fi
    (cd "$stage" && printf '%s  %s\n' "$digest" "$name" | sha256sum -c -)
}

fetch sdbd-arm64.tgz \
    https://github.com/openbfdev/sdbd/releases/download/nightly/sdbd-linux-aarch64.tar.gz \
    8bb8ef926706ab62bea1285757e69a10eba813fd3a16c9eb76983cf70b2b4932
tar -xzOf "$stage/sdbd-arm64.tgz" ./bin/sdbd > "$jail/bin/sdbd"
chmod 0755 "$jail/bin/sdbd"
"${CC:-aarch64-linux-gnu-gcc}" -static -Os -DTULIP_DIAGNOSTIC_ADB -o "$ramdisk/init" \
    "$repo"/tests/minimal-initramfs/{init,usb-adb}.c
"${CC:-aarch64-linux-gnu-gcc}" -static -Os -o "$jail/bin/log-reader" \
    "$repo/tests/minimal-initramfs/adb-dmesg.c"
chmod 0644 "$jail/adb_keys"
find "$ramdisk" -type d -exec chmod 0755 {} +
chmod 0755 "$ramdisk/init" "$jail/bin/log-reader"
(
    cd "$ramdisk"
    find . -print0 | LC_ALL=C sort -z | cpio --null --quiet -o -H newc --owner=0:0 | gzip -n -9
) > "$stage/ramdisk.cpio.gz"
TMPDIR="$stage" bash "$repo/scripts/make-bootimg.sh" --kernel "$kernel/Image.gz" \
    --dtb "$dtb" --ramdisk "$stage/ramdisk.cpio.gz" --out "$stage/boot.img"
python3 "$repo/scripts/verify-bootimg.py" "$stage/boot.img" --image "$kernel/Image.gz" \
    --dtb "$dtb" --test-init --expect-page 4096 \
    --expect-msm-id '0x159 0' --expect-board-id '0x40008 0' --exact-ids
mv -- "$stage/boot.img" "$out"
sha256sum "$out"
