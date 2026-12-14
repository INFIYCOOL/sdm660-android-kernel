# Late Android progress from one synthetic boot

Run from `sprint/lyra/late-progress/` with Python 3.8 or newer.

```sh
python3 -I -B test-late-progress.py -v
python3 -I -B check-late-progress.py < complete.synthetic
```

Each synthetic line has a `boot=A` fixture label followed by monotonic
threadtime. The checker uses the record grammar and boot reporter from
`scripts/`. It passes confirmed init events to `progress()`
and requires these observations in order.

1. PID 1 init enters its second stage and reports a primary Zygote PID.
2. That Zygote identifies its system server child PID.
3. That child logs `Entered the Android system server!` under `SystemServer`.
4. PID 1 init acknowledges `sys.boot_completed=1` through an action, a completed
   property wait or an already-set acknowledgement.

Exit 0 requires `complete` at EOF. Exit 1 means missing or rejected evidence.
The JSON contains only `status` and three milestone flags. An incomplete prefix
keeps its observed flags. A changed label, clock rollback, repeated init stage,
recognized restart, PID conflict or malformed record invalidates the run and
clears all flags, even after completion.

The labels and messages are fixture conventions. Missing restart records or
incorrectly reused labels can hide a boundary. Other Android log formats may
omit these markers. Serial init records alone cannot establish `system_server`
entry. This check cannot establish device boot success, sustained service health,
SELinux enforcement or encrypted storage access.
