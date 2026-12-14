"""All input is synthetic, including identity and clock assertions."""

import json
from pathlib import Path
import runpy
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT / 'correlate.py'
module = runpy.run_path(str(SCRIPT))
correlate = module['correlate']
PAIR = (ROOT / 'pair.synthetic.json').read_bytes()
KM = {'status': 'valid_first_evidence', 'category': 'qsee_open'}
GK = {'status': 'valid_first_evidence', 'category': 'allocator'}
UNKNOWN = {'status': 'unavailable', 'category': 'unknown'}
GOOD = {'status': 'complete', 'incomplete': False, 'keymaster': KM, 'gatekeeper': GK}


class Correlation(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(PAIR)
        self.kernel = self.data['kernel']['records']
        self.android = self.data['android']['records']

    def reject(self, reason):
        self.assertEqual(correlate(self.data), {'status': reason, 'incomplete': True,
                                               'keymaster': UNKNOWN, 'gatekeeper': UNKNOWN})

    def cli(self, payload, expected, code=1):
        result = subprocess.run([sys.executable, '-I', '-B', SCRIPT], input=payload,
                                capture_output=True, timeout=3)
        self.assertEqual(result.returncode, code)
        self.assertEqual(result.stderr, b'')
        self.assertEqual(json.loads(result.stdout), expected)

    def test_offset_and_drift(self):
        self.assertEqual(correlate(self.data), GOOD)
        self.android[-1]['us'] += 35
        self.assertEqual(correlate(self.data), GOOD)
        self.android[-1]['us'] += 500
        self.reject('clock_conflict')

    def test_clock_drift_threshold_without_rounding_slack(self):
        self.kernel[-1]['us'] += 90  # 40 us marker error plus 50 us drift.
        self.assertEqual(correlate(self.data), GOOD)
        self.kernel[-1]['us'] += 1
        self.reject('clock_conflict')

    def test_start_and_exit_overlap_with_marker_error_and_drift(self):
        self.android[1]['us'] = 600033
        self.reject('ambiguous_order')
        self.data['drift_ppm'] = 0
        self.assertEqual(correlate(self.data), GOOD)
        self.android[1]['us'] = 600030  # Exactly touches latest possible start.
        self.reject('ambiguous_order')
        self.android[1]['us'] = 650000
        self.android[2]['us'] = 749970
        self.reject('ambiguous_order')

    def test_wrong_or_unverified_boot_and_reconnect(self):
        for obj, key, value in ((self.data['android'], 'boot', 'boot-B'),
                                (self.data['kernel'], 'verified', False),
                                (self.android[1], 'session', 'run-B'),
                                (self.kernel[3], 'boot', 'boot-B')):
            old, obj[key] = obj[key], value
            self.reject('identity_conflict')
            obj[key] = old

    def test_serial_text_never_proves_pid_one(self):
        event = self.kernel[1]
        event['text'] = "init: ... started service 'keymaster-3-0' has pid 70"
        for key, value in (('sender_pid', 2), ('sender_pid', True), ('sender_tag', 'other'),
                           ('origin_verified', False), ('kind', 'serial')):
            old, event[key] = event[key], value
            self.reject('unverified_origin')
            event[key] = old
        del event['sender_pid']
        self.reject('unverified_origin')

    def test_lost_interval_and_late_start(self):
        for feed in self.data['kernel'], self.data['android']:
            feed['continuous'] = False
            self.reject('lost_interval')
            feed['continuous'] = True
            feed['before_early_hal'] = False
            self.reject('incomplete_coverage')
            feed['before_early_hal'] = True
        self.kernel[2]['seq'] += 1
        self.reject('lost_interval')
        self.kernel[2]['seq'] -= 1
        self.android[2]['kind'] = 'gap'
        self.reject('lost_interval')

    def test_truncation_even_after_both_aborts(self):
        for feed in self.data['kernel'], self.data['android']:
            feed['truncated'] = True
            self.reject('truncated')
            feed['truncated'] = False
            tail = feed['records'].pop()
            self.reject('truncated')
            feed['records'].append(tail)

    def test_unpaired_marker_and_insufficient_end_coverage(self):
        self.android[-1]['marker'] = 'other'
        self.reject('marker_conflict')
        self.android[-1].update(marker='right', us=800010)
        self.kernel[-1]['us'] = 1300010
        self.reject('incomplete_coverage')

    def test_clock_rollback_and_pid_collision(self):
        self.android[2]['us'] = 640000
        self.reject('clock_conflict')
        self.android[2]['us'] = 700000
        self.kernel[2]['pid'] = 70
        self.reject('lifetime_conflict')

    def test_reused_pid_retry_cannot_change_or_fill_first_abort(self):
        self.kernel[-1]['seq'] = 7
        self.kernel[-1:-1] = [dict(self.kernel[1], seq=5, us=1400000),
                              dict(self.kernel[4], seq=6, us=1600000)]
        self.android[-1]['seq'] = 4
        self.android.insert(-1, dict(self.android[1], seq=3, us=950000,
                                    message='QSEECom_start_app failed'))
        self.assertEqual(correlate(self.data), GOOD)
        self.android[1]['pid'] = 95
        self.assertEqual(correlate(self.data), {'status': 'incomplete', 'incomplete': True,
                         'keymaster': {'status': 'missing_matching_error', 'category': 'unknown'},
                         'gatekeeper': GK})

    def test_ordinary_exit_and_conflicting_categories(self):
        self.kernel[4]['kind'] = 'exit'
        self.assertEqual(correlate(self.data)['keymaster']['status'], 'missing_abort')
        self.kernel[4]['kind'] = 'abort'
        self.android[2]['pid'] = 70
        self.assertEqual(correlate(self.data)['keymaster']['status'], 'conflicting_evidence')

    def test_cli_redaction_invalid_json_and_byte_cap(self):
        self.cli(PAIR.replace(b'boot-A', b'SYNTHETIC_MARKER'), GOOD, 0)
        for payload, reason in ((PAIR[:-15], 'invalid_input'), (b'{"a":1,"a":2}', 'invalid_input'),
                                (b'x' * (1 << 20), 'byte_limit')):
            self.cli(payload, dict(status=reason, incomplete=True, keymaster=UNKNOWN, gatekeeper=UNKNOWN))

    def test_deadline_on_stalled_input(self):
        # Shorten the deadline in the isolated process and leave its writer open.
        code = ("import runpy, sys\n"
                "main = runpy.run_path(sys.argv[1])['main']\n"
                "main.__globals__['MAX_SECONDS'] = 1\n"
                "sys.exit(main())")
        with subprocess.Popen([sys.executable, '-I', '-B', '-c', code, SCRIPT], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            try:
                child.stdin.write(PAIR[:100])
                child.stdin.flush()
                self.assertEqual(child.wait(timeout=3), 1)
                self.assertEqual(child.stderr.read(), b'')
                self.assertEqual(json.loads(child.stdout.read()), dict(status='timeout', incomplete=True,
                                                                       keymaster=UNKNOWN, gatekeeper=UNKNOWN))
            finally:
                if child.poll() is None:
                    child.kill()


if __name__ == '__main__':
    unittest.main()
