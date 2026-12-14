"""Synthetic threadtime records for the first-abort classifier."""

import json
from pathlib import Path
import runpy
import subprocess
import sys
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/tulip-first-failure.py'
parser = runpy.run_path(str(SCRIPT))
classify = parser['classify']
check_evidence = parser['check_evidence']
KM, GK = 'keymaster-3-0', 'gatekeeper-1-0'
UNKNOWN = {'keymaster': 'unknown', 'gatekeeper': 'unknown'}


def record(pid, tag, text, level='E'):
    return f'01-01 00:00:01.123 {pid:5d}   701 {level} {tag:8s}: {text}\n'


def start(service=KM, pid=70):
    return record(1, 'init', f"... started service '{service}' has pid {pid}", 'I')


def end(service=KM, pid=70, reason='received signal 6'):
    return record(1, 'init', f"Service '{service}' (pid {pid}) {reason}", 'I')


ENTRY = record(1, 'init', 'init second stage started!', 'I')
OPEN = record(70, 'QSEEComAPI', 'Failed to open /dev/qseecom: Permission denied')
APP = record(70, 'QSEEComAPI', 'QSEECom_start_app failed: -1')
LOADER = 'CANNOT LINK EXECUTABLE "/vendor/bin/hw/keymaster-3-0": library "fixture.so" not found'


class EvidenceStatus(unittest.TestCase):
    def test_five_statuses_for_each_hal(self):
        for service, name in ((KM, 'keymaster'), (GK, 'gatekeeper')):
            begin, abort = start(service), end(service, reason='received SIGABRT')
            other_pid = record(701, 'QSEEComAPI', 'QSEECom_start_app failed')
            fake = record(2, 'init', f"started service '{service}' has pid 70")
            for status, events in (
                    ('missing_pid1_start', []),
                    ('missing_pid1_start', [fake, OPEN, abort]),
                    ('missing_abort', [begin]),
                    ('missing_abort', [begin, OPEN, end(service, reason='exited with status 6')]),
                    ('missing_matching_error', [begin, other_pid, abort]),
                    ('missing_matching_error', [OPEN, begin, abort, APP]),
                    ('conflicting_evidence', [begin, OPEN, APP, abort]),
                    ('conflicting_evidence', [begin, OPEN, end(service, 71)]),
                    ('valid_first_evidence', [begin, OPEN, OPEN, abort])):
                with self.subTest(service=service, status=status):
                    row = check_evidence(iter([ENTRY, *events]))[name]
                    expected = 'qsee_open' if status == 'valid_first_evidence' else 'unknown'
                    self.assertEqual(row, {'status': status, 'category': expected})

    def test_incomplete_first_abort_is_final_but_other_hal_is_independent(self):
        for first, status in (([end()], 'missing_pid1_start'),
                              ([start(), end()], 'missing_matching_error'),
                              ([start(), APP, OPEN, end()], 'conflicting_evidence')):
            lines = [ENTRY, start(GK, 81), *first, start(), OPEN, end(),
                     record(81, 'ion', 'ion_alloc failed'), end(GK, 81)]
            self.assertEqual(check_evidence(lines), {
                'keymaster': {'status': status, 'category': 'unknown'},
                'gatekeeper': {'status': 'valid_first_evidence', 'category': 'allocator'}})

    def test_pid_reuse_requires_a_fresh_start(self):
        closed = [start(), APP, end(reason='received SIGTERM')]
        self.assertEqual(check_evidence([*closed, OPEN, end()])['keymaster']['status'], 'missing_pid1_start')
        self.assertEqual(check_evidence([*closed, start(), end()])['keymaster']['status'], 'missing_matching_error')

    def test_ambiguous_identity_and_cross_boot_stream(self):
        for events in ([start(), start(GK), OPEN, end(), end(GK)],
                       [start(), OPEN, end(), ENTRY],
                       [start(), OPEN.replace('01-01 00:00:01.123', '21.123'), end()]):
            for row in check_evidence(events).values():
                self.assertEqual(row, {'status': 'conflicting_evidence', 'category': 'unknown'})
        peer = record(70, 'GatekeeperHalDevice', 'TA version mismatch')
        self.assertEqual(check_evidence([start(), peer, end()])['keymaster']['status'], 'conflicting_evidence')

    def test_cli_reports_only_fixed_fields(self):
        data = ''.join([ENTRY, start(), record(70, 'linker', LOADER, 'F'), end(), start(GK, 71)]).encode()
        run = subprocess.run([sys.executable, '-I', '-B', SCRIPT, '--evidence'],
                             input=data + b'\xffsynthetic-noise\n', capture_output=True, check=True)
        self.assertEqual(run.stderr, b'')
        self.assertEqual(json.loads(run.stdout), {
            'keymaster': {'status': 'valid_first_evidence', 'category': 'loader'},
            'gatekeeper': {'status': 'missing_abort', 'category': 'unknown'}})


