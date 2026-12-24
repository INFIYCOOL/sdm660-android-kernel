#!/usr/bin/env bash
set -euo pipefail
if (( $# != 2 )); then
    printf 'Usage: %s KERNEL_ARTIFACT_DIR LOCAL_FIRMWARE_DIR\n' "$0" >&2
    exit 2
fi
repo=$(cd "$(dirname "$0")/.." && pwd)
artifact=$(realpath -e -- "$1")
cache=$(realpath -e -- "$2")
builder="$repo/scripts/make-tulip-gpu-test-image.sh"
mkdir -p "$repo/out"
work=$(mktemp -d "$repo/out/gpu-image-test.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/bin" "$work/cache" "$work/nonminimal"
printf '#!/bin/sh\n: > "$FETCH_ATTEMPT"\nexit 1\n' > "$work/bin/curl"
chmod 0755 "$work/bin/curl"
export PATH="$work/bin:$PATH" FETCH_ATTEMPT="$work/fetch-attempt" LC_ALL=C

reject() {
    local expected=$1
    shift
    if bash "$builder" "$@" > "$work/result" 2>&1; then
        printf 'Expected rejection: %s\n' "$expected" >&2; exit 1
    fi
    grep -Fq -- "$expected" "$work/result" || { cat "$work/result" >&2; exit 1; }
}

bash "$builder" "$artifact" "$cache" "$work/good.img"
python3 -I -B - "$artifact/boot-tulip-shenchao-test.img" "$work/good.img" <<'PY'
from pathlib import Path
import gzip, struct, sys

def split(path):
    image = Path(path).read_bytes()
    kernel, _, size, _, _, _, _, page = struct.unpack_from('<8I', image, 8)
    start = page + (kernel + page - 1) // page * page
    return image[:16] + image[20:576] + image[608:start], gzip.decompress(image[start:start+size])

before, original = split(sys.argv[1])
after, updated = split(sys.argv[2])
assert before == after, 'boot parameters or kernel/DTB changed'
pos = 0
while original[pos:pos+6] == b'070701':
    size = int(original[pos+54:pos+62], 16)
    end = pos + 110 + int(original[pos+94:pos+102], 16)
    if original[pos+110:end] == b'TRAILER!!!\0':
        break
    pos = (((end + 3) & ~3) + size + 3) & ~3
else:
    raise ValueError('Missing newc trailer')
assert updated.startswith(original[:pos]), 'original ramdisk entry or metadata changed'
PY
hash=$(sha256sum "$work/good.img")
reject 'Not overwriting' "$artifact" "$cache" "$work/good.img"
[[ $(sha256sum "$work/good.img") == "$hash" ]]
reject 'Missing local firmware input: a530_pm4.fw' "$artifact" "$work/cache" "$work/missing.img"
cp -- "$cache"/{a530_pm4.fw,a530_pfp.fw,LICENSE.qcom,NOTICE.qcom} "$work/cache/"
printf 'incorrect cached file\n' > "$work/cache/a512_zap.elf"
reject 'a512_zap.elf: FAILED' "$artifact" "$work/cache" "$work/corrupt.img"
ln -s "$artifact/Image.gz" "$artifact/sdm636-xiaomi-tulip-shenchao.dtb" "$work/nonminimal/"
ln -s "$work/good.img" "$work/nonminimal/boot-tulip-shenchao-test.img"
reject 'Expected the init-only serial diagnostic' "$work/nonminimal" "$cache" "$work/wrong-base.img"
[[ ! -e $work/missing.img && ! -e $work/corrupt.img && ! -e $work/wrong-base.img && ! -e $FETCH_ATTEMPT ]]
printf 'PASS: verified offline image; rejected overwrite, missing input, corrupt firmware and nonminimal ramdisk.\n'
