"""Portable tests using only the adjacent synthetic serial fixture."""

import json
from pathlib import Path
import runpy
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT / 'serial-window.py'
API = runpy.run_path(str(SCRIPT))
summarize = API['summarize']
compare = API['compare_timing']
SERIAL = (ROOT / 'window.synthetic').read_bytes().splitlines(keepends=True)
FIRST, SECOND, REQUEST, KM, GK, GK_END, KM_END, RETRY, RETRY_END = SERIAL


class SerialWindow(unittest.TestCase):
    def rejected(self, lines, expected):
        report = summarize(lines)
        self.assertEqual(report['status'], expected)
        for hal in ('keymaster', 'gatekeeper'):
            self.assertEqual(report[hal]['status'], 'unavailable')
            self.assertIsNone(report[hal]['elapsed_us'])

    def test_first_lifetimes_and_same_pid_retry(self):
        result = summarize(SERIAL)
        self.assertEqual(result['status'], 'observed')
        self.assertEqual(result['keymaster'], dict(status='observed', start_us=1100000,
                         abort_us=1300000, elapsed_us=200000, start_resolution_ns=1000,
                         abort_resolution_ns=1000, excluded_starts=1))
        self.assertEqual(result['gatekeeper']['elapsed_us'], 140000)
        self.assertEqual(result['gatekeeper']['excluded_starts'], 0)
        self.assertFalse(result['origin_verified'])
        self.assertEqual(result['cause'], 'unknown')

    def test_retry_after_non_abort_cannot_fill_first_window(self):
        for reason in (b'received SIGTERM', b'exited with status 6', b'killed by signal 60'):
            events = SERIAL[:6] + [KM_END.replace(b'received signal 6', reason),
                                   RETRY.replace(b'pid 70', b'pid 92'), RETRY_END.replace(b'pid 70', b'pid 92')]
            result = summarize(events)
            self.assertEqual(result['status'], 'incomplete')
            self.assertEqual(result['keymaster']['status'], 'non_abort_exit')
            self.assertIsNone(result['keymaster']['abort_us'])
            self.assertEqual(result['gatekeeper']['status'], 'observed')

    def test_requests_and_missing_boundaries(self):
        self.assertEqual(summarize([SECOND, REQUEST])['keymaster']['status'], 'missing_start')
        self.assertEqual(summarize(SERIAL[:6])['keymaster']['status'], 'missing_abort')
        self.assertEqual(summarize(SERIAL[2:])['status'], 'unanchored')
        for events in ([SECOND, KM_END], [SECOND, KM, KM], [SECOND, KM, RETRY],
                       [SECOND, KM, KM_END, RETRY_END], [SECOND, KM, KM_END[:-4] + b'\n']):
            self.rejected(events, 'lost_boundary')

    def test_competing_services_and_pids(self):
        for event in (GK.replace(b'pid 81', b'pid 70'), KM.replace(b'pid 70', b'pid 72'),
                      KM_END.replace(b'pid 70', b'pid 99'), KM.replace(b'keymaster-3-0', b'other')):
            self.rejected([SECOND, KM, event], 'competing_pid')
        self.rejected([SECOND, KM.replace(b'pid 70', b'pid 1')], 'invalid_pid')

    def test_boundary_after_success_invalidates_report(self):
        for marker in (b'init: init first stage started!', b'init: init second stage started!',
                       b'reboot: Restarting system', b'Kernel panic - not syncing', b'init: InitFatalReboot'):
            self.rejected(SERIAL + [b'[ 2.000] ' + marker + b'\n'], 'boot_boundary')
        self.rejected(SERIAL + [b'[ 0.310] unrelated\n'], 'clock_rollback')
        self.rejected(SERIAL + [b'<6>Booting Linux on physical CPU\n'], 'boot_boundary')
        for lost in (b'** 4 printk messages dropped **', b'serial reconnect', b'serial gap',
                     b'<4> ** 2 printk messages dropped **'):
            self.rejected(SERIAL + [lost + b'\n'], 'lost_boundary')

    def test_precision_missing_time_and_ties(self):
        result = summarize([SECOND, KM.replace(b'1.100000', b'1.100000999'),
                            KM_END.replace(b'1.300000', b'1.300')])['keymaster']
        self.assertEqual(result['start_resolution_ns'], 1)
        self.assertEqual(result['abort_resolution_ns'], 1000000)
        self.assertEqual(result['elapsed_us'], 199999)
        tied = KM_END.replace(b'1.300000', b'1.100000')
        self.assertEqual(summarize([SECOND, KM, tied])['keymaster']['status'], 'ambiguous_time')
        self.rejected([SECOND, KM[KM.index(b'init:'):]], 'missing_time')

    def test_compare_kernel_timestamps_and_error_bounds(self):
        kernel = {'records': [dict(service=s, kind=k, us=t, error_us=5) for s, k, t in (
            ('keymaster-3-0', 'start', 1100005), ('gatekeeper-1-0', 'start', 1110000),
            ('gatekeeper-1-0', 'abort', 1250000), ('keymaster-3-0', 'abort', 1300000))]}
        result = summarize(SERIAL)
        self.assertEqual(compare(result, kernel), 'timing_agrees')
        kernel['records'][0]['us'] += 1
        self.assertEqual(compare(result, kernel), 'mismatch')
        kernel['records'].pop()
        self.assertEqual(compare(result, kernel), 'unavailable')
        self.assertEqual(compare(summarize(SERIAL[2:]), kernel), 'unavailable')

    def test_cli_fixed_output_and_truncation(self):
        data = b''.join(SERIAL).replace(b'pid 70', b'pid 773355').replace(b'[    T1]', b'[  T892]')
        for tail, status in ((b'SYNTHETIC_MARKER\n', 'observed'), (b'partial', 'truncated'),
                             (b'\xff\n', 'invalid_input'), (b'x' * 16385, 'line_limit')):
            run = subprocess.run([sys.executable, '-I', '-B', SCRIPT], input=data + tail,
                                 capture_output=True, timeout=3)
            self.assertEqual(run.returncode, int(status != 'observed'))
            self.assertEqual(run.stderr, b'')
            self.assertEqual(json.loads(run.stdout)['status'], status)
            for token in (b'SYNTHETIC_MARKER', b'773355', b'T892', b'init:'):
                self.assertNotIn(token, run.stdout)


if __name__ == '__main__':
    unittest.main()
