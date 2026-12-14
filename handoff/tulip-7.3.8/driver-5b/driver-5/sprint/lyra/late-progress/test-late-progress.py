"""Synthetic evidence only. Each fixture represents one finite stream."""

import itertools
import json
from pathlib import Path
import runpy
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT / 'check-late-progress.py'
check = runpy.run_path(str(SCRIPT))['check']
GOOD = (ROOT / 'complete.synthetic').read_text().splitlines()
ENTRY, START, FORK, ENTER, DONE = GOOD


def init(message):
    return 'boot=A 15.000 1 1 I init: ' + message


class LateProgress(unittest.TestCase):
    def test_three_affirmative_property_forms(self):
        first = 'boot=A 9.999999 1 1 I init: init first stage started!'
        for done in (DONE, init("Wait for property 'sys.boot_completed=1' took 15ms"),
                     init('start_waiting_for_property("sys.boot_completed", "1"): already set')):
            self.assertEqual(check([first, *GOOD[:-1], done]),
                             dict(status='complete', zygote=True, system_server=True, boot_completed=True))

    def test_incomplete_prefixes(self):
        for length in range(5):
            self.assertEqual(check(GOOD[:length]), dict(status='incomplete', zygote=length >= 2,
                                                       system_server=length >= 4, boot_completed=False))

    def test_order_independent_of_timestamps(self):
        for permutation in itertools.permutations(range(5)):
            events = [GOOD[i].replace(f'{10+i}.000', '20.000') for i in permutation]
            self.assertEqual(check(events)['status'] == 'complete', permutation == tuple(range(5)))

    def test_requests_denials_and_wrong_identity_are_insufficient(self):
        for index, replacement in (
                (0, ENTRY.replace('1 1 I', '2 1 I')),
                (1, START.split('...')[0] + "starting service 'zygote'..."),
                (1, START.replace('pid 250', 'pid 1')),
                (2, FORK.replace('250 250', '77 250')),
                (2, FORK.replace('process 310', 'process 250')),
                (3, ENTER.replace('310 310', '80 310')),
                (3, ENTER.replace('I SystemServer', 'E SystemServer')),
                (3, ENTER.replace('SystemServer:', 'Other:')),
                (4, DONE.replace('1 1 I', '2 1 I')),
                (4, init('Unable to set property sys.boot_completed=1')),
                (4, init('waiting for sys.boot_completed=1')),
                (4, init('processing action (sys.boot_completed=1) failed'))):
            events = GOOD.copy()
            events[index] = replacement
            self.assertNotEqual(check(events)['status'], 'complete')

    def test_restarts_even_after_completion(self):
        for event in (init("Service 'zygote' (pid 250) received SIGTERM"),
                      init("Service 'zygote' (pid 250) exited with status 0"),
                      init("restarting service 'zygote'"), init('InitFatalReboot'),
                      init("Control message: Processed ctl.restart for 'zygote' from pid: 33"),
                      init("Sending signal 9 to service 'zygote' (pid 250) process group..."),
                      init('processing action (sys.boot_completed=0)'),
                      init('reboot: Restarting system'), init('Kernel panic - not syncing'),
                      START.replace('11.000', '15.000'), FORK.replace('12.000', '15.000'),
                      ENTER.replace('13.000', '15.000'),
                      'boot=A 15.000 250 250 E Zygote: System server process 310 has died. Restarting Zygote!'):
            self.assertEqual(check([*GOOD, event]), dict(status='restart', zygote=False,
                                                        system_server=False, boot_completed=False))
        restart = init("Service 'zygote' (pid 250) received signal 9").replace('15.000', '12.500')
        self.assertEqual(check([*GOOD[:3], restart, *GOOD[3:]])['status'], 'restart')

    def test_pid_reassignment_and_unrelated_service(self):
        other = init("... started service 'unrelated' has pid 450")
        self.assertEqual(check([*GOOD, other])['status'], 'complete')
        for pid in ('250', '310'):
            self.assertEqual(check([*GOOD, other.replace('450', pid)])['status'], 'identity_conflict')

    def test_cross_boot_and_clock_boundaries(self):
        for split in range(1, 5):
            events = GOOD[:split] + [line.replace('boot=A', 'boot=B') for line in GOOD[split:]]
            self.assertEqual(check(events)['status'], 'boot_conflict')
        for extra in (init('init first stage started!'), init('init second stage started!'),
                      DONE.replace('14.000', '13.999999999')):
            self.assertEqual(check([*GOOD, extra])['status'], 'boot_conflict')
        for extra in (DONE[7:], DONE.replace('14.000', '01-01 00:00:15.123')):
            self.assertEqual(check([*GOOD, extra])['status'], 'invalid_record')

    def test_cli_rejects_malformed_tail_without_echoing_input(self):
        data = (ROOT / 'complete.synthetic').read_bytes()
        for tail, status in ((b'', 'complete'), (b'\xffSYNTHETIC_MARKER\n', 'invalid_record')):
            result = subprocess.run([sys.executable, '-I', '-B', SCRIPT], input=data + tail,
                                    capture_output=True, timeout=3)
            self.assertEqual(result.stderr, b'')
            self.assertEqual(result.returncode, int(bool(tail)))
            self.assertEqual(json.loads(result.stdout), dict(status=status, zygote=not tail,
                                                             system_server=not tail, boot_completed=not tail))


if __name__ == '__main__':
    unittest.main()
