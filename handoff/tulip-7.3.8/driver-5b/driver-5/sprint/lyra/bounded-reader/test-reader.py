"""Offline CLI and pipe checks using synthetic threadtime only."""

import itertools
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().with_name('read-first-crash.py')
CMD = [sys.executable, '-I', '-B', str(SCRIPT)]
reader = runpy.run_path(str(SCRIPT))
fixtures = runpy.run_path(str(reader['CLASSIFIER'].parents[1] / 'tests/test-tulip-first-failure.py'))
record, start, end = (fixtures[name] for name in ('record', 'start', 'end'))
ENTRY, OPEN, APP, GK = (fixtures[name] for name in ('ENTRY', 'OPEN', 'APP', 'GK'))
BEGIN = ENTRY + start() + start(GK, 81)
ALLOC = record(81, 'ion', 'ion_alloc failed')
LAST = end(GK, 81, 'received SIGABRT')
PAIR = (BEGIN + OPEN + ALLOC + end() + LAST).encode()


def row(status, category='unknown'):
    return {'status': status, 'category': category}


KM_OK = row('valid_first_evidence', 'qsee_open')
GK_OK = row('valid_first_evidence', 'allocator')
CONFLICT = row('conflicting_evidence')
NO_ABORT = row('missing_abort')
NO_START = row('missing_pid1_start')


