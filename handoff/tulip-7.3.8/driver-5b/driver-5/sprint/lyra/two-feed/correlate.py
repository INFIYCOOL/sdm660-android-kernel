"""Offline join of two synthetic feeds with explicit provenance and clock bounds."""

from collections import defaultdict
import json
import os
from pathlib import Path
import re
import runpy
import signal
import sys


CLASSIFIER = Path(__file__).resolve().parents[7] / 'scripts/tulip-first-failure.py'
classifier = runpy.run_path(str(CLASSIFIER))
SERVICES = classifier['SERVICES']
MAX_BYTES = 1 << 20
MAX_SECONDS = 10
MAX_US = MAX_SECONDS * 1_000_000


class Reject(Exception):
    pass


def require(condition, reason='invalid_input'):
    if not condition:
        raise Reject(reason)


def integer(value, low=0, high=10**15):
    require(type(value) is int and low <= value <= high)
    return value


def token(value):
    require(isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', value))
    return value


def validate(feed, identity, kernel):
    require(feed['verified'] is True and (feed['boot'], feed['session']) == identity,
            'identity_conflict')
    require(feed['truncated'] is False, 'truncated')
    require(feed['continuous'] is True, 'lost_interval')
    require(feed['before_early_hal'] is True, 'incomplete_coverage')
    records = feed['records']
    require(isinstance(records, list) and len(records) >= 2, 'truncated')
    previous = -1
    for index, event in enumerate(records):
        require((event['boot'], event['session']) == identity, 'identity_conflict')
        require(integer(event['seq']) == index, 'lost_interval')
        stamp = integer(event['us'])
        require(stamp >= previous, 'clock_conflict')
        previous = stamp
        integer(event['error_us'], 0, MAX_US)
        kind = event['kind']
        if kind == 'gap':
            raise Reject('lost_interval')
        if index in (0, len(records) - 1):
            require(kind == ('begin' if index == 0 else 'end'), 'truncated')
            token(event['marker'])
        elif kernel:
            require(kind in ('start', 'exit', 'abort') and event.get('origin_verified') is True
                    and type(event.get('sender_pid')) is int and event['sender_pid'] == 1
                    and event.get('sender_tag') == 'init', 'unverified_origin')
            integer(event['pid'], 2)
            token(event['service'])
        else:
            require(kind == 'log' and event['level'] in ('E', 'F'))
            integer(event['pid'], 2)
            require(isinstance(event['tag'], str) and isinstance(event['message'], str))
            require(len(event['tag']) <= 128 and len(event['message']) <= 16384)
    duration = records[-1]['us'] - records[0]['us']
    require(0 < duration <= MAX_US, 'clock_conflict')
    return records


def bounds(event):
    return event['us'] - event['error_us'], event['us'] + event['error_us']


def clock_map(kernel, android, ppm):
    """Intersect two independent bounds on kernel time minus Android time."""
    require(kernel[0]['marker'] != kernel[-1]['marker'], 'marker_conflict')
    anchors = []
    for k, a in ((kernel[0], android[0]), (kernel[-1], android[-1])):
        require(k['marker'] == a['marker'], 'marker_conflict')
        anchors.append((a['us'], k['us'] - a['us'], k['error_us'] + a['error_us'], a['error_us']))
    left, right = anchors
    span = right[0] - left[0] + left[3] + right[3]
    excess = abs(right[1] - left[1]) - left[2] - right[2]
    require(excess * 1_000_000 <= span * ppm, 'clock_conflict')

    def project(event):
        low, high = bounds(event)
        intervals = []
        for at, offset, radius, marker_error in anchors:
            distance = max(abs(low - at), abs(high - at)) + marker_error
            drift = (distance * ppm + 999_999) // 1_000_000
            intervals.append((offset - radius - drift, offset + radius + drift))
        left, right = max(pair[0] for pair in intervals), min(pair[1] for pair in intervals)
        require(left <= right, 'clock_conflict')
        return low + left, high + right

    return project


def windows(events):
    active, owners, first, last_exit = {}, {}, {}, {}
    started = set()
    for event in events:
        service, pid = event['service'], event['pid']
        low, high = bounds(event)
        if event['kind'] == 'start':
            require(service not in active and pid not in owners, 'lifetime_conflict')
            require(low > max(last_exit.get(service, -1), last_exit.get(pid, -1)),
                    'ambiguous_order')
            active[service], owners[pid] = event, service
            started.add(service)
        else:
            require(owners.get(pid) == service, 'lifetime_conflict')
            start = active.pop(service)
            del owners[pid]
            require(bounds(start)[1] < low, 'ambiguous_order')
            last_exit[pid] = last_exit[service] = high
            if event['kind'] == 'abort' and service in SERVICES:
                first.setdefault(service, (start, event))
    return first, started


def join(data):
    identity = token(data['kernel']['boot']), token(data['kernel']['session'])
    kernel = validate(data['kernel'], identity, True)
    android = validate(data['android'], identity, False)
    project = clock_map(kernel, android, integer(data['drift_ppm'], 0, 1000))
    begin = max(bounds(kernel[0])[1], project(android[0])[1])
    end = min(bounds(kernel[-1])[0], project(android[-1])[0])
    require(begin < end, 'clock_conflict')
    first, started = windows(kernel[1:-1])
    logs = defaultdict(list)
    for event in android[1:-1]:
        logs[event['pid']].append((*project(event), event))

    result = {}
    for service, name in SERVICES.items():
        if service not in first:
            status = 'missing_abort' if service in started else 'missing_pid1_start'
            result[name] = classifier['finding'](status)
            continue
        start, abort = first[service]
        earliest_start, latest_start = bounds(start)
        earliest_exit, latest_exit = bounds(abort)
        require(begin < earliest_start and latest_exit < end, 'incomplete_coverage')
        hits = set()
        for low, high, event in logs[start['pid']]:
            if high < earliest_start or low > latest_exit:
                continue
            require(latest_start < low and high < earliest_exit, 'ambiguous_order')
            category = classifier['category_for'](service, event['tag'], event['message'])
            if category:
                hits.add(category)
        result[name] = classifier['first_abort'](start['service'], service, hits)
    return result


def rejected(reason):
    return {'status': reason, 'incomplete': True,
            **{name: classifier['finding']('unavailable') for name in SERVICES.values()}}


def correlate(data):
    try:
        rows = join(data)
    except Reject as error:
        return rejected(error.args[0])
    except (KeyError, TypeError, AttributeError, ValueError):
        return rejected('invalid_input')
    missing = any(row['status'] != 'valid_first_evidence' for row in rows.values())
    return {'status': 'incomplete' if missing else 'complete', 'incomplete': missing, **rows}


def unique_object(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


def timeout(signum, frame):
    raise TimeoutError


def main():
    signal.signal(signal.SIGALRM, timeout)
    signal.alarm(MAX_SECONDS)
    try:
        payload = bytearray()
        while len(payload) < MAX_BYTES:
            chunk = os.read(0, min(16384, MAX_BYTES - len(payload)))
            if not chunk:
                break
            payload.extend(chunk)
        require(len(payload) < MAX_BYTES, 'byte_limit')
        data = json.loads(payload.decode('utf-8'), object_pairs_hook=unique_object)
        report = correlate(data)
    except TimeoutError:
        report = rejected('timeout')
    except Reject as error:
        report = rejected(error.args[0])
    except (ValueError, RecursionError, OSError):
        report = rejected('invalid_input')
    finally:
        signal.alarm(0)
    print(json.dumps(report))
    return int(report['incomplete'])


if __name__ == '__main__':
    sys.exit(main())
