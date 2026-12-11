#!/usr/bin/env bash
# Generate a small combined verity data/hash/parity image, then damage byte zero.
set -euo pipefail
image=${1:?new fixture pathname}
(set -o noclobber; : > "$image")
truncate -s $((67 * 4096)) "$image"
printf 'Tulip-verity-FEC\n' | dd of="$image" conv=notrunc status=none
root_hash=9669568045212d407abe493198b1711fb90d47572f605f4b33a070a70eadee0e
LC_ALL=C veritysetup format --no-superblock --hash=sha256 --data-blocks=64 \
    --hash-offset=262144 --fec-device="$image" --fec-offset=266240 --fec-roots=2 \
    --salt=1234 "$image" "$image" | grep -E "^Root hash:[[:space:]]+$root_hash$"
printf X | dd of="$image" conv=notrunc status=none
