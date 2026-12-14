#!/usr/bin/env python3
"""Replay the twelve selected patches plus ABI UNLOAD and run only offline userspace checks."""
import hashlib
import io
from pathlib import Path
import runpy
import shutil
import subprocess as sp
import sys
import tarfile
import tempfile

import yaml

HERE = Path(__file__).resolve().parent
SPRINT = HERE.parent
VERIFY = runpy.run_path(str(SPRINT / 'verify.py'))
REAL64 = '--arm64' in sys.argv
if REAL64:
    sys.argv.remove('--arm64')  # check-ci-v2.py accepts only the optional port path
V2 = runpy.run_path(str(HERE / 'check-ci-v2.py'))
PATCH = HERE / 'abi-unload-after-12.patch'
HEADER = V2['HEADER']
TOOLS = V2['TOOLS']
check = V2['check']


def replay(tree, env):
    paths = ['tests', 'compat', 'scripts', '.github', 'android/device/generic/sdm660/tulip', 'patches']
    archive = sp.check_output(['git', '--no-optional-locks', 'archive', VERIFY['BASE'], *paths],
                              cwd=V2['PORT'], env=env)
    with tarfile.open(fileobj=io.BytesIO(archive)) as files:
        files.extractall(tree, filter='data')
    original = VERIFY['snapshot'](tree)
    series = (SPRINT / 'series').read_text().splitlines()[:12]
    check(len(series) == 12 and series[-1] == 'lyra/first-crash-evidence.patch', series)
    patches = [SPRINT / name for name in series] + [PATCH]
    for patch in patches:
        git = ['git']
        if patch == patches[0]:
            git += ['-c', 'core.whitespace=-space-before-tab']
        if patch == PATCH:
            before = VERIFY['snapshot'](tree)
        for options in (['--check'], []):
            sp.run([*git, 'apply', '--whitespace=error-all', *options, patch],
                   cwd=tree, env=env, check=True)
    after = VERIFY['snapshot'](tree)
    changed = {str(p) for p in before.keys() | after.keys() if before.get(p) != after.get(p)}
    check(changed == {V2['ABI'], 'tests/tulip-qseecom-abi.c', 'tests/tulip-qseecom-unload.h'}, changed)
    workflow = yaml.load((tree / V2['WORKFLOW']).read_text(), Loader=yaml.BaseLoader)
    job = workflow['jobs']['compile']
    check(set(workflow['on']) == {'workflow_dispatch'} and workflow['permissions'] == {'contents': 'read'},
          'trigger or permissions')
    install, abi, prepare, build = job['steps'][2:]
    check(V2['PACKAGES'].issubset(install['run'].split()), 'missing dependencies')
    check('if' not in abi and 'continue-on-error' not in abi and
          f"bash {V2['ABI']} --arm" in abi['run'] and 'prepare-kernel.sh' in prepare['run'] and
          'make' in build['run'], 'unexpected step order or optional ABI gate')
    sp.run(['bash', '-n', V2['ABI']], cwd=tree, env=env, check=True)
    sp.run(['bash', '-n'], input=abi['run'], text=True, cwd=tree, env=env, check=True)
    print('PASS 12 + 1 strict replay, tests-only changes, YAML and Bash', flush=True)
    VERIFY['arm_layouts'](tree, HEADER, env)
    exercise(tree, env, abi['run'])
    for patch in reversed(patches):
        for options in (['--check'], []):
            sp.run(['git', 'apply', '--reverse', *options, patch], cwd=tree, env=env, check=True)
        if patch == PATCH:
            check(VERIFY['snapshot'](tree) == before, 'failed to restore series')
    check(VERIFY['snapshot'](tree) == original, 'failed to restore base')
    print('PASS reverse checks and byte/mode restoration of series and base')


