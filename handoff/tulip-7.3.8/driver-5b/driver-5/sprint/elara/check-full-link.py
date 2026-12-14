#!/usr/bin/env python3
"""Offline verification of full-link-after-ci-v2.patch. Run with python3 -I -B.

Uses the saved Unicode build config, real storage checker and LLVM ELF tools.
Only tiny freestanding test fixtures are compiled. Kbuild, Kconfig and the
Neutron installer are simulated in a temporary directory under this script.
"""

from pathlib import Path
import runpy
import shutil
import subprocess as sp
import tempfile

import yaml


HERE = Path(__file__).resolve().parent
V2 = runpy.run_path(str(HERE / 'check-ci-v2.py'))
PATCH = HERE / 'full-link-after-ci-v2.patch'
CONFIG = V2['PORT'] / 'out/tulip-dec13/unicode-kernel/sdm660_android_defconfig.built'
SCM = 'drivers/firmware/qcom/qcom_scm.o'
DRIVER = 'drivers/misc/tulip-qseecom.o'
OFF = '# CONFIG_TULIP_QSEECOM is not set'
ON = 'CONFIG_TULIP_QSEECOM=y'


def workflow(root):
    V2['prepare'](root)
    path = root / V2['WORKFLOW']
    original = path.read_bytes()
    git = ['git', 'apply', '--whitespace=error-all']
    for flags in (['--check'], [], ['--reverse', '--check']):
        sp.run([*git, *flags, PATCH], cwd=root, check=True)
    text = path.read_bytes()
    sp.run([*git, '--reverse', PATCH], cwd=root, check=True)
    if path.read_bytes() != original:
        raise AssertionError('Reverse replay changed v2')

    # Compare the full parsed workflow after removing only the intended additions.
    before = yaml.load(original, Loader=yaml.BaseLoader)
    after = yaml.load(text, Loader=yaml.BaseLoader)
    option = after['on']['workflow_dispatch']['inputs'].pop('full_link')
    job = after['jobs']['compile']
    build = job['steps'][-1]
    if (option['type'], option['default']) != ('boolean', 'false'):
        raise AssertionError(option)
    if build['env'].pop('FULL_LINK') != '${{ inputs.full_link }}':
        raise AssertionError('Incorrect input binding')
    if job['timeout-minutes'] != '${{ inputs.full_link && 90 || 30 }}':
        raise AssertionError('Incorrect job timeout')
    job['timeout-minutes'] = '30'
    script = build['run']
    build['run'] = script.split('\ncase "$FULL_LINK" in\n', 1)[0]
    if after != before:
        raise AssertionError('Unexpected changes to v2 workflow or object checks')
    sp.run(['bash', '-n'], input=script, text=True, check=True)
    print('PASS strict replay, exact restoration, YAML, default input, v2 prefix and Bash syntax')
    return script


def fixtures(root):
    # Only the checker uses these toy files. No kernel headers, code or makefiles.
    source = ('void tulip_ioctl(void) {}\nvoid tulip_km_version(void) {}\n'
              'void _start(void) {}\n')
    for name in ('good', 'wrong-arch', 'relocatable', 'no-driver', 'no-scm', 'data-symbol'):
        body = source
        if name == 'no-driver':
            body = body.replace('tulip_ioctl', 'unrelated_ioctl')
        if name == 'no-scm':
            body = body.replace('tulip_km_version', 'other_version')
        if name == 'data-symbol':
            body = body.replace('void tulip_ioctl(void) {}', 'int tulip_ioctl = 1;')
        arch = 'x86_64' if name == 'wrong-arch' else 'aarch64'
        flags = ['-c'] if name == 'relocatable' else ['-static', '-nostdlib', '-fuse-ld=lld']
        sp.run(['clang', f'--target={arch}-linux-gnu', '-ffreestanding', *flags,
                '-x', 'c', '-', '-o', name], cwd=root, text=True, input=body, check=True,
               env={'PATH': '/usr/bin', 'HOME': str(root), 'TMPDIR': str(root)})


