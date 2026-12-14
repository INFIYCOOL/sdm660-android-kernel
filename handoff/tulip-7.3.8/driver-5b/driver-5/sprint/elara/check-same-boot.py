#!/usr/bin/env python3
"""Independently replay Lyra's patches and exercise synthetic threadtime streams.

Run python3 -I -B check-same-boot.py. Append any later Lyra patch filenames in
application order. Named and numeric signal exits must agree on PID lifetime.
No saved logs, build outputs or device connections are used.
"""

import argparse
from hashlib import sha256
from itertools import permutations
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
LYRA = HERE.parent / 'lyra'
PORT = Path(os.environ.get('TULIP_PORT', HERE.parents[5]))
SERIES = ('tulip-boot-progress-from-cba306f.patch', 'first-failure.patch',
          'same-boot-after-first-failure.patch', 'named-sigabrt.patch', 'init-boundaries.patch',
          'named-exits.patch')
UNKNOWN = {'keymaster': 'unknown', 'gatekeeper': 'unknown'}
SERVICES = {'keymaster': 'keymaster-3-0', 'gatekeeper': 'gatekeeper-1-0'}


def record(pid, tag, message, level='I'):
    return f'12-14 17:12:11.001 {pid:5} {pid:5} {level} {tag:8}: {message}\n'


def init(message):
    return record(1, 'init', message)


def start(service, pid=81):
    return init(f"started service '{service}' has pid {pid}")


def end(service, cause='killed by signal 6'):
    return init(f"Service '{service}' (pid 81) {cause}")


ERROR = record(81, 'ion', 'ion_alloc failed: -12', 'E')
FIRST = init('init first stage started!')
SECOND = init('init second stage started!')
FATAL = init('InitFatalReboot: rebooting into bootloader')


def cases():
    harmless = [f'--------- {action} {buffer}\n'
                for action in ('beginning of', 'switch to')
                for buffer in ('main', 'system', 'crash')]
    harmless += [record(3, 'init', 'init second stage started!'),
                 record(1, 'test', 'init second stage started!')]
    for name, peer in permutations(SERVICES):
        service, other = SERVICES[name], SERVICES[peer]
        expected = {**UNKNOWN, name: 'allocator'}
        life = [start(service), ERROR, end(service)]
        for prefix in ([], [SECOND]):
            for pos in range(len(life) + 1):
                before, after = prefix + life[:pos], life[pos:]
                for marker in harmless:
                    yield before + [marker] + after, expected
                yield before + [SECOND] + after, UNKNOWN if before else expected
            for pos in (1, 2):
                for overlap in (start(service), start(service, 82), start(other), start('unrelated')):
                    yield prefix + life[:pos] + [overlap] + life[pos:], UNKNOWN
            reuse = prefix + life[:2] + [end(service, 'exited with status 0'), start(other)]
            yield reuse + [end(other)], UNKNOWN
            yield reuse + [ERROR, end(other)], {**UNKNOWN, peer: 'allocator'}
            other_life = [start(other), ERROR, end(other)]
            yield prefix + life + [SECOND] + other_life, UNKNOWN
            yield prefix + life + other_life + [SECOND], UNKNOWN
        # A normal first-to-second stage progression must still work.
        yield [FIRST, SECOND] + life, expected
        for marker in ('init first stage started!', 'InitFatalReboot: rebooting into bootloader'):
            for pid, tag in ((9, 'init'), (1, 'other')):
                yield life[:2] + [record(pid, tag, marker)] + life[2:], expected


def signal_cases():
    for name, service in SERVICES.items():
        for named, numeric in [('SIGKILL', 'signal 9'), ('SIGTERM', 'signal 15')]:
            for token in (numeric, named):
                first_exit = end(service, 'received ' + token)
                abort = end(service, 'received SIGABRT')
                # No observed relaunch. A later abort for the same PID cannot
                # be associated with the service instance that already exited.
                yield name, token, 'stale', [start(service), ERROR, first_exit, abort], UNKNOWN
                # An observed relaunch is a fresh lifetime, even on PID reuse.
                retry = [start(service), first_exit, start(service), ERROR, abort]
                yield name, token, 'retry', retry, {**UNKNOWN, name: 'allocator'}


def check_clocks(classify):
    for name, service in SERVICES.items():
        lines = [start(service), ERROR, end(service, 'received SIGABRT')]
        for stamps, valid in [(['9.999', '10.000', '10.000000001'], True),
                              (['9.999', '9.999000', '9.999000000'], True),
                              (['9.999', '10.000000001', '10.000'], False),
                              (['9.999', '0.010', '10.001'], False),
                              (['9.999', '12-14 17:12:11.001', '10.001'], False)]:
            stream = [line.replace('12-14 17:12:11.001', stamp)
                      for line, stamp in zip(lines, stamps)]
            expected = {**UNKNOWN, name: 'allocator'} if valid else UNKNOWN
            if classify(iter(stream)) != expected:
                raise AssertionError((name, stamps, expected))
    print('PASS 10 monotonic precision, reset and mixed clock cases')


