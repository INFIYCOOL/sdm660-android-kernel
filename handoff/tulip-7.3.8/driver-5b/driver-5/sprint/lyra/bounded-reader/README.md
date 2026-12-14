# Bounded Tulip first-crash reader

`read-first-crash.py` is a standalone POSIX host prototype. It reads one
threadtime stream on stdin and passes complete lines to `check_evidence` in
`scripts/tulip-first-failure.py` in the same checkout. The reader opens no
capture files and starts no producer.

## Offline verification

Run in `sprint/lyra/bounded-reader/` with Python 3. The second command feeds
the synthetic fixture directly to the reader through a pipe.

```sh
python3 -I -B test-reader.py -v
python3 -I -B - <<'PY'
import runpy, subprocess
fixture = runpy.run_path('test-reader.py')
subprocess.run(fixture['CMD'], input=fixture['PAIR'], check=True)
PY
```

All 14 synthetic tests passed, including open pipes, stalled and buffered
input, exact byte boundaries, partial and oversized lines, read errors,
conflicts, retries and output redaction. `synthetic-results.json` records two
CLI runs with the same pair of aborts. Removing the final LF makes Gatekeeper's
abort incomplete and preserves the earlier Keymaster result.

## Bounds and output

`--timeout-ms` defaults to 10000 and `--max-bytes` to 1048576. Both are hard
maxima and can be lowered to positive integers. The monotonic deadline starts
after classifier loading and covers waits and processing between records. It
does not reset on traffic. Each read consumes at most 4096 bytes and stays
within the remaining budget. The reader requires LF and stops on any line
over 16384 bytes before LF. It discards partial lines.

One JSON object contains `stop`, `incomplete`, `truncated`, `keymaster` and
`gatekeeper`. Each HAL has only `status` and `category` as defined in
`../first-crash-evidence.md`. The report omits raw text, PIDs and timestamps.

| `stop` | Meaning | `truncated` |
|---|---|---|
| `both_aborts` | PID 1 reported an abort for each HAL. Later lines, including buffered retries, are ignored. | false |
| `stream_conflict` | The classifier detected a boot or clock conflict and invalidated both findings. | false |
| `eof` | The source closed on a record boundary before both aborts. | false |
| `partial_eof` | The source closed mid-record. | true |
| `timeout`, `byte_limit`, `line_limit` | A bound stopped the reader before both aborts. | true |
| `read_error` | An input operation failed. | true |

`incomplete` is true unless both HALs have `valid_first_evidence`. A complete
pair of abort records can still lack matching errors. Exit 0 means both findings
are valid, 1 means incomplete, and 2 indicates bad options or a read failure.
An unavailable classifier exits with a fixed error and no evidence report.

## Authorized same-boot use

An authorized host supervisor can connect the producer's stdout directly to
`python3 -I -B read-first-crash.py` via a dedicated pipe. Supply one ordered
threadtime stream from main, system and crash. Use a consistent clock format,
preferably monotonic. Start the window at `logd` availability before `early_hal`
and include buffered startup records. The documented target window is roughly
19–28 seconds into boot. Check that PID 1 init starts, matching child errors and
PID 1 exits are all visible in that stream. Serial counts cannot fill a gap.

Keep the producer separate from init's critical path and bound its lifetime
independently. Stop it when the pipe closes. Keep raw input in transit and
retain only the JSON. Preserve read-only storage, encryption and enforcing
SELinux. Start a fresh invocation for each boot or reconnect. Missing records
can hide an earlier abort or reboot. Neither the producer's availability nor
actual first-crash attribution has been verified on a device.
