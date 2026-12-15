"""Exercise the actual ioctl and SCM bodies against isolated host fixtures."""
from pathlib import Path
import os
import argparse
import shutil
import subprocess as sp
import tempfile

root = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--live', type=Path, help='test the current repository patch and driver instead of the archived pair')
args = parser.parse_args()
repo = args.live.resolve() if args.live else None
os.chdir(root)
src = (repo or Path('work')) / 'compat/tulip'
driver = (src/'tulip-qseecom.c').read_text()
buffer = (src/'qseecom-buffer.h').read_text()

def section(text, start, end):
    a = text.index(start)
    return text[a:text.index(end, a)]

with tempfile.TemporaryDirectory(dir=root) as tmp:
    os.environ['TMPDIR'] = tmp
    path = Path(tmp)
    kernel = root.parents[2] / 'kernel-work'
    flags = []
    if repo:
        kernel = path / 'kernel'
        shutil.copytree(root.parents[2] / 'kernel-base', kernel)
        sp.run(['git', 'apply', '--whitespace=error-all', repo / 'patches/0018-misc-tulip-qseecom.patch'],
               cwd=kernel, check=True, env=dict(os.environ, GIT_CEILING_DIRECTORIES=tmp))
        flags.append('-DTEST_PENDING_TRANSPORT')
    scm = (kernel/'drivers/firmware/qcom/qcom_scm.c').read_text()
    header = (kernel/'include/linux/firmware/qcom/qcom_scm.h').read_text()
    (path/'bodies.h').write_text('\n'.join([
        section(buffer, 'struct tulip_qsee_slot {', '#endif'),
        section(header, '#define TULIP_KM_WINDOW', '#endif'),
        section(scm, 'static void *tulip_pending;', '#endif'),
        section(driver, 'struct tulip_resident {', 'static const struct file_operations'),
    ]))
    for cc in ('gcc', 'clang'):
        exe = path/cc
        sp.run([cc, *flags, '-O1', '-std=gnu11', '-Wall', '-Werror', '-fsanitize=undefined',
                '-fno-sanitize-recover=all', '-I'+tmp, '-I'+str(src),
                'fixture.c', '-o', exe], check=True)
        sp.run([exe], check=True)
