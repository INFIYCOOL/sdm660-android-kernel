"""Summarize the first observed Tulip HAL lifetimes in one serial kernel stream."""

import json
import re
import sys


HALS = {'keymaster-3-0': 'keymaster', 'gatekeeper-1-0': 'gatekeeper'}
STAMP = re.compile(r'(?:<\d+>)?\s*\[\s*([0-9]{1,12})\.([0-9]{1,9})\s*\]\s*'
                   r'(?:\[\s*[TC]\s*\d+\]\s*)?')
START = re.compile(r"init: (?:\.\.\. )?started service '([^']+)' has pid ([1-9][0-9]{0,9})(?=$|[ ,])")
EXIT = re.compile(r"init: Service '([^']+)' \(pid ([1-9][0-9]{0,9})\) "
                  r'(?:(?:received|killed by) (signal [0-9]+|SIG[A-Z][A-Z0-9]*(?:[+-][0-9]+)?)'
                  r'|exited with status [0-9]+)(?=$|[ ,])')
LIFECYCLE = re.compile(r"init: (?:(?:\.\.\. )?started service |Service )'(?:keymaster-3-0|gatekeeper-1-0)'")
GAP = re.compile(r'(?:\*+\s*)?(?:[0-9]+ (?:printk )?messages (?:dropped|lost)|'
                 r'(?:printk: )?(?:dropped|lost) [0-9]+ messages|serial gap|serial reconnect|'
                 r'printk: .*messages dropped)\b', re.I)
FIRST = 'init: init first stage started!'
SECOND = 'init: init second stage started!'


class InvalidWindow(Exception):
    pass


def row(status='missing_start'):
    return dict(status=status, start_us=None, abort_us=None, elapsed_us=None,
                start_resolution_ns=None, abort_resolution_ns=None, excluded_starts=0)


def result(status, rows, stage):
    return dict(status=status, second_stage_seen=stage, origin_verified=False,
                cause='unknown', **{name: rows[service] for service, name in HALS.items()})


def scan(lines):
    rows = {service: row() for service in HALS}
    owners, active, starts = {}, {}, {}
    first = second = activity = False
    previous = None
    for raw in lines:
        if len(raw) > 16384:
            raise InvalidWindow('line_limit')
        if not raw.endswith(b'\n'):
            raise InvalidWindow('truncated')
        line = raw.decode('utf-8').strip()
        match = STAMP.match(line)
        if match:
            seconds, part = match.groups()
            now = int(seconds) * 1_000_000_000 + int(part.ljust(9, '0'))
            resolution = 10 ** (9 - len(part))
            if previous is not None and now < previous:
                raise InvalidWindow('clock_rollback')
            previous = now
            line = line[match.end():]
        elif line.startswith('<'):
            line = re.sub(r'^<\d+>\s*', '', line)
        if GAP.match(line):
            raise InvalidWindow('lost_boundary')
        if line.startswith(('Kernel panic', 'reboot: Restarting system', 'init: InitFatalReboot')):
            raise InvalidWindow('boot_boundary')
        if activity and line.startswith(('Booting Linux', 'Linux version ')):
            raise InvalidWindow('boot_boundary')
        if line in (FIRST, SECOND):
            if activity or second or (first and line == FIRST):
                raise InvalidWindow('boot_boundary')
            first |= line == FIRST
            second |= line == SECOND
            continue

        start, exit_event = START.match(line), EXIT.match(line)
        if not (start or exit_event):
            if LIFECYCLE.match(line) or (not match and re.match(r'^(?:<\d+>)?\[', line)
                                        and 'init: ' in line and any(s in line for s in HALS)):
                raise InvalidWindow('lost_boundary')
            continue
        if not match:
            raise InvalidWindow('missing_time')
        activity = True
        service, pid = (start or exit_event).groups()[:2]
        if pid == '1':
            raise InvalidWindow('invalid_pid')
        owner = owners.get(pid)
        if owner is not None and owner != service:
            if service in HALS or owner in HALS:
                raise InvalidWindow('competing_pid')
        if start:
            if service in HALS and service in active:
                raise InvalidWindow('competing_pid' if active[service] != pid else 'lost_boundary')
            owners[pid] = service
        else:
            owners.pop(pid, None)
        if service not in HALS:
            continue

        current = rows[service]
        if start:
            active[service] = pid
            if service in starts:
                current['excluded_starts'] += 1
                continue
            starts[service] = now
            current.update(status='missing_abort', start_us=now // 1000,
                           start_resolution_ns=resolution)
            continue

        if service not in active:
            raise InvalidWindow('lost_boundary')
        if active.pop(service) != pid:
            raise InvalidWindow('competing_pid')
        if current['excluded_starts']:
            continue
        if exit_event[3] not in ('signal 6', 'SIGABRT'):
            current['status'] = 'non_abort_exit'
        elif now - starts[service] < max(1000, current['start_resolution_ns'], resolution):
            current['status'] = 'ambiguous_time'
        else:
            current.update(status='observed', abort_us=now // 1000, abort_resolution_ns=resolution,
                           elapsed_us=(now - starts[service]) // 1000)

    status = 'observed' if all(r['status'] == 'observed' for r in rows.values()) else 'incomplete'
    if not second and activity:
        status = 'unanchored'
    return result(status, rows, second)


def summarize(lines):
    try:
        return scan(lines)
    except InvalidWindow as error:
        reason = error.args[0]
    except (UnicodeDecodeError, OSError):
        reason = 'invalid_input'
    return result(reason, {service: row('unavailable') for service in HALS}, False)


def compare_timing(report, kernel):
    """Compare only timestamps against an independently checked two-feed kernel fixture."""
    if report['status'] != 'observed':
        return 'unavailable'
    try:
        for service, name in HALS.items():
            events = [e for e in kernel['records'] if e.get('service') == service][:2]
            if len(events) != 2 or [e['kind'] for e in events] != ['start', 'abort']:
                return 'unavailable'
            for event in events:
                key = event['kind']
                stamp, error = event['us'], event['error_us']
                if type(stamp) is not int or type(error) is not int or min(stamp, error) < 0:
                    return 'unavailable'
                # Allow for discarded fractional digits and microsecond conversion.
                tick_ns = report[name][key + '_resolution_ns']
                slack_us = (max(1000, tick_ns) - 1) // 1000
                if abs(stamp - report[name][key + '_us']) > error + slack_us:
                    return 'mismatch'
    except (KeyError, TypeError, AttributeError):
        return 'unavailable'
    return 'timing_agrees'


if __name__ == '__main__':
    report = summarize(iter(lambda: sys.stdin.buffer.readline(16385), b''))
    if sys.argv[1:]:
        if len(sys.argv) != 3 or sys.argv[1] != '--compare':
            sys.exit('Usage: serial-window.py [--compare SYNTHETIC_PAIR_JSON]')
        try:
            with open(sys.argv[2], 'rb') as source:
                data = source.read(1 << 20)
            if len(data) >= 1 << 20:
                raise ValueError
            report['comparison'] = compare_timing(report, json.loads(data)['kernel'])
        except (OSError, ValueError, RecursionError, TypeError, KeyError):
            report['comparison'] = 'unavailable'
    print(json.dumps(report))
    sys.exit(0 if report['status'] == 'observed' and
             report.get('comparison', 'timing_agrees') == 'timing_agrees' else 1)
