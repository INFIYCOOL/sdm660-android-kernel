#!/usr/bin/env python3
"""Run python3 -B check-ci-v2.py [port-root] with PyYAML, GCC, Clang and the saved UAPI.

Replays Rowan's driver-5b and ci-v2 on private copies of cba306f files.
Strict nested kernel replay is separate in sprint/verify.py.
Runs the native ABI test, then exercises
the workflow ABI step with simulated cross-compilers and emulators. No apt,
downloads, kernel preparation or kernel compilation.
"""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import yaml

HERE = Path(__file__).resolve().parent
CANDIDATE = HERE.parent / 'rowan/driver-5b-from-cba306f.patch'
PORT = Path(sys.argv[1] if len(sys.argv) > 1 else
            os.environ.get('TULIP_PORT', HERE.parents[5])).resolve()
HEADER = PORT / 'out/tulip-lead/qseecom.h'
WORKFLOW = '.github/workflows/check-tulip-qseecom.yml'
ABI = 'tests/test-tulip-qseecom.sh'
TOOLS = ['arm-linux-gnueabihf-gcc', 'aarch64-linux-gnu-gcc', 'qemu-arm', 'qemu-aarch64']
PACKAGES = {'gcc-arm-linux-gnueabihf', 'gcc-aarch64-linux-gnu', 'libc6-dev-armhf-cross',
            'libc6-dev-arm64-cross', 'qemu-user', 'build-essential', 'curl'}


