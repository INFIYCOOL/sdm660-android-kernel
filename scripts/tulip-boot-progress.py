"""Read one Tulip serial boot from stdin. Emit observations only, never capture text."""

import json
from pathlib import Path
import re
import runpy
import sys


ROOT = Path(__file__).resolve().parents[1]
observations = runpy.run_path(str(ROOT / 'tests/qemu/android_second_stage.py'))
property_observed = observations['property_observed']
PREFIX = re.compile(r'^(?:<\d+>)?(?:\s*\[[^]]+\])*\s*')
REQUEST = re.compile(r"init: starting service '([^']+)'")
START = re.compile(r"init: (?:\.\.\. )?started service '([^']+)' has pid ([1-9]\d*)\b")
EXIT = re.compile(r"init: Service '([^']+)' \(pid ([1-9]\d*)\) "
                  r"(?:(?:received|killed by) (signal \d+|SIG[A-Z][A-Z0-9]*(?:[+-]\d+)?)"
                  r"|exited with status (\d+))\b")
# Every init-reported signal ends PID ownership. Only these two count as aborts.
ABORT_SIGNALS = ('signal 6', 'SIGABRT')
VDC = r"exec \d+ \((?:/system/bin/)?vdc keymaster earlyBootEnded\)"
WAIT = re.compile(rf"init: SVC_EXEC service '({VDC})' pid ([1-9]\d*) (?:\([^)]*\) )?started; waiting\b")


def progress(lines):
    services = {'vendor.qseecomd': 'qseecomd', 'keymaster-3-0': 'keymaster',
                'gatekeeper-1-0': 'gatekeeper', 'keystore2': 'keystore2'}
    starts = {name: set() for name in services.values()}
    aborts = {name: set() for name in services.values()}
    requested = set()
    entered = fatal = zygote = completed = early_error = False
    pending = None
    vdc = 'unobserved'
    for raw in lines:
        line = PREFIX.sub('', raw.strip())
        if line.startswith(('Kernel panic', 'reboot: Restarting system', 'init: InitFatalReboot')):
            fatal = True
            break
        if entered and line in ('init: init first stage started!', 'init: init second stage started!'):
            raise ValueError('Multiple init stages after entry. Supply one boot per report.')
        if line == 'init: init second stage started!':
            entered = True
        if entered and observations['early_boot_error'](line):
            early_error = True
        if not entered or not line.startswith('init: '):
            continue
        request = REQUEST.match(line)
        if request:
            requested.add(request[1])
        start = START.match(line)
        if start:
            if start[1] in services:
                starts[services[start[1]]].add(start[2])
            elif start[1] == 'zygote':
                zygote = True
        wait = WAIT.match(line)
        if wait:
            pending = wait.groups()
            vdc = 'wait_without_exit'
        exit_event = EXIT.match(line)
        if exit_event:
            service, pid, signal, status = exit_event.groups()
            if service in services and signal in ABORT_SIGNALS:
                aborts[services[service]].add(pid)
            if pending == (service, pid):
                vdc = 'exit_zero' if status == '0' else 'failed'
                pending = None
        if zygote and line.count('init: ') == 1 and property_observed(line, 'sys.boot_completed', '1'):
            completed = True

    report = {'second_stage': entered, 'earlyBootEnded': vdc,
              'earlyBootEnded_error_observed': early_error,
              'zygote_requested': 'zygote' in requested, 'zygote_pid_seen': zygote,
              'boot_completed_after_zygote': completed, 'fatal_or_reboot': fatal}
    for service, name in services.items():
        report[name] = {'requested': service in requested, 'started': len(starts[name]),
                        'sigabrt': len(aborts[name]),
                        'repeated_aborts': len(aborts[name]) >= 2}
    return report


if __name__ == '__main__':
    try:
        report = progress(line.decode('utf-8', 'replace') for line in sys.stdin.buffer)
    except ValueError as error:
        sys.exit(str(error))
    print(json.dumps(report, indent=2))
