"""Exercise the actual ioctl and SCM bodies against isolated host fixtures."""
from pathlib import Path
import os
import subprocess as sp
import tempfile

root = Path(__file__).resolve().parent
os.chdir(root)
src = Path('work/compat/tulip')
kernel = root.parents[2] / 'kernel-work'
scm = (kernel/'drivers/firmware/qcom/qcom_scm.c').read_text()
header = (kernel/'include/linux/firmware/qcom/qcom_scm.h').read_text()
driver = (src/'tulip-qseecom.c').read_text()
buffer = (src/'qseecom-buffer.h').read_text()

def section(text, start, end):
    a = text.index(start)
    return text[a:text.index(end, a)]

with tempfile.TemporaryDirectory(dir=root) as tmp:
    os.environ['TMPDIR'] = tmp
    path = Path(tmp)
    (path/'bodies.h').write_text('\n'.join([
        section(buffer, 'struct tulip_qsee_slot {', '#endif'),
        section(header, '#define TULIP_KM_WINDOW', '#endif'),
        section(scm, 'static void *tulip_pending;', '#endif'),
        section(driver, 'struct tulip_resident {', 'static const struct file_operations'),
    ]))
    for cc in ('gcc', 'clang'):
        exe = path/cc
        for test in ('test-qseecom-image.c', 'test-cmnlib.c', 'fixture.c'):
            sp.run([cc, '-O1', '-std=gnu11', '-Wall', '-Werror', '-fsanitize=undefined',
                    '-fno-sanitize-recover=all', '-I'+tmp, '-I'+str(src), test, '-o', exe], check=True)
            sp.run([exe], check=True)
