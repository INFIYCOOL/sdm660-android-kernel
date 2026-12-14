"""Classify evidence preceding the first init-reported SIGABRT per Tulip HAL.

Read one chronological logcat -v threadtime stream, optionally with -v monotonic.
Mixed timestamp formats, decreasing monotonic time and explicit reboot boundaries
invalidate both results.
Only PID 1 init records delimit service lifetimes. Missing boundaries or
conflicting categories can leave a result unknown. Evidence is not a diagnosis.
Use --evidence to include the status of each HAL's first observed abort.
"""

import json
from pathlib import Path
import re
import runpy
import sys


boot = runpy.run_path(str(Path(__file__).with_name('tulip-boot-progress.py')))
SERVICES = {'keymaster-3-0': 'keymaster', 'gatekeeper-1-0': 'gatekeeper'}
RECORD = re.compile(r'(?:\d\d-\d\d \d\d:\d\d:\d\d\.\d+|(\d{1,12}\.\d{3}(?:\d{3}){0,2}))\s+'
                    r'([1-9]\d*)\s+[1-9]\d*\s+'
                    r'([VDIWEF])\s+([^:\s]+)\s*:\s*(.+)', re.ASCII)
ERRORS = {
    'loader': (('linker', 'linker64'), r'CANNOT LINK EXECUTABLE "([^"]+)": '
               r'(?:library "[^"]+" not found|cannot locate symbol "[^"]+")'),
    'qsee_open': (('qseecomapi',), r'(?:failed to open /dev/qseecom(?: device)?|open\(/dev/qseecom\) failed)'),
    'allocator': (('qseecomapi', 'ion', 'dmabufheap'),
                  r'(?:Cannot open ION device|(?:ion_alloc|DMA_HEAP_IOCTL_ALLOC|dma_buf_heap_alloc) failed)'),
    'app_load': (('qseecomapi', 'keymasterutils'),
                 r'(?:Loading keymaster app|QSEECom_start_app|QSEECOM_IOCTL_LOAD_APP_REQ) failed'),
    'ta_version': (('qseecomapi', 'keymasterutils'),
                   r'(?:TA version mismatch|(?:get TA version|TA version query|(?:get|set)_version status) failed)'),
}
DETAIL = r'(?:: (?:Permission denied|No such file or directory|-?\d+))?'


def category_for(service, tag, message):
    name = SERVICES[service]
    for category, (tags, pattern) in ERRORS.items():
        found = re.fullmatch(pattern + DETAIL, message, re.I)
        if found:
            if tag.lower() not in (*tags, service, name, name + 'haldevice'):
                return 'unknown'
            if category == 'loader':
                tokens = re.split('[^a-z0-9]+', Path(found[1]).name.lower())
                if set(tokens).intersection(SERVICES.values()) != {name}:
                    return 'unknown'
            return category


def finding(status, category='unknown'):
    return {'status': status, 'category': category}


def conflicting_stream():
    return {name: finding('conflicting_evidence') for name in SERVICES.values()}


def first_abort(owner, service, hits):
    if owner is None and not hits:
        return finding('missing_pid1_start')
    if owner != service or 'unknown' in hits or len(hits) > 1:
        return finding('conflicting_evidence')
    if not hits:
        return finding('missing_matching_error')
    return finding('valid_first_evidence', next(iter(hits)))


def check_evidence(lines):
    active, result = {}, {}
    started = set()
    seen_first_stage = seen_init_activity = False
    monotonic = previous = None
    evidence = {service: set() for service in SERVICES}
    for line in lines:
        record = RECORD.fullmatch(line.strip())
        if not record:
            continue
        stamp, pid, priority, tag, message = record.groups()
        if monotonic is None:
            monotonic = stamp is not None
        if monotonic != (stamp is not None):
            return conflicting_stream()
        if stamp is not None:
            seconds, fraction = stamp.split('.')
            current = (int(seconds), fraction.ljust(9, '0'))
            if previous is not None and current < previous:
                return conflicting_stream()
            previous = current
        if pid == '1' and tag == 'init':
            if re.match(r'InitFatalReboot\b', message):
                return conflicting_stream()
            if message == 'init first stage started!':
                if seen_first_stage or seen_init_activity:
                    return conflicting_stream()
                seen_first_stage = True
                continue
            if message == 'init second stage started!':
                # A new boot can reuse both a service name and its former PID.
                if seen_init_activity:
                    return conflicting_stream()
                seen_init_activity = True
                continue
            event = 'init: ' + message
            start, end = boot['START'].match(event), boot['EXIT'].match(event)
            if not (start or end):
                continue
            seen_init_activity = True
            service, child = (start or end).groups()[:2]
            # Overlapping owners or an inconsistent exit invalidate the window.
            owner = active.get(child)
            if owner in SERVICES and owner != service:
                evidence[owner].add('unknown')
            if start:
                if service in SERVICES:
                    started.add(service)
                    if child == '1' or owner or service in active.values():
                        evidence[service].add('unknown')
                active[child] = service
                continue
            active.pop(child, None)
            if service not in SERVICES or service in result:
                continue
            hits = evidence[service]
            if service in active.values():
                hits.add('unknown')
            if end[3] in boot['ABORT_SIGNALS']:
                result[service] = first_abort(owner, service, hits)
            if service not in active.values():
                hits.clear()
            continue
        service = active.get(pid)
        if service in SERVICES and service not in result and priority in ('E', 'F'):
            category = category_for(service, tag, message)
            if category:
                evidence[service].add(category)
    for service in SERVICES:
        if service not in result:
            hits = evidence[service]
            if 'unknown' in hits or len(hits) > 1:
                result[service] = finding('conflicting_evidence')
            else:
                result[service] = finding('missing_abort' if service in started else 'missing_pid1_start')
    return {name: result[service] for service, name in SERVICES.items()}


def classify(lines):
    return {name: row['category'] for name, row in check_evidence(lines).items()}


if __name__ == '__main__':
    if sys.argv[1:] not in ([], ['--evidence']):
        sys.exit('Usage: tulip-first-failure.py [--evidence]')
    report = check_evidence if sys.argv[1:] else classify
    print(json.dumps(report(line.decode('utf-8', 'replace') for line in sys.stdin.buffer)))
