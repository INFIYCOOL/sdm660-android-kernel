#!/usr/bin/env python3
"""Offline CI command fixtures. No kernel source, Kbuild or module loading."""
import gzip
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
CHECK = HERE.parents[6] / 'tests/check-gated-modules.sh'
DEVICE = Path('android/device/generic/sdm660/tulip')
RELEASE = '7.3.8-sdm660+'
MAGIC = RELEASE + ' SMP preempt mod_unload modversions aarch64'
TRAILER = b'\0' * 12 + b'~Module signature appended~\n'

MAKE = r'''#!/bin/bash
set -euo pipefail
[[ $PWD == "$TMPDIR/linux-clang" && $ARCH == arm64 && $LLVM == 1 ]]
case "$*" in
  '-s kernelrelease') echo "$RELEASE" ;;
  "-j$(nproc) Image.gz modules")
    if [[ $CASE == build-error ]]; then exit 23; fi
    cp ../image.gz arch/arm64/boot/Image.gz
    cp ../symvers Module.symvers
    echo synthetic > modules.order ;;
  INSTALL_MOD_PATH=*/install\ modules_install)
    if [[ $CASE == install-error ]]; then exit 24; fi
    if [[ $CASE == drift ]]; then echo '# changed' >> .config; fi
    dir=${1#INSTALL_MOD_PATH=}/lib/modules/$RELEASE
    mkdir -p "$dir"
    cp -r ../payload/. "$dir/" ;;
  *) echo "Unexpected build command $*" >&2; exit 99 ;;
esac
'''


def fixture(base, port):
    tools = base / 'bin'
    tools.mkdir()
    # No real make in the fixture PATH. All kmod operations use private files.
    for tool in ('bash', 'cat', 'cmp', 'cp', 'depmod', 'grep', 'mkdir', 'mktemp', 'modinfo',
                 'modprobe', 'nproc', 'python3', 'rm', 'sha256sum', 'tar', 'zstd'):
        (tools / tool).symlink_to(shutil.which(tool))
    (tools / 'make').write_text(MAKE)
    (tools / 'make').chmod(0o700)
    device = base / DEVICE
    device.mkdir(parents=True)
    for name in ('modules.all', 'modules.early', 'init.modules.rc'):
        shutil.copyfile(port / DEVICE / name, device / name)
    scripts = base / 'scripts'
    scripts.mkdir()
    for name in ('check-tulip-storage.sh', 'check-tulip-modules.py', 'stage-tulip-early-modules.py'):
        shutil.copyfile(port / 'scripts' / name, scripts / name)
    config = (port / 'out-73/sdm660_android_defconfig.built').read_text()
    # Supply newer project options missing from the earlier saved configuration.
    for name in ('F2FS_FS_SECURITY', 'UNICODE', 'TULIP_QSEECOM', 'CPUSETS_V1', 'USERFAULTFD', 'DM_VERITY_FEC'):
        config = re.sub(rf'^(?:# )?CONFIG_{name}(?:=| ).*\n', '', config, flags=re.M)
        config += f'CONFIG_{name}=y\n'
    kernel = base / 'linux-clang'
    (kernel / 'arch/arm64/boot').mkdir(parents=True)
    (kernel / 'vmlinux').write_bytes(b'linked fixture')
    (base / 'image.gz').write_bytes(gzip.compress(b'fixture\0' + MAGIC.encode() + b'\0'))
    (base / 'symvers').write_text('0x12345678\tmodule_layout\tvmlinux\tEXPORT_SYMBOL\t\n'
                                  '0x12345679\tsample_export\tvmlinux\tEXPORT_SYMBOL\t\n')
    payload = base / 'payload'
    modules = payload / 'kernel'
    modules.mkdir(parents=True)
    names = (device / 'modules.all').read_text().split()
    (payload / 'modules.order').write_text(''.join(f'kernel/{n}.ko\n' for n in names))
    (payload / 'modules.builtin').write_text('kernel/drivers/misc/tulip-qseecom.ko\n')
    (payload / 'modules.builtin.modinfo').write_bytes(b'tulip_qseecom.license=GPL\0')
    # A tiny data-only ELF with metadata and version entries. No kernel instructions.
    asm = f'''.section .modinfo,"a"
.asciz "name=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
.asciz "vermagic={MAGIC} "
.section __versions,"a"
.quad 0x12345678
.asciz "module_layout"
.zero 42
.quad 0x12345679
.asciz "sample_export"
.zero 42
'''
    env = {'PATH': '/usr/bin', 'HOME': str(base), 'TMPDIR': str(base)}
    sp.run(['clang', '--target=aarch64-linux-gnu', '-x', 'assembler', '-c', '-', '-o', 'metadata.o'],
           env=env, cwd=base, input=asm, text=True, check=True)
    elf = (base / 'metadata.o').read_bytes() + TRAILER
    for name in names:
        data = elf.replace(b'x' * 32, name.replace('-', '_').encode().ljust(32, b'\0'))
        if name == 'qcom-rng':
            data = sp.check_output(['zstd', '-q', '-c'], input=data, cwd=base, env=env)
            (modules / (name + '.ko.zst')).write_bytes(data)
        else:
            (modules / (name + '.ko')).write_bytes(data)
    env.update(PATH=str(tools), ARCH='arm64', LLVM='1', FULL_LINK='true', RELEASE=RELEASE,
               RUNNER_TEMP=str(base))
    return env, config


