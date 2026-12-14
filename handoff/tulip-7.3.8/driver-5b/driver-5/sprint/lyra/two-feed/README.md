# Offline two-feed correlation

From `sprint/lyra/two-feed/` on a POSIX host, run the tests and the example.

```sh
python3 -I -B test-correlate.py -v
python3 -I -B correlate.py < pair.synthetic.json
```

The CLI accepts one UTF-8 JSON object containing two finite synthetic feeds.
It stops at 1 MiB without reading beyond the cap, so the input including EOF
framing must be smaller than 1 MiB. The deadline is 10 seconds for input and
processing. Each feed may span up to 10 seconds of source time.

## Evidence contract

* Each feed asserts verified boot and session identity, continuous coverage
  starting before `early_hal`, and no truncation. Every record repeats both
  identities and has a consecutive sequence number starting at zero. Gaps,
  reconnects, clock rollback and absent end markers invalidate the join.
* Kernel events carry a verified sender PID of 1 and tag `init`, service name,
  child PID and a structured `start`, `exit` or `abort` event. `abort` means
  SIGABRT. Text alone cannot establish sender identity. Android events carry
  the emitting PID, E/F priority, tag and message.
* Identity, origin, coverage and error bounds are synthetic assertions. The
  prototype checks their consistency. It cannot authenticate a producer or
  detect a gap concealed by renumbering and a false continuity assertion.

## Clock and lifetime checks

Both feeds must share distinct paired begin and end markers. `us` is local
monotonic time in microseconds. `error_us` bounds timestamp error including
marker timing uncertainty. Each pair constrains the kernel minus Android
offset by the sum of its two errors. `drift_ppm` bounds the rate of offset
change over the window. The example assumes 50 ppm. The checker requires
compatible anchors, expands each bound for drift with outward rounding and
intersects both bounds at every Android event. Host arrival order is unused.

Both markers must bracket the full first abort lifetime. An error must match
the child PID and fall strictly inside that lifetime for every allowed clock
offset. Touching a boundary invalidates the join. Every exit ends ownership.
A later launch or reused PID cannot fill a missing first error. The existing
classifier in `scripts/` supplies category matching and first-abort
decisions. The prototype reads both feeds to EOF before reporting.

Exit 0 requires valid evidence for both HALs. Exit 1 means incomplete or
rejected evidence. The fixed JSON fields are `status`, `incomplete`, and
per-HAL `status` and `category`. A rejected join clears both categories to
`unknown`. The example yields Keymaster `qsee_open` and Gatekeeper `allocator`.
These are synthetic observations. Live source provenance, clock calibration
and real first-crash attribution remain unverified.
