"""Run the userspace ABI test and the modeled driver fixtures under saved ARM64 QEMU."""
import argparse
import hashlib
import os
import runpy
from pathlib import Path
import subprocess as sp
import tempfile


HERE = Path(__file__).resolve().parent
DRIVER = HERE.parents[1]
QEMU = 'dce64b2dc6b005485c7aa735a7ea39cb0006bf7e5badc28b324b2cd0c73d883f'
UAPI = '203c76d43129154049e207bd5a81d0871460a7b67ec1e64a3b31fc44ffc27f91'


def check(repo, tree, shared_refs):
    tools = repo / 'out/adb-build'
    sysroot = tools / 'sysroot'
    lib = sysroot / 'usr/lib'
    emulator = tools / 'qemu-aarch64-static'
    header = repo / 'out/tulip-lead/qseecom.h'
    for path, expected in ((emulator, QEMU), (header, UAPI)):
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise SystemExit(f'Unexpected digest for {path.name}')
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        temp = Path(tmp)
        env = dict(os.environ, TMPDIR=tmp)
        (temp / 'qseecom.h').write_bytes(header.read_bytes())

        def execute(name, source, includes):
            exe = temp / name
            sp.run(['clang', '--target=aarch64-linux-musl', f'--sysroot={sysroot}',
                    '-fuse-ld=lld', '-static', '-nostdlib', '-std=gnu11', '-O2',
                    '-Wall', '-Wextra', '-Werror', '-I', temp, '-I', includes,
                    lib / 'crt1.o', lib / 'crti.o', source, lib / 'libc.a', lib / 'libgcc.a',
                    lib / 'crtn.o', '-o', exe], check=True, cwd=temp, env=env)
            elf = exe.read_bytes()[:20]
            if elf[:6] != b'\x7fELF\x02\x01' or int.from_bytes(elf[18:20], 'little') != 183:
                raise SystemExit(f'Expected a little-endian AArch64 binary for {name}')
            print(f'Running {name} under qemu-aarch64-static', flush=True)
            sp.run([emulator, exe], cwd=temp, env=env, check=True, timeout=20)

        execute('abi', tree / 'tests/tulip-qseecom-abi.c', tree / 'compat/tulip')
        candidates = [DRIVER]
        if shared_refs:
            candidates.extend([HERE / 'shared-refs', HERE / 'cold'])
            execute('image-layout', HERE / 'cold/test-qseecom-image.c', HERE / 'cold')
            listener = HERE / 'listener'
            runpy.run_path(str(listener / 'check-host.py'))['prepare'](tree, temp)
            execute('listener', listener / 'fixture.c', tree / 'compat/tulip')
        for root in candidates:
            src = root / 'work/compat/tulip'
            kernel = DRIVER / 'kernel-work'
            def section(path, start, end='#endif'):
                text = path.read_text()
                pos = text.index(start)
                return text[pos:text.index(end, pos)]

            first = 'struct tulip_qsee_device {' if root == DRIVER else 'struct tulip_resident {'
            driver = section(src / 'tulip-qseecom.c', first, 'static const struct file_operations')
            # The modeled VFS always passes NULL to the unused release argument.
            release = 'static int tulip_release(struct inode *inode, struct file *file)\n{'
            if driver.count(release) != 1:
                raise SystemExit('Review the VFS fixture against the changed release callback')
            driver = driver.replace(release, release + '\n\tassert(inode == NULL);')
            (temp / 'bodies.h').write_text('\n'.join([
                section(src / 'qseecom-buffer.h', 'struct tulip_qsee_slot {'),
                section(kernel / 'include/linux/firmware/qcom/qcom_scm.h', '#define TULIP_KM_WINDOW'),
                section(kernel / 'drivers/firmware/qcom/qcom_scm.c', 'static void *tulip_pending;'),
                driver,
            ]))
            execute('driver-5b' if root == DRIVER else root.name, root / 'fixture.c', src)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repo', type=Path)
    parser.add_argument('--tree', type=Path, default=DRIVER / 'work')
    parser.add_argument('--shared-refs', action='store_true')
    args = parser.parse_args()
    check(args.repo.resolve(), args.tree.resolve(), args.shared_refs)
