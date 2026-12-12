"""Wrap the verified bf04c97 Tulip retrofit init with a static USB printk launcher."""
import argparse
import gzip
import hashlib
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile

repo = Path(__file__).resolve().parents[1]
tools = repo / 'scripts'
boot = runpy.run_path(str(tools / 'verify-bootimg.py'))
source = repo / 'handoff/tulip-7.3.8/bf04c97/boot-tulip-shenchao-7.3.8-bf04c97-retrofit.img'


def payload(image):
    h = boot['parse_header'](image)
    start = h['ramdisk_offset']
    rd = image[start:start + h['ramdisk_size']]
    boot['verify_test_init'](rd)
    return h['cmdline'], image[h['page']:h['page'] + h['kernel_size']], rd


def digest(data):
    return hashlib.sha256(data).hexdigest()


def build(compiler, dest, qcom_vendor):
    original = source.read_bytes()
    if digest(original) != 'cdf707b806d2fa3c96a71556ead309db7fb8c2a19961244f86ba1ff2a2d50a75':
        raise ValueError('Expected the original bf04c97 retrofit image')
    cmdline, kernel, rd = payload(original)
    cmdline = cmdline.replace('console=tty0', 'console=ttyGS0 console=tty0', 1)
    sources = [repo / 'tests/tulip-early-log/init.c']
    if qcom_vendor:
        # Select the ramdisk fstab before switch_root and vendor's qcom files afterwards.
        cmdline = cmdline.replace('androidboot.hardware=tulip',
                                  'androidboot.hardware=qcom androidboot.fstab_suffix=tulip')
        sources.extend(['-DTULIP_QCOM', repo / 'tests/tulip-early-log/qcom.c'])
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        work = Path(tmp)
        launcher = work / 'init'
        subprocess.run([compiler, '-static', '-Os', '-s', '-Wall', '-Wextra', '-Werror',
                        *sources, '-o', launcher], check=True)
        (work / 'kernel').write_bytes(kernel)
        (work / 'base.cpio').write_bytes(gzip.decompress(rd))
        # Let libarchive copy special device nodes without extracting them on the PC.
        create = ['bsdtar', '--format=newc', '--uid', '0', '--gid', '0', '-cf']
        subprocess.run([*create, 'android.cpio', '-s', ',^init$,init.aosp,', '@base.cpio'],
                       cwd=work, check=True)
        subprocess.run([*create, 'log.cpio', '@android.cpio', 'init'], cwd=work, check=True)
        packed = gzip.compress((work / 'log.cpio').read_bytes(), mtime=0)
        (work / 'rd.gz').write_bytes(packed)
        subprocess.run([sys.executable, tools / 'pack-bootimg.py', '--kernel', 'kernel',
                        '--ramdisk', 'rd.gz', '--cmdline', cmdline, '-o', 'log.img'], cwd=work, check=True)
        data = (work / 'log.img').read_bytes()
        args, actual_kernel, actual = payload(data)
        if args != cmdline or actual_kernel != kernel or actual != packed:
            raise ValueError('Boot image payload mismatch')

        def entries(archive):
            return subprocess.check_output(['bsdtar', '-tf', '-'], input=archive).splitlines()

        def read(archive, name):
            return subprocess.check_output(['bsdtar', '-xOf', '-', name], input=archive)

        if sorted(entries(actual)) != sorted(entries(rd) + [b'init.aosp']):
            raise ValueError('Unexpected change in ramdisk paths')
        if read(actual, 'init') != launcher.read_bytes():
            raise ValueError('Missing early launcher')
        for name in entries(rd):
            if name == b'init' or name.startswith((b'first_stage_ramdisk/', b'lib/')):
                if read(rd, name) != read(actual, b'init.aosp' if name == b'init' else name):
                    raise ValueError(f'Changed Android ramdisk file: {name}')
        with dest.open('xb') as f:
            f.write(data)
        print(digest(data), dest)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('--cc', default='aarch64-linux-gnu-gcc')
    parser.add_argument('--qcom-vendor', action='store_true',
                        help='Use Qualcomm vendor init with read-only eMMC and the legacy SDHCI path')
    args = parser.parse_args()
    try:
        compiler = shutil.which(args.cc)
        if not compiler:
            raise ValueError('Missing ARM64 cross compiler')
        build(str(Path(compiler).absolute()), args.image, args.qcom_vendor)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