class FirstFailure(unittest.TestCase):
    def test_monotonic_clock_and_boot_reset(self):
        def timed(line, stamp):
            return line.replace('01-01 00:00:01.123', '   ' + stamp)

        first = timed(start(), '9.999')
        error = timed(OPEN, '10.000001')
        last = timed(end(reason='received SIGABRT'), '10.000001000')
        self.assertEqual(classify([first, error, last]), dict(UNKNOWN, keymaster='qsee_open'))
        for stream in ([first, error, timed(end(), '1.001')], [first, OPEN, last],
                       [start(), error, end()], [first, error, last, timed(ENTRY, '0.001')],
                       [first, error, timed(end(), '10.000000999')]):
            self.assertEqual(classify(stream), UNKNOWN)

    def test_documented_error_phrases(self):
        for tag, message, category in (
                ('QSEECOMAPI', 'Failed to open /dev/qseecom device', 'qsee_open'),
                ('QSEECOMAPI', 'Cannot open ION device', 'allocator'),
                ('KeymasterUtils', 'Loading keymaster app failed', 'app_load'),
                ('KeymasterUtils', 'get_version status failed', 'ta_version'),
                ('KeyMasterHalDevice', 'set_version status failed: -1', 'ta_version')):
            error = record(70, tag, message)
            self.assertEqual(classify([start(), error, end()]), dict(UNKNOWN, keymaster=category))
            self.assertEqual(classify([start(), record(71, tag, message), end()]), UNKNOWN)
            self.assertEqual(classify([start(), record(70, tag, message + ' resolved'), end()]), UNKNOWN)
        self.assertEqual(classify([start(GK), record(70, 'KeyMasterHalDevice', 'get_version status failed'),
                                   end(GK)]), UNKNOWN)
        self.assertEqual(classify([start(), record(70, 'KeymasterUtils', 'QSEECom_send_cmd failed'), end()]), UNKNOWN)

    def test_first_stage_and_fatal_reboot(self):
        first = record(1, 'init', 'init first stage started!', 'I')
        life = [start(GK, 81), record(81, 'ion', 'ion_alloc failed'), end(GK, 81, 'received SIGABRT')]
        self.assertEqual(classify([first, ENTRY, *life]), dict(UNKNOWN, gatekeeper='allocator'))
        self.assertEqual(classify([first, first, *life]), UNKNOWN)
        self.assertEqual(classify([ENTRY, first, *life]), UNKNOWN)
        for boundary in (first, record(1, 'init', 'InitFatalReboot'),
                         record(1, 'init', 'InitFatalReboot: rebooting into bootloader')):
            for pos in (1, 2, 3):
                self.assertEqual(classify(life[:pos] + [boundary] + life[pos:]), UNKNOWN)

    def test_no_pid_correlation_across_second_stage(self):
        for lines in ([start(), ENTRY, OPEN, end()], [start(), OPEN, ENTRY, end()],
                      [ENTRY, ENTRY, start(), OPEN, end()],
                      [start(), end(reason='exited with status 0'), ENTRY, start(), APP, end()]):
            self.assertEqual(classify(lines), UNKNOWN)

    def test_separate_boot_results_cannot_be_combined(self):
        first = [ENTRY, start(), OPEN, end()]
        second = [ENTRY, start(GK), APP, end(GK)]
        self.assertEqual(classify(first), dict(UNKNOWN, keymaster='qsee_open'))
        self.assertEqual(classify(second), dict(UNKNOWN, gatekeeper='app_load'))
        self.assertEqual(classify(first + second), UNKNOWN)
        self.assertEqual(classify(first + second[1:] + [ENTRY]), UNKNOWN)

    def test_buffer_switches_and_unrelated_tags_preserve_one_boot(self):
        lines = ['--------- beginning of system', ENTRY, start(), '--------- beginning of main',
                 OPEN, '--------- beginning of crash', record(55, 'init', 'init second stage started!'),
                 record(1, 'other', 'init second stage started!'), '--------- switch to system', end()]
        self.assertEqual(classify(lines), dict(UNKNOWN, keymaster='qsee_open'))

    def test_categories_and_repeated_same_evidence(self):
        for category, error in [('loader', record(70, 'linker64', LOADER, 'F')),
                                ('qsee_open', OPEN), ('app_load', APP),
                                ('allocator', record(70, 'ion', 'ion_alloc failed')),
                                ('ta_version', record(70, 'Keymaster', 'TA version mismatch'))]:
            with self.subTest(category=category):
                self.assertEqual(classify([start(), error, error, end()]), dict(UNKNOWN, keymaster=category))

    def test_interleaved_services_and_first_abort_only(self):
        lines = [start(), start(GK, 71), OPEN, record(71, 'Gatekeeper', 'get TA version failed'),
                 end(GK, 71), end(), start(), APP, end()]
        self.assertEqual(classify(lines), {'keymaster': 'qsee_open', 'gatekeeper': 'ta_version'})
        self.assertEqual(classify([end(), start(), APP, end()]), UNKNOWN)
        self.assertEqual(classify([start(), end(), start(), APP, end()]), UNKNOWN)

    def test_named_abort_locks_first_result(self):
        for service, name in ((KM, 'keymaster'), (GK, 'gatekeeper')):
            retry = [start(service, 72), record(72, 'ion', 'ion_alloc failed'), end(service, 72)]
            first = [start(service), OPEN, end(service, reason='received SIGABRT')]
            self.assertEqual(classify(first + retry), {**UNKNOWN, name: 'qsee_open'})
            self.assertEqual(classify([first[0], first[2], *retry]), UNKNOWN)
            self.assertEqual(classify([start(service), OPEN, end(service, reason='received SIGABRT2')]), UNKNOWN)

    def test_pid_reuse_after_non_abort(self):
        lines = [start(), OPEN, end(reason='exited with status 6'), start(GK), APP, end(GK)]
        self.assertEqual(classify(lines), dict(UNKNOWN, gatekeeper='app_load'))

    def test_non_abort_signal_ends_pid_ownership(self):
        for signal in ('SIGKILL', 'signal 9', 'SIGTERM', 'signal 15', 'SIGSEGV', 'SIGUSR1'):
            for action in ('received', 'killed by'):
                with self.subTest(signal=signal, action=action):
                    prefix = [start(), OPEN, end(reason=f'{action} {signal}')]
                    abort = end(reason='received SIGABRT')
                    self.assertEqual(classify([*prefix, abort]), UNKNOWN)
                    self.assertEqual(classify([*prefix, start(), APP, abort]), dict(UNKNOWN, keymaster='app_load'))

    def test_unmatched_or_ambiguous_windows(self):
        for lines in ([], [start(), OPEN], [OPEN, start(), end()], [start(), end(), OPEN],
                      [start(), OPEN, end(GK)], [start(), OPEN, end(pid=71)],
                      [start(), OPEN, end(reason='received signal 60')],
                      [start(), start(GK), OPEN, end(GK), end()], [start(), OPEN, start(pid=72), end()],
                      [start(), OPEN, APP, end()], [start(), OPEN, APP, end(), start(), APP, end()],
                      [record(2, 'init', "started service 'keymaster-3-0' has pid 70"), OPEN, end()]):
            self.assertEqual(classify(lines), UNKNOWN)

    def test_reject_wrong_pid_tag_executable_and_lookalikes(self):
        for error in (record(701, 'Keymaster', 'TA version mismatch'),
                      record(70, 'Gatekeeper', 'TA version mismatch'),
                      record(70, 'linker', LOADER.replace(KM, GK)),
                      record(70, 'linker', LOADER.replace(KM, KM + '-' + GK)),
                      record(70, 'ion', 'ion_alloc failed', 'I'),
                      record(70, 'QSEEComAPI', 'Failed to open /dev/qseecom2'),
                      record(70, 'Keymaster', 'TA version mismatch resolved'),
                      record(70, 'Keymaster', 'QSEECom_start_app failed, ion_alloc failed')):
            self.assertEqual(classify([start(), error, end()]), UNKNOWN)

    def test_cli_emits_only_fixed_values(self):
        data = ''.join([start(), record(70, 'linker', LOADER), end()]).encode() + b'\xff\n'
        run = subprocess.run([sys.executable, '-I', '-B', SCRIPT], input=data, capture_output=True, check=True)
        self.assertEqual(run.stderr, b'')
        self.assertEqual(json.loads(run.stdout), dict(UNKNOWN, keymaster='loader'))


if __name__ == '__main__':
    unittest.main()
