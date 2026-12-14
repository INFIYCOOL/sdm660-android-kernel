# Tulip first-crash reader integration decision

**NO-GO for relying on main, system and crash alone before `post-fs-data`.**
The saved reference selects kernel logging for second-stage init. The project
review confirms that service launches and deaths reached the kernel console.
Whether copies reach `logd` with PID 1 and tag `init` is unknown. The available
sources cannot establish exclusive kmsg delivery either. Plan for two feeds.

## Evidence before `post-fs-data`

Paths under `out/` refer to the port's saved source references. They have not
been matched to the installed platform binaries.

| Source | What it establishes |
|---|---|
| `out/android-first-stage/first_stage_init.cpp` lines 415–417 and 559–565 | First stage initializes kernel logging and redirects stdout and stderr to `/dev/kmsg` for the exec into `selinux_setup`. |
| `out/audit-1212/core-init.cpp` lines 960–977 and 1042–1045 | `SecondStageMain` sends stdio to `/dev/null`, calls `InitKernelLogging`, logs its stage marker and configures SELinux kernel logging. It registers child reaping. No switch to a logd logger appears in this file. |
| `out/audit-1212/core-init.rc` lines 436–437, 501–520, 617–624, 645–675 and 697–707 | Init requests `logd` before `late-fs` starts `early_hal`. `tombstoned` and the later `logd` and `logd-reinit` requests occur in `post-fs-data`. The file matches `out/tulip-dec13/init.rc` byte for byte. |
| `out/tulip-738/init.te` lines 28–30, 125–127 and 540–551 | Reference policy permits init to write kmsg and open `/proc/kmsg` for logd. The logpersist transition is gated on userdebug or eng. These rules alone establish neither active forwarding nor reader access on a user build. |
| `review/opencode-security/README.md` lines 12–20 and 51–54 | The existing summary places logd sockets around 19 s, HAL launches at 21.533–21.684 s, first aborts before `post-fs-data` at 21.942 s, and both service/PID pairs on serial. No matching fatal HAL text was established there. No capture was opened for this review. |

The saved subset lacks the service start and reap logging implementations,
`InitKernelLogging` implementation and matching logd kernel ingestion code and
configuration. A kernel copy could land in a separate buffer or lose sender
metadata. The presence of `logdr`, `logdw` or the audit reader cannot resolve
this. The classifier requires an actual PID 1 `init` record for each boundary
and a recognized E/F record from the child (`scripts/tulip-first-failure.py`
lines 90–133). Without the exits the bounded reader cannot stop on both aborts.

## Acceptance and correlation

**GO for one feed** only when an authorized check on the matching enforcing
build demonstrates both PID 1 start and death records with service and child
PID, plus a matching child error in the same ordered stream before
`post-fs-data`. Use a controlled synthetic service and verify the exact fields
and early access. A kernel message tagged `init` without reliable origin is
insufficient.

**If two feeds are needed**, add a separate correlator upstream of the reader.
The current reader accepts one threadtime stream and cannot join serial input.

1. Bind the authorized kernel/serial and Android feeds to one verified boot and
   uninterrupted session. Start before `early_hal`, including buffered logd
   records. Reject reconnects, boot changes, gaps and clock resets.
2. Verify a common source timebase using paired markers bracketing the window.
   Bound offset, precision and drift. Never order by host arrival time. If the
   uncertainty overlaps a lifetime boundary, leave the result unknown.
3. Use verified init events from the kernel feed for service, child PID, start
   and exit. Require a fresh start after any exit. Match only the child's Android
   E/F records strictly inside that lifetime. A dumper PID or a tag alone cannot
   identify the child. Never fabricate PID 1 from a serial text prefix.
4. Buffer within the existing 10 s and 1 MiB budget until both feeds cover each
   first abort. Emit one ordered set of verified records without duplicate init
   copies. Passing the second exit early would discard delayed errors. On loss,
   ambiguity or truncation report incomplete and never substitute a retry.
   Preserve read-only storage, encryption and enforcing SELinux. Retain only
   fixed findings.
