"""Offline userspace checks of the reviewed cold and listener snapshots."""
import os
from pathlib import Path
import hashlib
import re
import shutil
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
ROWAN = HERE.parent / 'rowan'
DRIVER = HERE.parents[1]
COLD = ROWAN / 'cold'
REF = Path(os.environ.get('TULIP_PORT') or HERE.parents[5]) / 'out/tulip-lead/refs'
MAP = ROWAN / 'listener/qseecom-listener-map.h'
PATCH = COLD / 'stage-after-shared-refs.patch'


def declarations():
    text = (REF / 'dma-buf.h').read_text()
    result = []
    for name in ('get', 'put', 'attach', 'detach', 'map_attachment_unlocked',
                 'unmap_attachment_unlocked', 'begin_cpu_access', 'end_cpu_access',
                 'vmap_unlocked', 'vunmap_unlocked'):
        match = re.search(r'^(?:struct (?:dma_buf|dma_buf_attachment|sg_table) \*\s*|int |void )'
                          + 'dma_buf_' + name + r'\([^;]+?\);', text, re.M)
        if not match:
            raise ValueError(name)
        result.append(match.group())
    return '\n'.join(result)


def run(tmp):
    env = {'PATH': '/usr/bin', 'TMPDIR': str(tmp), 'HOME': str(tmp)}
    for path in (PATCH, MAP, REF / 'dma-buf.h', REF / 'drivers_dma-buf_dma-buf.c', REF / 'system_heap.c'):
        print(path.name, hashlib.sha256(path.read_bytes()).hexdigest(), flush=True)
    # Replay on private copies. Only compile userspace test programs.
    shutil.copytree(ROWAN / 'shared-refs/work/compat', tmp / 'compat')
    prepare = tmp / 'scripts/prepare-kernel.sh'
    prepare.parent.mkdir()
    prepare.write_bytes((DRIVER / 'work/scripts/prepare-kernel.sh').read_bytes())
    prepare.chmod(0o755)
    for flags in (['--check'], [], ['--reverse', '--check']):
        sp.run(['git', 'apply', '--whitespace=error-all', *flags, PATCH], cwd=tmp, check=True, env=env)
    src = tmp / 'compat/tulip'
    for name in ('tulip-qseecom.c', 'qseecom-image.h'):
        if (src / name).read_bytes() != (COLD / 'work/compat/tulip' / name).read_bytes():
            raise ValueError(name)
    sp.run(['bash', '-n', prepare], env=env, check=True)
    shutil.copyfile(MAP, src / MAP.name)
    shutil.copyfile(DRIVER / 'work/compat/tulip/qseecom-listener.h', src / 'qseecom-listener.h')
    for header in ('scatterlist', 'refcount', 'sched', 'slab', 'wait', 'xarray', 'dma-buf', 'err', 'mutex'):
        (tmp / 'linux').mkdir(exist_ok=True)
        (tmp / f'linux/{header}.h').touch()
    (tmp / 'api.h').write_text(declarations() + '\n')
    driver = (src / 'tulip-qseecom.c').read_text()
    start = driver.index('static int tulip_stage_image(')
    (tmp / 'stage.h').write_text(driver[start:driver.index('static int tulip_lookup(', start)])
    for compiler in ('gcc', 'clang'):
        print(compiler, flush=True)
        sp.run([compiler, '-std=gnu11', '-O1', '-Wall', '-Wextra', '-Werror',
                '-fsanitize=undefined', '-fno-sanitize-recover=all', '-I', tmp, '-I', src,
                HERE / 'dma-review.c', '-o', 'model'], cwd=tmp, check=True, env=env)
        sp.run([tmp / 'model'], cwd=tmp, env=env, check=True, timeout=10)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as private:
        run(Path(private))
