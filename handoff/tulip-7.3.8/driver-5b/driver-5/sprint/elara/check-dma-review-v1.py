#!/usr/bin/env python3
"""Replay the historical DMA review offline with python3 -I -B check-dma-review-v1.py.

Reconstruct the pre-stage tree from review-v1 in a private directory and run
the original checker there. No live cold, listener or shared-refs tree is used.
"""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
SNAPSHOT = HERE.parent / 'rowan/review-v1'
REF = Path(os.environ.get('TULIP_PORT', HERE.parents[5])) / 'out/tulip-lead/refs'
PATCH = 'cold/stage-after-shared-refs.patch'
INPUTS = {
    PATCH: '3950054a753a3d9e1ffa99f3412f1c60843be486997ad8be6aaf7135a8236d26',
    'listener/qseecom-listener-map.h': '328c10b76d3df676b67adf132165302918fd9fcb7dfba12c8db32412fee8d25c',
    'cold/work/scripts/prepare-kernel.sh': '10d25e7725f5468a426dd36f687235234109c102931457feae4344ae23db5386',
    'cold/work/compat/tulip/tulip-qseecom.c': 'c4f16ae65088ffc79742be60649eac94ba3dd7796fb8461a2c99a4907dbffc00',
    'cold/work/compat/tulip/qseecom-image.h': '01573cae9a89602784e6d873718e2fdbe2d83cb96e1af2fa416af20dee0a05ae',
    'cold/work/compat/tulip/qseecom-abi.h': '4b45c713441b0e3453dd0c958224fa27201b828482474ad20f8e0628551b1b56',
    'cold/work/compat/tulip/qseecom-buffer.h': 'c632b59bb67dbc2dc57601d794536225b0bcb9870f0c02efb96f808a6fc6ff5a',
    'cold/work/compat/tulip/qseecom-modfd.h': '2d3377a6528b07d7e4af20c9ed41b7f123e2a33ff779c758b22017c1438ee643',
}
REFERENCES = {
    'dma-buf.h': 'a2f08d4d8e4b99943f8f53a0c25943d9c09ecd6f9d052525daed5283822e9092',
    'drivers_dma-buf_dma-buf.c': '7bebd6a996ed0790cf17aeaa5b7755d5661817c970342826831174e633bf2474',
    'system_heap.c': '31ea2d70886b35c9327ed13fd3ca5c60785304a6207a86bb4477b6eb09a6e32c',
    'include_linux_fs.h': '69cb386e57c240e2e6d04cc2aa97c6738453691a36a9ca0c847157e1eb9a0960',
}


def pinned(path, digest, destination=None):
    if not path.is_file() or path.is_symlink():
        raise SystemExit(f'Missing or unexpected review input {path}')
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise SystemExit(f'SHA-256 mismatch for {path}')
    if destination is not None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)


def reproduce(root, snapshot=SNAPSHOT):
    env = {'TULIP_PORT': str(REF.parents[2]), 'HOME': str(root), 'TMPDIR': str(root), 'PATH': '/usr/bin', 'LC_ALL': 'C'}
    rowan = root / 'sprint/rowan'
    elara = root / 'sprint/elara'
    for name, digest in INPUTS.items():
        pinned(snapshot / name, digest, rowan / name)
    for name, digest in REFERENCES.items():
        pinned(REF / name, digest)
    pinned(HERE / 'check-dma-review.py', '594d3f24337594112f2e19debc7f0f755c914afe2e16d7503f638da15725f409',
           elara / 'check-dma-review.py')
    pinned(HERE / 'dma-review.c', 'b68d736168a4f38d93fd1c9ba245d83ebbee6305397b580dab8d8ad6f6a5f092',
           elara / 'dma-review.c')
    listener = Path('work/compat/tulip/qseecom-listener.h')
    pinned(HERE.parents[1] / listener, 'a25a3a999c16c28bb9242e369932efdc8148c69f1bd83138f0559f8a82d369d1',
           root / listener)

    # The old checker expects the unpatched driver and staging script in two locations.
    base = rowan / 'shared-refs/work'
    shutil.copytree(rowan / 'cold/work', base)
    subprocess.run(['git', 'apply', '--reverse', '--whitespace=error-all', rowan / PATCH],
                   cwd=base, env=env, check=True)
    pinned(base / 'compat/tulip/tulip-qseecom.c',
           'c5cd2d56961949ff58130165a429e43427bf681bfc28a4b4e9ae521f03cd7b47')
    pinned(base / 'scripts/prepare-kernel.sh',
           '548f9ccf30bd253c3c38b9da6e8ce0146445084e96fb83b7607ca69c698b9523',
           root / 'work/scripts/prepare-kernel.sh')
    print('PASS review-v1 input hashes and reverse replay to the reviewed base', flush=True)
    subprocess.run([sys.executable, '-I', '-B', 'check-dma-review.py'],
                   cwd=elara, env=env, check=True)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='dma-v1-') as private:
        reproduce(Path(private))