MAKE = '''#!/bin/bash
set -eu
[[ $ARCH == arm64 && $LLVM == 1 && $PWD == "$RUNNER_TEMP/linux-clang" ]]
case "$*" in
  sdm660_android_defconfig)
    cmp arch/arm64/configs/sdm660_android_defconfig ../configs/sdm660_android_defconfig
    cp ../ordinary .config ;;
  olddefconfig)
    test -f requested
    if [[ $CASE != dropped ]]; then cp ../enabled .config; fi ;;
  "-j$(nproc) drivers/firmware/qcom/qcom_scm.o drivers/misc/tulip-qseecom.o")
    echo objects >> ../trace
    if [[ $CASE == object-error ]]; then exit 23; fi
    if [[ $CASE != missing-scm ]]; then echo fixture > "$2"; fi
    if [[ $CASE != missing-driver ]]; then echo fixture > "$3"; fi
    if [[ $CASE == stale ]]; then echo stale > vmlinux; fi ;;
  "-j$(nproc) vmlinux")
    echo link >> ../trace
    case $CASE in
      link-error) exit 24 ;;
      missing) exit 0 ;;
      empty) : > vmlinux ;;
      config-drift) cp ../ordinary .config; cp "$FIXTURES/good" vmlinux ;;
      *) cp "$FIXTURES/$CASE" vmlinux ;;
    esac ;;
  *) exit 99 ;;
esac
'''


def exercise(base, script, case, mode, status, trace):
    root = base / ('case-' + case)
    root.mkdir()
    tools = root / 'bin'
    tools.mkdir()
    # Never put host make, curl, git or an installer on the workflow PATH.
    for tool in ('bash', 'cp', 'cmp', 'grep', 'nproc', 'sha256sum', 'llvm-readelf', 'llvm-nm'):
        (tools / tool).symlink_to(shutil.which(tool))
    kernel = root / 'linux-clang'
    for folder in ('arch/arm64/configs', 'scripts', Path(SCM).parent, Path(DRIVER).parent):
        (kernel / folder).mkdir(parents=True)
    shutil.copytree(base / 'configs', root / 'configs')
    (root / 'scripts').mkdir()
    shutil.copyfile(base / 'scripts/check-tulip-storage.sh', root / 'scripts/check-tulip-storage.sh')
    (root / 'scripts/setup-neutron-clang.sh').write_text('[[ $1 == linux-clang ]]\n')
    config = kernel / 'scripts/config'
    config.write_text('#!/bin/bash\nset -e\n[[ $* == "--file .config -e TULIP_QSEECOM" ]]\n: > requested\n')
    config.chmod(0o700)
    make = root / 'neutron-clang/bin/make'
    make.parent.mkdir(parents=True)
    make.write_text(MAKE)
    make.chmod(0o700)
    saved = CONFIG.read_text()
    (root / 'ordinary').write_text(saved + '\n' + (ON if case == 'default-on' else OFF) + '\n')
    (root / 'enabled').write_text(saved + '\n' + ON + '\n')
    (root / 'trace').touch()
    env = {'PATH': str(tools), 'RUNNER_TEMP': str(root), 'TMPDIR': str(root),
           'FIXTURES': str(base), 'CASE': case, 'FULL_LINK': mode}
    proc = sp.run(['/bin/bash', '-e', '-c', script], env=env, cwd=root, text=True,
                  capture_output=True, timeout=15)
    calls = (root / 'trace').read_text().split()
    if proc.returncode != status or calls != trace.split():
        raise AssertionError((case, proc.returncode, calls, proc.stdout, proc.stderr))
    if status == 0 and not all(name in proc.stdout for name in (SCM, DRIVER)):
        raise AssertionError('Missing object hashes')
    if case == 'good' and not all(item in proc.stdout for item in ('tulip_ioctl', 'tulip_km_version', '  vmlinux')):
        raise AssertionError('Missing link evidence')
    print('PASS', case)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        script = workflow(base)
        fixtures(base)
        exercise(base, script, 'ordinary-mode', 'false', 0, 'objects')
        exercise(base, script, 'invalid-input', 'yes', 1, 'objects')
        for case in ('default-on', 'dropped'):
            exercise(base, script, case, 'true', 1, '')
        for case in ('object-error', 'missing-scm', 'missing-driver', 'stale'):
            exercise(base, script, case, 'true', 23 if case == 'object-error' else 1, 'objects')
        for case in ('good', 'link-error', 'missing', 'empty', 'config-drift', 'wrong-arch',
                     'relocatable', 'no-driver', 'no-scm', 'data-symbol'):
            status = {'good': 0, 'link-error': 24}.get(case, 1)
            exercise(base, script, case, 'true', status, 'objects link')
