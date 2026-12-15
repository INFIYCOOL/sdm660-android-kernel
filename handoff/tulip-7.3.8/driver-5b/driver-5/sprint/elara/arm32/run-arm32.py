#!/usr/bin/env python3
"""Cross-link the Tulip ABI test for ARMv7 hard-float and run it under qemu-arm."""
import argparse
import hashlib
from pathlib import Path
import platform
import re
import struct
import subprocess as sp
import tempfile


HERE = Path(__file__).resolve().parent
UAPI = '203c76d43129154049e207bd5a81d0871460a7b67ec1e64a3b31fc44ffc27f91'
ALPINE = 'https://dl-cdn.alpinelinux.org/alpine/v3.22/'
PACKAGES = {
    'main/armv7/musl-dev-1.2.5-r13.apk': '64cb621ca0ccf1cff50689a4bdde97a28204433c0c3ae70d590a71b99cb61e60',
    'main/armv7/linux-headers-6.14.2-r0.apk': '4bc6864f71361fb15a1ca2d96d217343c0e84f2e5dce6518ed84b3f694c0e9df',
    'main/armv7/compiler-rt-20.1.8-r0.apk': 'f59c05d9203be1b7ee2697ec3991b751d2e7af3b2952504995d144f8dfa34483',
    'community/x86_64/qemu-arm-10.0.0-r1.apk': '42aa2cafb0932e1e944b335600d012a41d06befcf077e425dec649454b20ebd1',
}
EXPECTED = [
    'PASS Xiaomi 32-bit modified-fd command and reply layouts and offsets',
    'PASS QSEECom single-span bounds for 32-bit and 64-bit transport addresses',
    'PASS Xiaomi 4.19 32-bit APP_LOADED_QUERY return and copyout rules',
    'PASS Xiaomi 4.19 32-bit UNLOAD_APP local client release',
    'PASS Xiaomi 4.19 QSEECom 32-bit layout and bounded shared buffers',
]


def verified(path, expected):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise SystemExit(f'SHA-256 mismatch for {path.name}')
    return data


def check_elf(image):
    if image[:7] != b'\x7fELF\x01\x01\x01' or struct.unpack_from('<HH', image, 16) != (2, 40):
        raise SystemExit('Expected a little-endian ELF32 ARM executable')
    flags, _, stride, count = struct.unpack_from('<IHHH', image, 36)
    offset = struct.unpack_from('<I', image, 28)[0]
    if flags & 0xff000600 != 0x05000400 or stride != 32 or not count:
        raise SystemExit('Expected ARM EABI5 hard-float program headers')
    types = {struct.unpack_from('<I', image, offset + i * stride)[0] for i in range(count)}
    if 1 not in types or types.intersection({2, 3}):
        raise SystemExit('Expected static executable without PT_INTERP or PT_DYNAMIC')


def execute(args, root):
    env = {'PATH': '/usr/bin:/bin', 'HOME': str(root), 'TMPDIR': str(root), 'LC_ALL': 'C',
           'GIT_NO_LAZY_FETCH': '1', 'GIT_ALLOW_PROTOCOL': ''}

    def output(*cmd, cwd=root, **kwargs):
        return sp.check_output(cmd, env=env, cwd=cwd, timeout=90, **kwargs)

    def git(*cmd):
        return output('git', '--no-optional-locks', *cmd, cwd=args.repo)

    header = args.uapi or args.repo / 'out/tulip-lead/qseecom.h'
    (root / 'qseecom.h').write_bytes(verified(header, UAPI))
    commit = git('rev-parse', '--verify', '--end-of-options', args.ref + '^{commit}').decode().strip()
    print('Source', commit, 'UAPI', UAPI, flush=True)
    for name in ('tests/tulip-qseecom-abi.c', 'tests/tulip-qseecom-unload.h',
                 'compat/tulip/qseecom-abi.h', 'compat/tulip/qseecom-modfd.h'):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(git('show', commit + ':' + name))
    # Match tests/test-tulip-qseecom.sh without running its host or ARM64 builds.
    driver = git('show', commit + ':compat/tulip/tulip-qseecom.c').decode()
    sections = []
    starts = [r'struct tulip_qsee_file \{', r'static void tulip_drop_client\(',
              r'static bool tulip_keymaster\(', r'static int tulip_dispatch\(',
              r'static long tulip_ioctl\(']
    if 'struct tulip_resident {' in driver:
        starts[1:1] = [r'static struct tulip_resident \*tulip_resident_get\(',
                       r'static void tulip_resident_put\(']
        starts[:0] = [r'struct tulip_resident \{', r'struct tulip_qsee_device \{']
    for start in starts:
        matches = re.findall('^' + start + r'.*?^\};?$', driver, re.M | re.S)
        if len(matches) != 1:
            raise SystemExit(f'Review the dispatch extraction boundary for {start}')
        sections.append(matches[0])
    (root / 'tulip-dispatch.h').write_text('\n'.join(sections) + '\n')

    for rel, digest in PACKAGES.items():
        archive = root / Path(rel).name
        if args.packages:
            archive.write_bytes(verified(args.packages / archive.name, digest))
        else:
            output('curl', '-q', '--fail', '--silent', '--show-error', '--proto', '=https',
                   '--max-time', '60', '-o', archive, ALPINE + rel)
            verified(archive, digest)
        output('bsdtar', '-xf', archive, 'usr')
    lib = root / 'usr/lib'
    builtins = lib / 'llvm20/lib/clang/20/lib/armv7-alpine-linux-musleabihf/libclang_rt.builtins-armhf.a'
    qemu = root / 'usr/bin/qemu-arm'
    for tool in ('clang', 'ld.lld', qemu):
        print(output(tool, '--version').decode().splitlines()[0], flush=True)
    exe = root / 'abi-arm32'
    output('clang', '--target=armv7-linux-musleabihf', '-mfpu=vfpv3-d16', f'--sysroot={root}',
           '-static', '-nostdlib', '-fuse-ld=lld', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
           '-O2', '-DTULIP_TEST_DISPATCH', '-I.', lib / 'crt1.o', lib / 'crti.o',
           'tests/tulip-qseecom-abi.c', lib / 'libc.a', builtins, lib / 'crtn.o', '-o', exe)
    image = exe.read_bytes()
    check_elf(image)
    print('Static ARM ELF32 EABI5 hard-float SHA-256', hashlib.sha256(image).hexdigest(), flush=True)
    lines = output(qemu, '-cpu', 'cortex-a15', exe).decode().splitlines()
    print(*lines, sep='\n')
    if lines != EXPECTED:
        raise SystemExit('Unexpected ARM32 ABI results')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repo', type=Path, help='local port Git repository')
    parser.add_argument('--ref', default='HEAD', help='local branch or commit (default HEAD)')
    parser.add_argument('--uapi', type=Path, help='saved Xiaomi qseecom.h (default REPO/out/tulip-lead/qseecom.h)')
    parser.add_argument('--packages', type=Path, help='offline directory containing the four pinned APKs')
    args = parser.parse_args()
    if platform.system() != 'Linux' or platform.machine() != 'x86_64':
        raise SystemExit('This qemu-arm package requires an x86_64 Linux host')
    with tempfile.TemporaryDirectory(dir=HERE, prefix='armv7-') as private:
        execute(args, Path(private))