def service_cases():
    # allocator.md lines 51–61: both reference HALs construct KeymasterUtils
    # and may load the same app. A HAL-specific tag still identifies its owner.
    for name, service in SERVICES.items():
        for tag, phrase, category in (
                ('KeymasterUtils', 'Loading keymaster app failed', 'app_load'),
                ('QSEEComAPI', 'Loading keymaster app failed', 'app_load'),
                ('KeymasterUtils', 'get_version status failed', 'ta_version'),
                ('QSEEComAPI', 'QSEECom_start_app failed', 'app_load')):
            for pid in (81, 82):
                lines = [start(service), record(pid, tag, phrase, 'E'), end(service)]
                expected = {**UNKNOWN, name: category} if pid == 81 else UNKNOWN
                yield (name, tag, phrase, pid), lines, expected
        for owner, tag in [('keymaster', 'KeyMasterHalDevice'), ('gatekeeper', 'GatekeeperHalDevice')]:
            lines = [start(service), record(81, tag, 'get_version status failed', 'E'), end(service)]
            expected = {**UNKNOWN, name: 'ta_version'} if owner == name else UNKNOWN
            yield (name, tag), lines, expected


def service_probes(classify):
    gaps = []
    for number, (case, lines, expected) in enumerate(service_cases(), 1):
        got = classify(iter(lines))
        if got != expected:
            gaps.append((case, got, expected))
            print(f'GAP {case}, observed {got}, expected {expected}')
    print(f'{number - len(gaps)} of {number} synthetic service attribution cases passed')
    return gaps


def boundary_cases():
    for name, service in SERVICES.items():
        for boundary, marker in (('first_stage', FIRST), ('fatal_reboot', FATAL)):
            for pos, order in ((1, 'before_error'), (2, 'after_error')):
                life = [start(service), ERROR, end(service)]
                yield name, boundary, order, life[:pos] + [marker] + life[pos:], UNKNOWN


def additional_probes(classify):
    gaps = []
    for name, token, scenario, lines, expected in (*boundary_cases(), *signal_cases()):
        case = '.'.join((name, token.replace(' ', '_'), scenario))
        got = classify(iter(lines))
        status = 'PASS' if got == expected else 'FAIL'
        print(f'{status} {case} expected={expected[name]} observed={got.get(name)}')
        if got != expected:
            gaps.append((case, got, expected))
            print(f'  Full report {got}, expected {expected}')
    return gaps


def replay(root, series):
    helper = 'tests/qemu/android_second_stage.py'
    original = subprocess.check_output(['git', '--no-optional-locks', 'show', 'cba306f:' + helper],
                                       cwd=PORT)
    (root / helper).parent.mkdir(parents=True)
    (root / helper).write_bytes(original)
    git = ['git', 'apply', '--whitespace=error-all']
    for patch in series:
        subprocess.run([*git, '--check', LYRA / patch], cwd=root, check=True)
        subprocess.run([*git, LYRA / patch], cwd=root, check=True)
    script = root / 'scripts/tulip-first-failure.py'
    print('Classifier SHA-256', sha256(script.read_bytes()).hexdigest())
    for test in ('test-tulip-boot-progress.py', 'test-tulip-first-failure.py'):
        subprocess.run([sys.executable, '-I', '-B', 'tests/' + test], cwd=root, check=True)
    classify = runpy.run_path(str(script))['classify']
    for number, (lines, expected) in enumerate(cases(), 1):
        got = classify(iter(lines))
        if got != expected:
            raise AssertionError((number, lines, expected, got))
    print(f'PASS {number} independent synthetic streams')
    gaps = additional_probes(classify)
    if 'logcat-evidence.patch' in series:
        check_clocks(classify)
        gaps.extend(service_probes(classify))
    for patch in reversed(series):
        subprocess.run([*git, '--reverse', LYRA / patch], cwd=root, check=True)
    remaining = {p.relative_to(root).as_posix(): p.read_bytes()
                 for p in root.rglob('*') if p.is_file()}
    if remaining != {helper: original}:
        raise AssertionError('Reverse replay did not restore the baseline')
    print('PASS strict series replay and byte-for-byte restoration')
    return gaps


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('extra', nargs='*', help='additional patch filenames in sprint/lyra')
    args = parser.parse_args()
    if any(Path(name).name != name or not name.endswith('.patch') for name in args.extra):
        parser.error('supply patch filenames from sprint/lyra')
    with tempfile.TemporaryDirectory() as directory:
        gaps = replay(Path(directory), (*SERIES, *args.extra))
    if gaps:
        sys.exit(f'{len(gaps)} unresolved synthetic classifications')
    print('PASS all 8 boundary and 16 PID lifetime probes')