def exercise(base, env, config, case, expected, status=1):
    kernel = base / 'linux-clang'
    image = kernel / 'arch/arm64/boot/Image.gz'
    image.unlink(missing_ok=True)
    target = base / 'payload/kernel/qcom_smgr_pressure.ko'
    contents = target.read_bytes()
    if case == 'stale':
        image.touch()
    if case == 'built-in':
        config = config.replace('CONFIG_QRTR_SMD=y', 'CONFIG_QRTR_SMD=m')
    if case == 'encryption':
        config = config.replace('CONFIG_FS_ENCRYPTION=y', 'CONFIG_FS_ENCRYPTION=m')
    if case == 'selinux':
        config = config.replace('CONFIG_SECURITY_SELINUX=y', '# CONFIG_SECURITY_SELINUX is not set')
    (kernel / '.config').write_text(config)
    edits = {
        'vermagic': (target, contents.replace(b'SMP preempt', b'SMP invalid')),
        'wrong-release': (target, contents.replace(RELEASE.encode(), b'7.3.7-sdm660+')),
        'unsigned': (target, contents[:-len(TRAILER)]),
        'crc': (target, contents.replace(b'\x79\x56\x34\x12', b'\x80\x56\x34\x12')),
        'missing': (target, None),
        'lists': (base / DEVICE / 'modules.all', b'only-one\n'),
        'early': (base / DEVICE / 'modules.early', b'qcom-rng\n'),
        'init': (base / DEVICE / 'init.modules.rc', b'on post-fs\n'),
        'image': (base / 'image.gz', gzip.compress(b'wrong kernel\0')),
        'metadata': (base / 'payload/modules.builtin', None),
    }
    if case in edits:
        path, data = edits[case]
        original = path.read_bytes()
        if data is None:
            path.unlink()
        else:
            path.write_bytes(data)
    proc = sp.run(['bash', CHECK], env=dict(env, CASE=case, FULL_LINK='false' if case == 'off' else 'true'),
                  cwd=kernel, text=True, capture_output=True, timeout=40)
    if case in edits:
        path.write_bytes(original)
    if (proc.returncode != status or expected not in proc.stdout + proc.stderr or
            ('PASS Tulip gated' in proc.stdout) != (status == 0) or list(base.glob('tulip-gated.*'))):
        raise AssertionError((case, proc.returncode, proc.stdout, proc.stderr))
    print('PASS', case, flush=True)


if __name__ == '__main__':
    port = Path(sys.argv[1]).resolve()
    sp.run(['bash', '-n', CHECK], check=True)
    with tempfile.TemporaryDirectory(dir=HERE, prefix='module-fixture-') as private:
        base = Path(private)
        env, config = fixture(base, port)
        exercise(base, env, config, 'good', 'Verified 92 Tulip modules, 17 early, 184 symbol versions', 0)
        exercise(base, env, config, 'build-error', '', 23)
        exercise(base, env, config, 'install-error', '', 24)
        for case, expected in [('off', 'expected FULL_LINK'), ('stale', 'pre-existing Image.gz'),
                               ('built-in', 'required CONFIG_QRTR_SMD=y'), ('encryption', 'CONFIG_FS_ENCRYPTION=y'),
                               ('selinux', 'required CONFIG_SECURITY_SELINUX=y'), ('lists', 'modules.all: FAILED'),
                               ('early', 'modules.early: FAILED'), ('init', 'post-fs modprobe'),
                               ('drift', 'configuration changed'), ('metadata', 'missing installed modules'),
                               ('missing', 'missing modules: qcom_smgr_pressure'), ('image', 'kernel image lacks'),
                               ('wrong-release', 'does not match ' + RELEASE), ('vermagic', 'vermagic mismatch'),
                               ('crc', 'incompatible symbol sample_export'), ('unsigned', 'missing signature trailer')]:
            exercise(base, env, config, case, expected)
