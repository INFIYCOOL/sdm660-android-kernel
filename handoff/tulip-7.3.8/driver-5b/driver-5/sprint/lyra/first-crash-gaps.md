# Tulip first-crash evidence

**The read-only serial diagnostic alone cannot classify the first HAL failure.**
The `28632a1` handset summary records 43 aborts per HAL without a fatal HAL
message. The newer `b863606` launcher checks firmware metadata before Android
init and has no reported handset result.

## Available sources at `cba306f`

| Source | Coverage and limits |
|---|---|
| `scripts/capture-tulip-early.sh` and `tests/tulip-early-log/init.c` | USB serial carries kernel and init messages, including service PIDs and exits. The launcher checks eMMC read-only state and hands PID 1 to Android. It leaves no Android log reader running. |
| `scripts/capture-tulip-retrofit.sh` | Authorized Android ADB can stream `logcat -b all -v threadtime` and attempt dmesg. The documented boot had `ro.debuggable=0` and no observed `adbd` start. Early buffer retention and PID 1 logcat visibility remain unverified. |
| Recovery pstore and `scripts/capture-tulip-adb-log.sh` | Kernel snapshots only. Recovery records can belong to another boot. Neither supplies a reliable Android crash buffer. |

## First failure window

Capture from `logd` startup through the first retry, roughly 19–28 seconds on
the documented boot. Gatekeeper aborted at 21.788 s and Keymaster at 21.811 s.
`post-fs-data` followed at 21.942 s. Init first tried `tombstoned` at 22.203 s,
when the read-only mount prevented directory creation. Writable tombstone
storage alone would miss both first aborts.

## Missing evidence and instrumentation

For each HAL, the classifier needs one ordered threadtime stream with PID 1
init's service start and child PID, a recognized error or fatal message from
that child, then its matching first SIGABRT. A crash dumper's own PID cannot
substitute for the child. If init events appear only on serial, the current
classifier has no way to join the two streams and must return `unknown`.

Use a policy-authorized reader covering `main`, `system` and `crash` before
`early_hal`, including buffered startup messages. Verify PID 1 visibility and
bounded host output with a synthetic marker under enforcing SELinux. Keep eMMC
read-only, preserve encryption, and let a failed reader exit without delaying
init. Keep serial timing alongside the capture and share only fixed categories.

Timing and image references are `docs/TULIP_SECURITY.md` lines 5–15,
`docs/GETTING_THE_LOG.md` lines 126–130 and `handoff/tulip-7.3.8/b863606/README.md`
lines 5–24. The project security review in `review/opencode-security/README.md`
lines 49–54 describes the proposed capture window and reader constraints.
