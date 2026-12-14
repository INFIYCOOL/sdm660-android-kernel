# First HAL crash evidence

Apply `first-crash-evidence.patch` immediately after `logcat-evidence.patch` in
the sequence in `DIAGNOSTICS.md`. From the patched tree, run the tests and
reproduce `first-crash-synthetic.json` with the bundled threadtime fixtures.

```sh
python3 -I -B tests/test-tulip-first-failure.py
python3 -I -B - <<'PY'
import runpy, subprocess, sys
f = runpy.run_path('tests/test-tulip-first-failure.py')
events = [f['ENTRY'], f['start'](), f['start'](f['GK'], 81), f['OPEN'],
          f['record'](82, 'ion', 'ion_alloc failed'), f['end'](f['GK'], 81), f['end']()]
subprocess.run([sys.executable, '-I', '-B', 'scripts/tulip-first-failure.py', '--evidence'],
               input=''.join(events).encode(), check=True)
PY
```

The JSON contains only `status` and `category` for `keymaster` and `gatekeeper`.
Omitting `--evidence` preserves the category-only report.

| Status | Meaning |
|---|---|
| `missing_pid1_start` | No PID 1 init start establishes the child's lifetime. This also covers an absent HAL. |
| `missing_matching_error` | The first abort matches a start but the stream contains no recognized error or fatal record from that child in the window. |
| `missing_abort` | A start was observed without an init-reported SIGABRT. |
| `conflicting_evidence` | PID ownership, HAL tags or categories conflict, or a boot or clock boundary invalidates the stream. |
| `valid_first_evidence` | One recognized category matches the child between its start and first observed SIGABRT. |

Only `valid_first_evidence` yields a category other than `unknown`. Later retries
cannot fill gaps in the first observed abort. A detected boot or clock conflict
invalidates both HALs. Missing records can hide an earlier crash or reboot.

## Synthetic verification

All 19 classifier tests passed, including five new evidence tests. Across 11,111
synthetic sequences the categories matched the previous classifier. Strict patch
application and the reverse check passed. Both replayed files matched the tested
files byte for byte.

`first-crash-synthetic.json` records the CLI result for interleaved starts and
aborts. Keymaster had a matching `qsee_open` error. The allocator error came
from a different PID, so Gatekeeper lacked a matching error. No raw records
appear in the report. The actual cause remains unresolved because the serial
summary lacks matching child errors from the first abort window. See
`first-crash-gaps.md` for the required same-boot evidence.
