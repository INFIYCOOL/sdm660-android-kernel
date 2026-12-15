# Tulip serial HAL windows

Copy this directory intact. The offline checker and its tests use only Python 3
and the adjacent synthetic fixture. Run from `serial-window/`.

```sh
python3 -I -B test-serial-window.py -v
python3 -I -B serial-window.py < window.synthetic
```

The fixture yields 200,000 µs for Keymaster and 140,000 µs for Gatekeeper.
One later Keymaster launch reuses the PID and is excluded. The JSON contains
fixed fields, numerical timing and retry counts. It omits input text and PIDs.
`origin_verified` stays false and `cause` stays `unknown`.

## Reading the results

* Supply one finite, LF-terminated UTF-8 stream with bracketed kernel seconds
  and 1–9 fractional digits. Priority and task prefixes are optional. The
  checker reads through EOF and rejects a partial line or one over 16 KiB.
* Each HAL's first `started service` record with a child PID opens its window.
  A request alone leaves `missing_start`. The matching service and PID must
  exit by signal 6 or SIGABRT. A missing exit leaves `missing_abort`. Another
  exit gives `non_abort_exit` even if a retry later aborts. `excluded_starts`
  counts later starts after a recorded exit. A new start before an exit makes
  the ownership or boundary ambiguous.
* Times are kernel timestamps. Durations are calculated in integer nanoseconds
  before conversion to whole microseconds. The resolution fields give the
  printed tick size. An interval shorter than the coarser tick or one microsecond
  gives `ambiguous_time`. Logging delays can affect these intervals.
* Exit 0 requires `observed` for both HALs and an init second-stage marker.
  Without that marker the report can show `unanchored` timings and exits 1.
  Conflicting PIDs, unmatched exits, detected gaps, time rollback, repeated
  init stages and reboot markers discard both windows and exit 1. Without an
  explicit loss or restart marker, omitted lifetimes can go undetected.

## Optional timing comparison

With the sibling two-feed fixture present, run the following command.

```sh
python3 -I -B serial-window.py --compare ../two-feed/pair.synthetic.json < window.synthetic
```

`timing_agrees` means the first start and abort times agree for both service
names within the kernel fixture's `error_us` plus serial display precision.
`mismatch` or `unavailable` exits 1. This comparison assumes a common timebase.
It checks timestamps only. It cannot verify PID 1, child identity, continuity,
boot identity or the cause of a crash. Keep the two-feed provenance, paired
clock markers and Android child error checks independent. The serial report
cannot substitute for that prototype's verified kernel feed.
