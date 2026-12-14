"""Replay the selected Tulip series in a clean archive and run offline host checks."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess as sp
import sys
import tarfile
import tempfile
from zipfile import ZipFile

import yaml

HERE = Path(__file__).resolve().parent
CHECKOUT = HERE.parents[4]
BASE = 'cba306f1193095b33c2e7ecd556689bfc54c9bc1'
UAPI = '203c76d43129154049e207bd5a81d0871460a7b67ec1e64a3b31fc44ffc27f91'
SELINUX = '5cb5293b4e7590463b94f7b23152d54807a6a2ccaf8cac9e343908c6692c086c'
PATHS = ['android', 'tests', 'scripts', 'dtbs', 'configs', 'patches', 'compat',
         '.github', 'handoff/tulip-7.3.6/logs']


def snapshot(root):
    return {p.relative_to(root): (p.stat().st_mode & 0o111, hashlib.sha256(p.read_bytes()).digest())
            for p in root.rglob('*') if p.is_file()}


def arm_layouts(tree, header, env):
    """Compile the pinned userspace static assertions without target libc or linking."""
    tests = tree / 'tests'
    source = (tests / 'tulip-qseecom-abi.c').read_text()
    prefix, marker, _ = source.partition('static void test_modfd(void)')
    checks = [line for line in prefix.splitlines() if line.startswith(('SAME(', 'FIELD('))]
    if not marker or len(checks) != 30:
        sys.exit('Review the ARM layout test boundary against the pinned ABI suite')
    # The runtime test harness uses libc. Keep its full static comparison block.
    source = '#include <stdbool.h>\n#include <stddef.h>\n#include <stdint.h>\n'
    source += '_Static_assert(sizeof(void *) == EXPECTED_BYTES, "target width");\n'
    source += '_Static_assert(UINTPTR_MAX == __UINTPTR_MAX__, "stdint target mismatch");\n'
    source += prefix[prefix.index('#include "qseecom.h"'):]
    include = tree.parent / 'layout-include'
    (include / 'asm').mkdir(parents=True)
    shutil.copyfile(header, include / 'qseecom.h')
    # Route only the Linux UAPI includes through asm-generic. No host libc.
    for name in ('types', 'posix_types', 'bitsperlong', 'ioctl', 'errno'):
        (include / f'asm/{name}.h').write_text(f'#include <asm-generic/{name}.h>\n')
    for name in ('linux', 'asm-generic'):
        (include / name).symlink_to(Path('/usr/include') / name, target_is_directory=True)
    resource = sp.check_output(['clang', '-print-resource-dir'], env=env, text=True).strip()
    for target, width in [('armv7-linux-gnueabihf', 4), ('aarch64-linux-gnu', 8)]:
        sp.run(['clang', '--target=' + target, '-ffreestanding', '-nostdinc',
                '-isystem', str(Path(resource) / 'include'), '-isystem', include,
                '-DEXPECTED_BYTES=' + str(width), '-std=gnu11', '-Wall', '-Wextra',
                '-Werror', '-fsyntax-only', '-x', 'c', '-'], cwd=tests, env=env,
               check=True, input=source, text=True)
        print(f'PASS {target} Clang static ABI comparisons ({len(checks)}), no execution', flush=True)


def check_boot_reports(tree, env):
    """Feed the two packaged CLIs matching synthetic serial and threadtime records."""
    def report(script, lines, *options):
        output = sp.run([sys.executable, '-I', '-B', 'scripts/' + script, *options], cwd=tree, env=env,
                        text=True, input='\n'.join(lines) + '\n', capture_output=True, check=True)
        if output.stderr:
            sys.exit(f'Unexpected diagnostics from {script}')
        return json.loads(output.stdout)

    def log(pid, tag, message):
        return f'01-01 00:00:21.800 {pid} {pid} E {tag}: {message}'

    services = [('gatekeeper-1-0', 'ion', 'ion_alloc failed'),
                ('keymaster-3-0', 'QSEEComAPI', 'Failed to open /dev/qseecom')]
    entry = 'init second stage started!'
    serial = ['init: ' + entry]
    records = [log(1, 'init', entry)]
    for attempt in range(43):
        for index, (name, tag, error) in enumerate(services):
            pid = 100 + attempt * 2 + index
            start = f"... started service '{name}' has pid {pid}"
            end = f"Service '{name}' (pid {pid}) received SIGABRT"
            serial.extend(['init: ' + start, 'init: ' + end])
            evidence = log(pid, tag, error) if not attempt else log(pid, 'QSEEComAPI', 'TA version mismatch')
            records.extend([log(1, 'init', start), evidence, log(1, 'init', end)])
    progress = report('tulip-boot-progress.py', serial)
    for name in ('gatekeeper', 'keymaster'):
        hal = progress[name]
        if (hal['started'], hal['sigabrt'], hal['repeated_aborts']) != (43, 43, True):
            sys.exit(f'Incorrect restart counts for {name}')
    if report('tulip-first-failure.py', records) != {'gatekeeper': 'allocator', 'keymaster': 'qsee_open'}:
        sys.exit('First evidence lost across synthetic HAL retries')
    expected = {name: {'status': 'valid_first_evidence', 'category': category}
                for name, category in [('gatekeeper', 'allocator'), ('keymaster', 'qsee_open')]}
    if report('tulip-first-failure.py', records, '--evidence') != expected:
        sys.exit('First abort evidence lost across synthetic HAL retries')
    expected['gatekeeper'] = {'status': 'missing_matching_error', 'category': 'unknown'}
    if report('tulip-first-failure.py', records[:2] + records[3:], '--evidence') != expected:
        sys.exit('A later retry incorrectly filled the missing first error')
    for marker in ('init first stage started!', entry, 'InitFatalReboot'):
        split = records[:3] + [log(1, 'init', marker)] + records[3:]
        if report('tulip-first-failure.py', split) != {'gatekeeper': 'unknown', 'keymaster': 'unknown'}:
            sys.exit('Classifier combined synthetic evidence across a boot boundary')
    print('PASS synthetic serial and threadtime reports, 43 aborts per HAL and boot separation', flush=True)
    independent = runpy.run_path(str(HERE / 'elara/check-same-boot.py'))
    classify = runpy.run_path(str(tree / 'scripts/tulip-first-failure.py'))['classify']
    count = 0
    for count, (lines, expected) in enumerate(independent['cases'](), 1):
        if classify(iter(lines)) != expected:
            sys.exit(f'Independent boot stream {count} failed')
    if not count or independent['additional_probes'](classify):
        sys.exit('Independent boot boundary checks failed')
    independent['check_clocks'](classify)
    if independent['service_probes'](classify):
        sys.exit('Independent HAL attribution checks failed')
    print(f'PASS {count} independent boot streams and boundary, lifetime, clock and attribution probes', flush=True)


def product_fixtures(tree, repo, folder):
    """Regenerate only the four target-files entries used by the policy probes."""
    board = tree / 'android/device/generic/sdm660'
    generic = b'\n'.join((board / device / 'sepolicy/file_contexts').read_bytes()
                         for device in ('shared', 'tulip'))
    reference = (repo / 'out/tulip-dec13/infinity-common-file_contexts').read_bytes()
    for name, contexts in [('generic', generic), ('reference', reference)]:
        with ZipFile(folder / f'{name}-fixture.zip', 'x') as fixture:
            fixture.writestr('VENDOR/build.prop', b'ro.product.vendor.device=tulip\n')
            fixture.writestr('SYSTEM/etc/ueventd.rc', b'import /vendor/etc/ueventd.rc\n')
            fixture.write(board / 'tulip/ueventd.rc', 'VENDOR/etc/ueventd.rc')
            fixture.writestr('VENDOR/etc/selinux/vendor_file_contexts', contexts)


def verify(repo, shared_refs=False, images=False, arm64=False):
    header = repo / 'out/tulip-lead/qseecom.h'
    if hashlib.sha256(header.read_bytes()).hexdigest() != UAPI:
        sys.exit('The saved Xiaomi UAPI header does not match the pinned revision')
    patches = [HERE / name for name in (HERE / 'series').read_text().splitlines() if name]
    archive = sp.check_output(['git', '--no-optional-locks', 'archive', BASE, *PATHS], cwd=repo)
    with tempfile.TemporaryDirectory(prefix='verification-') as tmp:
        tree = Path(tmp) / 'port'
        tree.mkdir()
        with tarfile.open(fileobj=io.BytesIO(archive)) as files:
            files.extractall(tree, filter='data')
        original = snapshot(tree)
        env = dict(os.environ, TMPDIR=tmp, QSEECOM_UAPI=str(header), TULIP_PORT=str(repo))
        env.pop('TULIP_QEMU_FIXTURES', None)

        def run(*args, cwd=tree, **kwargs):
            sp.run(args, check=True, cwd=cwd, env=env, **kwargs)

        for patch in patches:
            print('Applying', patch.relative_to(HERE), flush=True)
            # Only the outer driver patch embeds tab-indented unified diff context.
            git = ['git', '-c', 'core.whitespace=-space-before-tab'] if patch == patches[0] else ['git']
            run(*git, 'apply', '--whitespace=error-all', patch)
        selected = snapshot(tree)
        for src in (HERE.parent / 'work').rglob('*'):
            if src.is_file():
                name = src.relative_to(HERE.parent / 'work')
                if src.read_bytes() != (tree / name).read_bytes():
                    sys.exit(f'Packaged file differs from host fixture source: {name}')
        kernel = Path(tmp) / 'kernel'
        shutil.copytree(HERE.parent / 'kernel-base', kernel)
        inner = tree / 'patches/0018-misc-tulip-qseecom.patch'
        run('git', 'apply', '--whitespace=error-all', inner, cwd=kernel)
        if snapshot(kernel) != snapshot(HERE.parent / 'kernel-work'):
            sys.exit('Nested kernel patch differs from the tested SCM sources')
        run('git', 'apply', '--reverse', inner, cwd=kernel)
        if snapshot(kernel) != snapshot(HERE.parent / 'kernel-base'):
            sys.exit('Nested reverse replay differs from the saved kernel context')
        run('bash', '-n', 'scripts/prepare-kernel.sh')
        workflow = yaml.load((tree / '.github/workflows/check-tulip-qseecom.yml').read_text(),
                             Loader=yaml.BaseLoader)
        if set(workflow['on']) != {'workflow_dispatch'} or workflow['permissions'] != {'contents': 'read'}:
            sys.exit('Unexpected CI trigger or permissions')
        for job in workflow['jobs'].values():
            for step in job['steps']:
                if 'run' in step:
                    run('bash', '-n', input=step['run'], text=True)
        run(sys.executable, '-B', HERE / 'elara/check-ci-v2.py', repo)
        run(sys.executable, '-I', '-B', HERE / 'elara/check-full-link.py')
        run('sh', HERE / 'elara/rng/test.sh')
        run(sys.executable, '-I', '-B', HERE / 'elara/check-abi-unload.py', *(['--arm64'] if arm64 else []))
        arm_layouts(tree, header, env)
        for compiler in ('gcc', 'clang'):
            env['CC'] = compiler
            run('bash', 'tests/test-tulip-qseecom.sh')
        run(sys.executable, '-I', '-B', HERE.parent / 'check-host.py')
        run(sys.executable, '-I', '-B', 'tests/test-tulip-product.py')
        maren = HERE / 'maren'
        run(sys.executable, '-I', '-B', maren / 'test-check-label.py')
        run(sys.executable, '-I', '-B', maren / 'test-check-services.py')
        run(sys.executable, '-I', '-B', maren / 'test-check-vintf.py')
        run(sys.executable, '-I', '-B', maren / 'test-check-retrofit.py')
        run(sys.executable, '-I', '-B', maren / 'test-check-hal-binaries.py')
        run(sys.executable, '-I', '-B', maren / 'preflight/test-check-preflight.py')
        if images:
            library = repo / 'out/tulip-dec13/libselinux.so.1'
            if hashlib.sha256(library.read_bytes()).hexdigest() != SELINUX:
                sys.exit('Saved host libselinux differs from the tested copy')
            checker = Path('scripts/check-tulip-qseecom.py')
            if (CHECKOUT / checker).read_bytes() != (tree / checker).read_bytes():
                sys.exit('Image checker uses a different product checker from the packaged version')
            env['LIBSELINUX'] = str(library)
            run(sys.executable, '-I', '-B', maren / 'test-check-image.py')
        product_fixtures(tree, repo, Path(tmp))
        absent = sp.run([sys.executable, '-I', '-B', maren / 'check-services.py',
                         Path(tmp) / 'generic-fixture.zip'], cwd=tree, env=env,
                        capture_output=True, text=True)
        if absent.returncode != 1 or absent.stdout or 'keymaster-3-0 missing' not in absent.stderr:
            sys.exit('Generic fixture did not fail specifically for a missing HAL declaration')
        # Exercise the actual Make selection with a synthetic public type declaration.
        policy = Path(tmp) / 'policy'
        (policy / 'public').mkdir(parents=True)
        (policy / 'public/device.te').write_text('type tee_device, dev_type;\n')
        run(sys.executable, '-I', '-B', maren / 'check-label.py', tree / 'android', policy)
        check = [sys.executable, '-I', '-B', 'scripts/check-tulip-qseecom.py']
        aid = repo / 'out/tulip-dec13/fsuids.h'
        run(*check, Path(tmp) / 'reference-fixture.zip', aid)
        missing = sp.run([*check, Path(tmp) / 'generic-fixture.zip', aid], cwd=tree, env=env,
                         capture_output=True, text=True)
        if missing.returncode != 1 or 'Expected one exact /dev/qseecom mapping' not in missing.stderr:
            sys.exit('Generic fixture did not fail specifically for its missing device label')
        print('PASS synthetic policy checks and rejection of missing generic label', flush=True)
        run(sys.executable, '-I', '-B', 'tests/test-tulip-boot-progress.py')
        run(sys.executable, '-I', '-B', 'tests/test-tulip-first-failure.py')
        for tool in ('tulip-boot-progress.py', 'tulip-first-failure.py'):
            if (tree / 'scripts' / tool).read_bytes() != (CHECKOUT / 'scripts' / tool).read_bytes():
                sys.exit(f'Bounded reader uses a different {tool}')
        run(sys.executable, '-I', '-B', HERE / 'lyra/bounded-reader/test-reader.py')
        run(sys.executable, '-I', '-B', HERE / 'lyra/late-progress/test-late-progress.py')
        run(sys.executable, '-I', '-B', HERE / 'lyra/two-feed/test-correlate.py')
        check_boot_reports(tree, env)
        run(sys.executable, '-I', '-B', 'tests/qemu/test_android_second_stage.py',
            'ConsoleEvidence', 'PartitionMetadata')
        if shared_refs:
            run(sys.executable, '-I', '-B', HERE / 'rowan/listener/check-host.py', tree)
            run(sys.executable, '-I', '-B', HERE / 'elara/check-dma-review-v2.py')
            candidate = HERE / 'rowan/shared-refs'
            followup = HERE / 'rowan/shared-refs-after-5b.patch'
            before = snapshot(tree)
            expected = before.copy()
            driver = Path('compat/tulip/tulip-qseecom.c')
            sources = snapshot(candidate / 'work')
            expected[driver] = sources[driver]
            if any(expected.get(name) != value for name, value in sources.items()):
                sys.exit('Shared reference fixture headers differ from driver 5b')
            run('git', 'apply', '--whitespace=error-all', followup)
            if snapshot(tree) != expected:
                sys.exit('Shared reference patch did not reproduce the tested driver exactly')
            run(sys.executable, '-I', '-B', candidate / 'check-host.py')
            cold = HERE / 'rowan/cold'
            staging = cold / 'stage-after-shared-refs.patch'
            image = Path('compat/tulip/qseecom-image.h')
            if (cold / 'qseecom-image.h').read_bytes() != (cold / 'work' / image).read_bytes():
                sys.exit('Image fixture and driver disagree on the framing helper')
            run('git', 'apply', '--whitespace=error-all', staging)
            if snapshot(tree) != {**expected, **snapshot(cold / 'work')}:
                sys.exit('Cold staging differs from the tested sources')
            run('bash', '-n', 'scripts/prepare-kernel.sh')
            run(sys.executable, '-I', '-B', cold / 'check-host.py')
            run('git', 'apply', '--reverse', staging)
            if snapshot(tree) != expected:
                sys.exit('Cold staging reverse replay did not restore shared references')
            print('PASS separate cold staging candidate and reverse replay', flush=True)
            run('git', 'apply', '--reverse', followup)
            if snapshot(tree) != before:
                sys.exit('Shared reference reverse replay did not restore driver 5b')
            print('PASS separate shared reference candidate and reverse replay', flush=True)
        if arm64:
            options = ['--shared-refs'] if shared_refs else []
            run(sys.executable, '-I', '-B', HERE / 'rowan/check-arm64.py', repo, '--tree', tree, *options)
        for patch in reversed(patches):
            run('git', 'apply', '--reverse', patch)
        if snapshot(tree) != original:
            sys.exit('Reverse replay differs from the pinned archive')
        combined = HERE / 'rowan/tulip-5b-integration.patch'
        run('git', '-c', 'core.whitespace=-space-before-tab', 'apply', '--whitespace=error-all', combined)
        if snapshot(tree) != selected:
            sys.exit('Combined patch differs from the selected series')
        run('git', 'apply', '--reverse', combined)
        if snapshot(tree) != original:
            sys.exit('Combined patch reverse replay differs from the pinned archive')
        print('PASS combined replay, host checks and reverse application')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repo', type=Path, help='Read-only port repository with saved Xiaomi UAPI')
    parser.add_argument('--shared-refs', action='store_true', help='Exercise separate client accounting and cold staging patches')
    parser.add_argument('--images', action='store_true', help='Check synthetic raw and sparse vendor images with the saved host library')
    parser.add_argument('--arm64', action='store_true', help='Run the ABI and modeled driver fixtures with saved ARM64 QEMU')
    args = parser.parse_args()
    verify(args.repo.resolve(), args.shared_refs, args.images, args.arm64)