STUB = r'''#!/bin/bash
set -eu
tool=${0##*/}
echo "$tool" >> "$TRACE"
case $tool in
    arm-linux-gnueabihf-gcc|qemu-arm) target=arm bits=32 ;;
    aarch64-linux-gnu-gcc|qemu-aarch64) target=arm64 bits=64 ;;
    *) exit 90 ;;
esac
binary=$TMPDIR/$target
if [[ $tool == *-gcc ]]; then
    [[ $* == "-static -Wall -Wextra -Werror -O2 -DTULIP_TEST_DISPATCH -I$TMPDIR tests/tulip-qseecom-abi.c -o $binary" ]]
    [[ -s $TMPDIR/tulip-dispatch.h ]]
    if [[ $CASE == "$tool" ]]; then exit 42; fi
    if [[ $CASE == missing-$bits ]]; then exit 0; fi
    if [[ $CASE == real64 && $bits == 64 ]]; then
        lib=$SYSROOT/usr/lib
        exec /usr/bin/clang --target=aarch64-linux-musl --sysroot="$SYSROOT" -nostdlib \
            -fuse-ld=lld "$lib/crt1.o" "$lib/crti.o" "$@" "$lib/libc.a" "$lib/libgcc.a" "$lib/crtn.o"
    fi
    echo "$target" > "$binary"
    exit 0
fi
[[ $# == 1 && $1 == "$binary" ]]
if [[ $CASE == real64 && $bits == 64 ]]; then exec "$EMU" "$binary"; fi
[[ $(<"$binary") == "$target" ]]
if [[ $CASE == wrong-$bits ]]; then bits=$((96 - bits)); fi
if [[ $CASE != no-unload-$bits ]]; then echo "PASS Xiaomi 4.19 $bits-bit UNLOAD_APP local client release"; fi
if [[ $CASE != no-final-$bits ]]; then echo "PASS Xiaomi 4.19 QSEECom $bits-bit layout and bounded shared buffers"; fi
if [[ $CASE == "$tool" ]]; then exit 42; fi
'''


def exercise(tree, env, command):
    base = tree.parent
    tools = base / 'tools'
    tools.mkdir()
    for name in ('bash', 'as', 'ld', 'dirname', 'mkdir', 'mktemp', 'cp', 'rm', 'sha256sum',
                 'sed', 'tee', 'grep'):
        (tools / name).symlink_to(shutil.which(name))
    trace = base / 'trace'
    bad = base / 'bad.h'
    bad.write_text('invalid\n')
    env = dict(env, PATH=str(tools), TRACE=str(trace))

    def run(case, status, calls, compiler='gcc', header=HEADER):
        trace.write_text('')
        settings = dict(env, CC=shutil.which(compiler), CASE=case, QSEECOM_UAPI=str(header))
        proc = sp.run(['bash', '-e', '-o', 'pipefail', '-c', command], cwd=tree,
                      env=settings, capture_output=True, text=True, timeout=30)
        check(proc.returncode == status and trace.read_text().splitlines() == calls,
              (case, proc.returncode, proc.stdout, proc.stderr, trace.read_text()))
        check(not list((tree / 'out').glob('tulip-abi.*')), 'temporary ABI output leaked')
        if status == 0:
            for marker in ('UNLOAD_APP local client release', 'layout and bounded shared buffers'):
                check(proc.stdout.count(marker) == 3, (case, proc.stdout))
        print('PASS', case, flush=True)

    run('absent tools', 1, [])
    for name in TOOLS:
        path = tools / name
        path.write_text(STUB)
        path.chmod(0o700)
    for cc in ('gcc', 'clang'):
        run(f'native {cc} and simulated cross commands', 0, TOOLS, cc)
    run('incorrect header digest', 1, [], header=bad)
    for index, name in enumerate(TOOLS):
        run(name, 42, TOOLS[:index + 1])
    for bits, count in ((32, 3), (64, 4)):
        run(f'missing-{bits}', 1, TOOLS[:count - 1])
        for fault in ('wrong', 'no-unload', 'no-final'):
            run(f'{fault}-{bits}', 1, TOOLS[:count])
    if REAL64:
        saved = V2['PORT'] / 'out/adb-build'
        emulator = saved / 'qemu-aarch64-static'
        expected = runpy.run_path(str(SPRINT / 'rowan/check-arm64.py'))['QEMU']
        check(hashlib.sha256(emulator.read_bytes()).hexdigest() == expected, 'emulator digest')
        env.update(EMU=str(emulator), SYSROOT=str(saved / 'sysroot'))
        run('real64', 0, TOOLS)


if __name__ == '__main__':
    check(hashlib.sha256(HEADER.read_bytes()).hexdigest() == VERIFY['UAPI'], 'saved UAPI digest')
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / 'port'
        root.mkdir()
        replay(root, {'PATH': '/usr/bin', 'HOME': tmp, 'TMPDIR': tmp, 'LC_ALL': 'C'})