def check(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def prepare(root):
    check(HEADER.is_file(), f'Missing offline header {HEADER}')
    for name in (ABI, 'tests/tulip-qseecom-abi.c', 'compat/tulip/qseecom-abi.h',
                 'compat/tulip/qseecom-buffer.h', 'compat/tulip/qseecom-modfd.h',
                 'scripts/prepare-kernel.sh',
                 'scripts/setup-neutron-clang.sh', 'scripts/check-tulip-storage.sh',
                 'configs/sdm660_android_defconfig'):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(subprocess.check_output(
            ['git', '--no-optional-locks', 'show', 'cba306f:' + name], cwd=PORT))
        if name.endswith('.sh'):
            path.chmod(0o755)
    patch = HERE / 'ci-v2.patch'
    strict = ['git', 'apply', '--whitespace=error-all']
    subprocess.run([*strict, '--check', patch], cwd=root, check=True)
    # Only the outer patch wraps space-prefixed, tab-indented diff context.
    subprocess.run(['git', '-c', 'core.whitespace=-space-before-tab', 'apply',
                    '--whitespace=error-all', CANDIDATE], cwd=root, check=True)
    prepare_script = (root / 'scripts/prepare-kernel.sh').read_text()
    for name in ('tulip-qseecom.c', 'qseecom-abi.h', 'qseecom-buffer.h', 'qseecom-modfd.h'):
        path = Path('compat/tulip') / name
        check(name in prepare_script, f'Missing staging input {path}')
        check((root / path).read_bytes() == (HERE.parents[1] / 'work' / path).read_bytes(),
              f'{path} differs from the reviewed driver-5b fixture')
    print('PASS', CANDIDATE.name, 'and four staging inputs')
    for flags in (['--check'], [], ['--reverse', '--check']):
        subprocess.run([*strict, *flags, patch], cwd=root, check=True)

    text = (root / WORKFLOW).read_text()
    doc = yaml.load(text, Loader=yaml.BaseLoader)
    check(list(doc['on']) == ['workflow_dispatch'], 'unexpected trigger')
    check(doc['permissions'] == {'contents': 'read'}, 'unexpected permissions')
    check(list(doc['jobs']) == ['compile'], 'unexpected jobs')
    steps = doc['jobs']['compile']['steps']
    checkout, fresh, install, abi, stage, build = steps
    check(checkout['uses'] == 'actions/checkout@v4' and
          checkout['with']['persist-credentials'] == 'false', 'checkout settings')
    for step in steps[1:]:
        subprocess.run(['bash', '-n'], input=step['run'], text=True, check=True)
        check('continue-on-error' not in step and 'if' not in step, 'optional gate')
    for path in [root / ABI, *(root / 'scripts').glob('*.sh')]:
        subprocess.run(['bash', '-n', path], check=True)
    packages = install['run'].split('apt-get install -y', 1)[1].split()
    check(PACKAGES.issubset(packages), PACKAGES.difference(packages))
    check(f'bash {ABI} --arm' in abi['run'], 'missing ABI test')
    # Reuse v1 coverage for all unaffected steps, including both object checks.
    prior = (HERE / 'driver-5-compile-from-cba306f.patch').read_text().splitlines(True)
    v1 = yaml.load(''.join(line[1:] for line in prior[5:]), Loader=yaml.BaseLoader)
    old = v1['jobs']['compile']['steps']
    check([fresh, stage, build] == [old[1], old[3], old[4]], 'changed object gate')
    print('PASS patch replay, YAML, Bash, ABI dependencies and unchanged v1 object gate')
    return abi['run']


# Trace actual invocations by the pinned shell test. Each stub checks the file it
# produces or receives so the two simulated targets cannot be swapped or skipped.
STUB = '''#!/bin/bash
set -eu
tool=${0##*/}
echo "$tool" >> "$TRACE"
if [[ $tool = "$FAIL_TOOL" ]]; then exit 42; fi
case $tool in
    arm-linux-gnueabihf-gcc) target=arm ;;
    aarch64-linux-gnu-gcc) target=arm64 ;;
    qemu-arm) [[ $1 = "$TMPDIR/arm" && $(<"$1") = arm ]]; exit ;;
    qemu-aarch64) [[ $1 = "$TMPDIR/arm64" && $(<"$1") = arm64 ]]; exit ;;
esac
[[ $1 = -static && $* = *"tests/tulip-qseecom-abi.c -o $TMPDIR/$target" ]]
echo "$target" > "$TMPDIR/$target"
'''


def exercise(root, command):
    tools = root / 'bin'
    tools.mkdir()
    # Allow only host compilation and local shell utilities on the test PATH.
    for name in ['as', 'ld', 'bash', 'dirname', 'mkdir', 'mktemp', 'cp', 'rm', 'sha256sum']:
        (tools / name).symlink_to(shutil.which(name))
    trace = root / 'trace'
    bad = root / 'bad.h'
    bad.write_text('invalid header\n')

    def run(case, compiler, expected, calls, header=HEADER, fail=''):
        trace.write_text('')
        env = {'PATH': str(tools), 'QSEECOM_UAPI': str(header), 'CC': shutil.which(compiler),
               'TRACE': str(trace), 'FAIL_TOOL': fail, 'TMPDIR': str(root)}
        result = subprocess.run(['bash', '-e', '-o', 'pipefail', '-c', command],
                                cwd=root, env=env, text=True, capture_output=True)
        check(result.returncode == expected and trace.read_text().splitlines() == calls,
              f'{case} returned {result.returncode}\n{result.stdout}{result.stderr}{trace.read_text()}')
        if expected == 0:
            check('PASS Xiaomi 4.19 QSEECom' in result.stdout, 'native ABI test missing')
        print('PASS', case)

    run('absent cross tools', 'gcc', 1, [])
    for tool in TOOLS:
        (tools / tool).write_text(STUB)
        (tools / tool).chmod(0o755)
    for compiler in ['gcc', 'clang']:
        run(f'native {compiler} and simulated ARM32/ARM64', compiler, 0, TOOLS)
    run('wrong UAPI digest', 'gcc', 1, [], header=bad)
    for index, tool in enumerate(TOOLS):
        run(f'propagate {tool} failure', 'gcc', 42, TOOLS[:index + 1], fail=tool)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temporary:
        work = Path(temporary)
        exercise(work, prepare(work))
