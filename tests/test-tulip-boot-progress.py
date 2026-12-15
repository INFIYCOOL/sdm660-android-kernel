"""Synthetic serial evidence only."""

import json
from pathlib import Path
import runpy
import subprocess
import sys
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/tulip-boot-progress.py'
progress = runpy.run_path(str(SCRIPT))['progress']
ENTRY = '<6>[ 11.02][ T1] init: init second stage started!\r\n'
ZYGOTE = "init: ... started service 'zygote' has pid 250"
DONE = 'init: processing action (sys.boot_completed=1) from (/system/etc/init/hw/init.rc:5)'
EXEC = "'exec 8 (/system/bin/vdc keymaster earlyBootEnded)'"
WAIT = f'init: SVC_EXEC service {EXEC} pid 60 (uid 0 gid 0+0 context default) started; waiting...'
EXIT = f'init: Service {EXEC} (pid 60) exited with status 0 waiting took 0.1 seconds'


class BootProgress(unittest.TestCase):
    def test_restarts_during_wait(self):
        lines = [ENTRY, WAIT, "init: ... started service 'vendor.qseecomd' has pid 61"]
        for pid in range(100, 186, 2):
            for service, n in [('keymaster-3-0', pid), ('gatekeeper-1-0', pid + 1)]:
                lines += [f"init: starting service '{service}'...",
                          f"init: ... started service '{service}' has pid {n}",
                          f"init: Service '{service}' (pid {n}) received SIGABRT"]
        report = progress(lines)
        for name in ('keymaster', 'gatekeeper'):
            self.assertEqual(report[name], dict(requested=True, started=43, sigabrt=43, repeated_aborts=True))
        self.assertEqual(report['qseecomd']['started'], 1)
        self.assertEqual(report['earlyBootEnded'], 'wait_without_exit')
        self.assertFalse(report['zygote_pid_seen'] or report['boot_completed_after_zygote'])

    def test_duplicate_abort_and_other_exits(self):
        abort = "init: Service 'keymaster-3-0' (pid 8) received signal 6"
        report = progress([ENTRY, abort, abort.replace('signal 6', 'SIGABRT'),
                           abort.replace('8)', '9)').replace('6', '60'),
                           "init: Service 'gatekeeper-1-0' (pid 12) received SIGABRT_EXTRA",
                           "init: Service 'gatekeeper-1-0' (pid 10) exited with status 6",
                           "init: starting service 'gatekeeper-1-0'..."])
        self.assertEqual(report['keymaster']['sigabrt'], 1)
        self.assertFalse(report['keymaster']['repeated_aborts'])
        self.assertEqual(report['gatekeeper'], dict(requested=True, started=0, sigabrt=0, repeated_aborts=False))

    def test_wait_requires_matching_exit(self):
        self.assertEqual(progress([ENTRY, EXIT])['earlyBootEnded'], 'unobserved')
        for event in (EXIT.replace('60', '61'), EXIT.replace('exec 8', 'exec 9'), ZYGOTE):
            self.assertEqual(progress([ENTRY, WAIT, event])['earlyBootEnded'], 'wait_without_exit')
        for event in (EXIT.replace('status 0', 'status 1'), f'init: Service {EXEC} (pid 60) received signal 9',
                      f'init: Service {EXEC} (pid 60) received SIGABRT',
                      f'init: Service {EXEC} (pid 60) killed by SIGTERM'):
            self.assertEqual(progress([ENTRY, WAIT, event])['earlyBootEnded'], 'failed')
        report = progress([ENTRY, WAIT, EXIT])
        self.assertEqual(report['earlyBootEnded'], 'exit_zero')
        self.assertFalse(report['boot_completed_after_zygote'])

    def test_keystore_abort_and_vold_error_survive_zero_command_exit(self):
        error = 'vold: keystore2 Communication with Keystore earlyBootEnded failed error: -129'
        log = [ENTRY, "init: ... started service 'keystore2' has pid 248", WAIT, error,
               "init: Service 'keystore2' (pid 248) received signal 6", EXIT]
        report = progress(log)
        self.assertEqual(report['earlyBootEnded'], 'exit_zero')
        self.assertTrue(report['earlyBootEnded_error_observed'])
        self.assertEqual(report['keystore2']['sigabrt'], 1)
        self.assertFalse(progress([error, ENTRY, WAIT, 'other: ' + error, EXIT])['earlyBootEnded_error_observed'])

    def test_completion_requires_ordered_positive_evidence(self):
        for lines in ([], [ZYGOTE, DONE, ENTRY], [ENTRY, DONE, ZYGOTE],
                      [ENTRY, "init: starting service 'zygote'...", DONE],
                      [ENTRY, ZYGOTE.replace('250', '0'), DONE],
                      [ENTRY, ZYGOTE, 'init: Unable to set property sys.boot_completed=1'],
                      [ENTRY, ZYGOTE, 'init: waiting for sys.boot_completed=1'],
                      [ENTRY, ZYGOTE, 'init: rejected message ' + DONE],
                      [ENTRY, ZYGOTE, 'Kernel panic - not syncing', DONE]):
            self.assertFalse(progress(lines)['boot_completed_after_zygote'])
        for marker in (DONE, "init: Wait for property 'sys.boot_completed=1' took 15ms",
                       'init: start_waiting_for_property("sys.boot_completed", "1"): already set'):
            self.assertTrue(progress([ENTRY, ZYGOTE, marker])['boot_completed_after_zygote'])
        self.assertTrue(progress([ENTRY, ZYGOTE, DONE, 'reboot: Restarting system'])['fatal_or_reboot'])

    def test_one_boot_per_report(self):
        first = 'init: init first stage started!'
        self.assertTrue(progress([first, ENTRY, ZYGOTE, DONE])['boot_completed_after_zygote'])
        for boundary in (first, ENTRY):
            with self.assertRaises(ValueError):
                progress([ENTRY, ZYGOTE, boundary, DONE])

    def test_cli_never_echoes_input(self):
        data = ENTRY.encode() + b'\xfffixture-only\ninit: starting service \'zygote\'...\n'
        result = subprocess.run([sys.executable, '-I', '-B', SCRIPT], input=data, capture_output=True, check=True)
        self.assertNotIn(b'fixture-only', result.stdout + result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report['second_stage'] and report['zygote_requested'])
        self.assertFalse(report['zygote_pid_seen'])


if __name__ == '__main__':
    unittest.main()