class Reader(unittest.TestCase):
    def check_cli(self, data, stop, km, gk, *, truncated=False, incomplete=True,
                  options=(), hold_open=False):
        with subprocess.Popen([*CMD, *options], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as child:
            try:
                if hold_open:
                    child.stdin.write(data)
                    child.stdin.flush()
                    # The reader must finish while the writer is still connected.
                    child.wait(timeout=2)
                    out, err = child.stdout.read(), child.stderr.read()
                else:
                    out, err = child.communicate(data, timeout=3)
            finally:
                if child.poll() is None:
                    child.kill()
        self.assertEqual(err, b'')
        self.assertEqual(child.returncode, int(incomplete))
        self.assertEqual(json.loads(out), {'stop': stop, 'incomplete': incomplete,
                                          'truncated': truncated, 'keymaster': km, 'gatekeeper': gk})

    def test_both_first_aborts_finish_on_open_pipe(self):
        self.check_cli(PAIR, 'both_aborts', KM_OK, GK_OK, incomplete=False, hold_open=True)

    def test_deadline_with_empty_pipe_and_unterminated_abort(self):
        for data, km, gk in ((b'', NO_START, NO_START), (PAIR[:-1], KM_OK, NO_ABORT)):
            with self.subTest(size=len(data)):
                self.check_cli(data, 'timeout', km, gk, truncated=True,
                               options=('--timeout-ms', '100'), hold_open=True)

    def test_deadline_also_applies_to_buffered_records(self):
        read_fd, write_fd = os.pipe()
        try:
            os.write(write_fd, BEGIN.encode() + b'noise\n' * 100 + PAIR)
            ticks = itertools.count(0, 0.001)
            with patch.object(reader['time'], 'monotonic', side_effect=ticks.__next__):
                report = reader['read_report'](fixtures['parser'], read_fd, 20, 4096)
        finally:
            os.close(write_fd)
            os.close(read_fd)
        self.assertEqual(report, {'stop': 'timeout', 'incomplete': True, 'truncated': True,
                                  'keymaster': NO_ABORT, 'gatekeeper': NO_ABORT})

    def test_read_failure_preserves_only_complete_records(self):
        read_fd, write_fd = os.pipe()
        try:
            os.write(write_fd, b'input')
            with patch.object(os, 'read', side_effect=[(BEGIN + OPEN + end()).encode(),
                                                      OSError('SYNTHETIC_MARKER')]):
                report = reader['read_report'](fixtures['parser'], read_fd, 1000, 4096)
        finally:
            os.close(write_fd)
            os.close(read_fd)
        self.assertEqual(report, {'stop': 'read_error', 'incomplete': True, 'truncated': True,
                                  'keymaster': KM_OK, 'gatekeeper': NO_ABORT})

    def test_byte_limit_honors_only_whole_lines_and_never_overreads(self):
        for cap in (len(PAIR) - 1, len(PAIR)):
            with self.subTest(cap=cap):
                read_fd, write_fd = os.pipe()
                try:
                    payload = PAIR + b'extra\n'
                    os.write(write_fd, payload)
                    os.close(write_fd)
                    report = reader['read_report'](fixtures['parser'], read_fd, 1000, cap)
                    self.assertEqual(os.read(read_fd, 4096), payload[cap:])
                finally:
                    os.close(read_fd)
                cut = cap < len(PAIR)
                self.assertEqual(report, {'stop': 'byte_limit' if cut else 'both_aborts',
                                          'truncated': cut, 'incomplete': cut, 'keymaster': KM_OK,
                                          'gatekeeper': NO_ABORT if cut else GK_OK})

    def test_open_pipe_byte_limit_at_record_boundary(self):
        self.check_cli(PAIR, 'byte_limit', NO_ABORT, NO_ABORT, options=('--max-bytes', str(len(BEGIN))),
                       truncated=True, hold_open=True)

    def test_eof_distinguishes_missing_input_and_partial_line(self):
        self.check_cli(b'', 'eof', NO_START, NO_START)
        self.check_cli(PAIR[:-1], 'partial_eof', KM_OK, NO_ABORT, truncated=True)
        self.check_cli((BEGIN + OPEN + end()).encode(), 'eof', KM_OK, NO_ABORT)

    def test_line_limit_and_split_records(self):
        limit = reader['MAX_LINE']
        self.check_cli(b'x' * limit + b'\n' + PAIR, 'both_aborts', KM_OK, GK_OK, incomplete=False)
        self.check_cli(b'x' * (limit + 1) + b'\n' + PAIR, 'line_limit', NO_START, NO_START,
                       truncated=True)
        self.check_cli(b'x' * 4090 + b'\n' + PAIR, 'both_aborts', KM_OK, GK_OK, incomplete=False)

    def test_conflict_is_local_and_retry_cannot_repair_it(self):
        events = BEGIN + OPEN + APP + end() + start() + OPEN + end() + ALLOC + LAST
        self.check_cli(events.encode(), 'both_aborts', CONFLICT, GK_OK, hold_open=True)

    def test_abort_without_start_or_matching_error_can_finish(self):
        events = ENTRY + end() + start(GK, 81) + OPEN + LAST
        self.check_cli(events.encode(), 'both_aborts', NO_START, row('missing_matching_error'),
                       hold_open=True)

    def test_fake_exit_and_repeated_hal_do_not_stop_stream(self):
        fake = record(2, 'init', f"Service '{GK}' (pid 81) received SIGABRT", 'I')
        events = BEGIN + OPEN + end() + end() + fake + end(GK, 81, 'exited with status 6')
        self.check_cli(events.encode(), 'eof', KM_OK, NO_ABORT)

    def test_boot_and_clock_conflicts_end_immediately(self):
        for marker in (ENTRY, ALLOC.replace('01-01 00:00:01.123', '21.000')):
            data = (BEGIN + OPEN + end() + marker + LAST).encode()
            self.check_cli(data, 'stream_conflict', CONFLICT, CONFLICT, hold_open=True)

    def test_redaction_and_scope_end_at_second_abort(self):
        message = fixtures['LOADER'].replace('fixture.so', 'SYNTHETIC_MARKER.so')
        events = BEGIN + record(70, 'linker', message, 'F') + ALLOC + end() + LAST + ENTRY
        data = b'\xffSYNTHETIC_MARKER\x00\n' + events.encode()
        self.check_cli(data, 'both_aborts', row('valid_first_evidence', 'loader'), GK_OK,
                       incomplete=False)

    def test_option_errors_are_fixed_and_limits_cannot_be_raised(self):
        for flag, value in (('--max-bytes', '0'), ('--max-bytes', '1048577'),
                            ('--timeout-ms', '-1'), ('--timeout-ms', '10001'),
                            ('--timeout-ms', 'SYNTHETIC_MARKER')):
            result = subprocess.run([*CMD, flag, value], input=b'', capture_output=True, timeout=2)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b'')
            self.assertEqual(result.stderr, b'Invalid reader options. Use --help.\n')


if __name__ == '__main__':
    unittest.main()
