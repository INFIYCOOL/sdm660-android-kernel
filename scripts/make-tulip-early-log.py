"""Wrap a verified Tulip retrofit init with a static USB printk launcher."""
import argparse
import gzip
import hashlib
import os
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


def retrofit_image(kernel_dir, sdk, dest):
    if kernel_dir is None:
        original = source.read_bytes()
        if digest(original) != 'cdf707b806d2fa3c96a71556ead309db7fb8c2a19961244f86ba1ff2a2d50a75':
            raise ValueError('Expected the original bf04c97 retrofit image')
        return original
    modules = runpy.run_path(str(tools / 'stage-tulip-early-modules.py'))
    modules['verify_artifact'](kernel_dir, ('sdm636-xiaomi-tulip-shenchao.dtb',))
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        base = Path(tmp) / 'retrofit.img'
        env = os.environ.copy()
        env.pop('TULIP_FSTAB', None)
        subprocess.run(['bash', tools / 'make-tulip-android-image.sh', kernel_dir,
                        sdk, base, 'retrofit', 'system'], env=env, check=True)
        return base.read_bytes()


def build(compiler, dest, qcom_vendor, original, refresh=False):
    cmdline, kernel, rd = payload(original)
    sources = [repo / 'tests/tulip-early-log/init.c']
    if refresh:
        # Replace only the previous launcher. Never wrap it a second time.
        if digest(original) != 'd18fb2f76e48896256eaf80dc39644148cecace4e996ca43e13cbd603db321bc':
            raise ValueError('Expected the original 4b94c34 read-only casefold diagnostic')
        sources.append('-DTULIP_QCOM')
    else:
        cmdline = cmdline.replace('console=tty0', 'console=ttyGS0 console=tty0', 1)
    if qcom_vendor and not refresh:
        # Select the ramdisk fstab before switch_root and vendor's qcom files afterwards.
        cmdline = cmdline.replace('androidboot.hardware=tulip',
                                  'androidboot.hardware=qcom androidboot.fstab_suffix=tulip')
        # ueventd computes SELinux labels from its own path list before any
        # userspace symlink can participate in the lookup.
        kernel, cmdline = runpy.run_path(str(tools / 'tulip-vendor-dtb.py'))['adapt'](kernel, cmdline)
        sources.append('-DTULIP_QCOM')
    sources.append(f'-DTULIP_KERNEL_ID="{digest(kernel)[:16]}"')
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        work = Path(tmp)
        launcher = work / 'init'
        subprocess.run([compiler, '-static', '-Os', '-s', '-Wall', '-Wextra', '-Werror',
                        *sources, '-o', launcher], check=True)
        (work / 'kernel').write_bytes(kernel)
        (work / 'base.cpio').write_bytes(gzip.decompress(rd))
        # Let libarchive copy special device nodes without extracting them on the PC.
        create = ['bsdtar', '--format=newc', '--uid', '0', '--gid', '0', '-cf']
        edit = ['--exclude=init'] if refresh else ['-s', ',^init$,init.aosp,']
        subprocess.run([*create, 'android.cpio', *edit, '@base.cpio'],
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

        expected = [(b'init.aosp' if name == b'init' else name, mode, digest(content))
                    for name, mode, content in boot['ramdisk_entries'](rd)
                    if not (refresh and name == b'init')]
        expected.append((b'init', launcher.stat().st_mode, digest(launcher.read_bytes())))
        contents = [(name, mode, digest(content))
                    for name, mode, content in boot['ramdisk_entries'](actual)]
        if sorted(contents) != sorted(expected):
            raise ValueError('Changed Android ramdisk paths, modes or contents')
        if len(data) > 64 * 1024 * 1024:
            raise ValueError('Image exceeds the Tulip boot partition')
        with dest.open('xb') as f:
            f.write(data)
        print(digest(data), dest)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('--cc', default='aarch64-linux-gnu-gcc')
    parser.add_argument('--kernel-dir', type=Path, help='Verified Neutron artifact directory')
    parser.add_argument('--sdk-ramdisk', type=Path, help='AOSP API 36 r02 ARM64 ramdisk')
    parser.add_argument('--refresh-casefold', action='store_true',
                        help='Replace only the launcher in the pinned 4b94c34 diagnostic')
    parser.add_argument('--qcom-vendor', action='store_true',
                        help='Use Qualcomm vendor init with read-only eMMC and the legacy SDHCI path')
    args = parser.parse_args()
    if bool(args.kernel_dir) != bool(args.sdk_ramdisk):
        parser.error('--kernel-dir and --sdk-ramdisk must be used together')
    try:
        compiler = shutil.which(args.cc)
        if not compiler:
            raise ValueError('Missing ARM64 cross compiler')
        if args.refresh_casefold:
            if args.kernel_dir or args.qcom_vendor:
                parser.error('--refresh-casefold uses a fixed kernel, ramdisk and Qualcomm vendor mode')
            original = (source.parent.parent / '4b94c34/boot-tulip-qcom-casefold.img').read_bytes()
        else:
            original = retrofit_image(args.kernel_dir, args.sdk_ramdisk, args.image)
        build(str(Path(compiler).absolute()), args.image, args.qcom_vendor, original, args.refresh_casefold)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
