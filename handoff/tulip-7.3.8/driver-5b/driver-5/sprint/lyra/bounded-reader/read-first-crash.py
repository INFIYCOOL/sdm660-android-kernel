"""Bound a single POSIX stdin stream and classify complete threadtime lines."""

import argparse
import json
import os
from pathlib import Path
import runpy
import select
import sys
import time


CLASSIFIER = Path(__file__).resolve().parents[7] / 'scripts/tulip-first-failure.py'
MAX_MS = 10_000
MAX_BYTES = 1 << 20
MAX_LINE = 16 * 1024  # Bytes before LF.


class Options(argparse.ArgumentParser):
    def error(self, message):
        # argparse's normal errors can echo the supplied arguments.
        self.exit(2, 'Invalid reader options. Use --help.\n')


class Window:
    def __init__(self, fd, timeout_ms, max_bytes):
        self.fd = fd
        self.deadline = time.monotonic() + timeout_ms / 1000
        self.remaining = max_bytes
        # check_evidence can return immediately on a boot or clock conflict
        # without asking the iterator for another line.
        self.stop = 'stream_conflict'

    def lines(self):
        pending = b''
        while self.remaining:
            wait = self.deadline - time.monotonic()
            if (wait <= 0 or not select.select([self.fd], [], [], wait)[0]
                    or time.monotonic() >= self.deadline):
                self.stop = 'timeout'
                return
            chunk = os.read(self.fd, min(4096, self.remaining))
            if not chunk:
                self.stop = 'partial_eof' if pending else 'eof'
                return
            self.remaining -= len(chunk)
            parts = chunk.split(b'\n')
            parts[0] = pending + parts[0]
            pending = parts.pop()
            for raw in parts:
                if time.monotonic() >= self.deadline:
                    self.stop = 'timeout'
                    return
                if len(raw) > MAX_LINE:
                    self.stop = 'line_limit'
                    return
                yield raw.decode('utf-8', 'replace')
            if len(pending) > MAX_LINE:
                self.stop = 'line_limit'
                return
        self.stop = 'byte_limit'

    def first_aborts(self, parser):
        # The classifier owns PID lifetimes and evidence. Use its exact event
        # grammar only to stop requesting input after both first aborts.
        needed = set(parser['SERVICES'])
        boot = parser['boot']
        try:
            for line in self.lines():
                yield line
                record = parser['RECORD'].fullmatch(line.strip())
                if record and record[2] == '1' and record[4] == 'init':
                    event = boot['EXIT'].match('init: ' + record[5])
                    if event and event[3] in boot['ABORT_SIGNALS']:
                        needed.discard(event[1])
                        if not needed:
                            self.stop = 'both_aborts'
                            return
        except OSError:
            self.stop = 'read_error'


def read_report(parser, fd, timeout_ms, max_bytes):
    window = Window(fd, timeout_ms, max_bytes)
    evidence = parser['check_evidence'](window.first_aborts(parser))
    incomplete = any(row['status'] != 'valid_first_evidence' for row in evidence.values())
    return {'stop': window.stop, 'incomplete': incomplete,
            'truncated': window.stop in ('timeout', 'byte_limit', 'line_limit', 'partial_eof', 'read_error'),
            **evidence}


def main():
    options = Options(description=__doc__, allow_abbrev=False)
    options.add_argument('--timeout-ms', type=int, default=MAX_MS, help=f'1 to {MAX_MS} (default)')
    options.add_argument('--max-bytes', type=int, default=MAX_BYTES, help=f'1 to {MAX_BYTES} (default)')
    args = options.parse_args()
    if not (1 <= args.timeout_ms <= MAX_MS and 1 <= args.max_bytes <= MAX_BYTES):
        options.error('bounds')
    try:
        parser = runpy.run_path(str(CLASSIFIER))
        report = read_report(parser, 0, args.timeout_ms, args.max_bytes)
    except (OSError, KeyError, ImportError, SyntaxError):
        sys.exit('Reader or classifier unavailable.')
    print(json.dumps(report))
    return 2 if report['stop'] == 'read_error' else int(report['incomplete'])


if __name__ == '__main__':
    sys.exit(main())
