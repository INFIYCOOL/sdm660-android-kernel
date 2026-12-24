#!/usr/bin/env bash
# Only create new disposable files. Never format an existing path.
set -euo pipefail
dir=${1:?expected a guest staging directory}
features=encrypt,extra_attr,project_quota,quota,verity
work=$(mktemp -d "$dir/.f2fs.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
truncate -s 96M "$work/userdata.img" "$work/cache.img"
# f2fs-tools 1.16 builds a quota tree indexed at zero. Set the owner
# explicitly so an unprivileged CI runner cannot put its own UID there.
mkfs.f2fs -f -R 0:0 -O "$features,casefold" -C utf8 "$work/userdata.img"
mkfs.f2fs -f -R 0:0 -O "$features" "$work/cache.img"
python3 -I -B - "$work" "$dir" <<'PY'
from pathlib import Path
import os, struct, sys
src, dest = map(Path, sys.argv[1:])
for name, expected in (('userdata.img', 0x1499), ('cache.img', 0x0499)):
    with (src / name).open('rb') as img:
        for base in (1024, 5120):
            img.seek(base)
            sb = img.read(3072)
            if sb[:4] != bytes.fromhex('1020f5f2') or struct.unpack_from('<I', sb, 2180)[0] != expected:
                raise SystemExit(f'{name}: expected F2FS features {expected:#06x} in both copies')
    os.link(src / name, dest / name)
PY
