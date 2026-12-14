#!/usr/bin/env python3
"""Run the independent v2 userspace DMA fixture on Rowan's current sources."""
from pathlib import Path
import hashlib
import runpy
import shutil
import subprocess as sp
import tempfile


HERE = Path(__file__).resolve().parent
ROWAN = HERE.parent / 'rowan'
COLD = ROWAN / 'cold'
DRIVER = HERE.parents[1]
# Reuse only the saved DMA-BUF declaration extractor, never the v1 test runner.
API = runpy.run_path(str(HERE / 'check-dma-review.py'))


def prepare(tmp, env):
    work = tmp / 'work'
    src = work / 'compat/tulip'
    shutil.copytree(ROWAN / 'shared-refs/work/compat', work / 'compat')
    script = work / 'scripts/prepare-kernel.sh'
    script.parent.mkdir()
    shutil.copyfile(DRIVER / 'work/scripts/prepare-kernel.sh', script)
    patch = tmp / 'stage-after-shared-refs.patch'
    shutil.copyfile(COLD / patch.name, patch)
    for flags in (['--check'], [], ['--reverse', '--check']):
        sp.run(['git', 'apply', '--whitespace=error-all', *flags, patch], cwd=work, env=env, check=True)
    sp.run(['bash', '-n', script], cwd=work, env=env, check=True)
    for path in [script, *src.iterdir()]:
        if path.read_bytes() != (COLD / 'work' / path.relative_to(work)).read_bytes():
            raise SystemExit(f'Cold replay differs from {path.name}')
    listener = src / 'qseecom-listener.h'
    mapping = src / 'qseecom-listener-map.h'
    shutil.copyfile(DRIVER / 'work/compat/tulip' / listener.name, listener)
    shutil.copyfile(ROWAN / 'listener' / mapping.name, mapping)
    driver = src / 'tulip-qseecom.c'
    for path in (patch, driver, mapping, listener, API['REF'] / 'dma-buf.h'):
        print(path.name, hashlib.sha256(path.read_bytes()).hexdigest(), flush=True)
    body = driver.read_text()
    start = body.index('static int tulip_stage_image(')
    (tmp / 'stage.h').write_text(body[start:body.index('static int tulip_lookup(', start)])
    (tmp / 'api.h').write_text(API['declarations']() + '\n')
    # Kernel-only facilities are represented by the userspace fixture.
    (tmp / 'linux').mkdir()
    for name in ('fs', 'sizes', 'scatterlist', 'refcount', 'sched', 'slab', 'wait', 'xarray',
                 'dma-buf', 'err', 'mutex'):
        (tmp / f'linux/{name}.h').touch()
    return src


def run(tmp):
    env = {'HOME': str(tmp), 'TMPDIR': str(tmp), 'PATH': '/usr/bin', 'LC_ALL': 'C'}
    src = prepare(tmp, env)
    for cc in ('gcc', 'clang'):
        print(f'{cc} with UBSan', flush=True)
        exe = tmp / f'dma-v2-{cc}'
        sp.run([cc, '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-O1', '-fsanitize=undefined',
                '-fno-sanitize-recover=all', '-I', tmp, '-I', src, HERE / 'dma-review-v2.c',
                '-o', exe], cwd=tmp, env=env, check=True)
        sp.run([exe], cwd=tmp, env=env, check=True, timeout=10)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='dma-v2-') as private:
        run(Path(private))
