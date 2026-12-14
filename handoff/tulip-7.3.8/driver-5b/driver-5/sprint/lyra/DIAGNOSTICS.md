# Tulip diagnostic follow-ups

Apply these patches in order from `cba306f`. The last patch can be reviewed separately.

1. `tulip-boot-progress-from-cba306f.patch`
2. `first-failure.patch`
3. `same-boot-after-first-failure.patch`
4. `named-sigabrt.patch`
5. `init-boundaries.patch`
6. `named-exits.patch`
7. `logcat-evidence.patch`

## Evidence

Juniper reported 43 SIGABRTs for each HAL on the saved serial capture. The
aggregate in `reported-counts.json` records her result from the team log.
`docs/TULIP_SECURITY.md` lines 5–13 independently documents the same count and
the absence of fatal HAL text. A serial count cannot determine the cause.
No raw capture was opened here. The original reporter JSON is still pending.

The serial reporter counts distinct PIDs, so PID reuse can cause an undercount.
It accepts numeric signal 6 and `SIGABRT`. The classifier closes a process on
any recognized init exit, including `SIGTERM` and `SIGKILL`. It needs a new
start before reusing that PID. An exit status of 6 does not count as an abort.

## Limits on matching one boot

Use a single chronological threadtime stream from main, system and crash with
PID 1 init start and exit records. An init first stage followed by a second
stage is normal. Repeated stages, stages after observed service activity or
`InitFatalReboot` invalidate both classifications. Buffer headers can recur
within a boot. They provide no boot identity. The serial reporter stops at a
recognized fatal marker and rejects another init stage after second-stage entry.

The final patch accepts monotonic timestamps with 3, 6 or 9 fractional digits.
Clock format changes or decreasing monotonic times yield `unknown`, including
out-of-order delivery. A missing restart marker, a missing exit and relaunch,
or two joined captures with increasing timestamps can evade detection. Wall
clock changes alone cannot establish a reboot. An incomplete stream can also
hide an earlier abort. An unmatched or conflicting error leaves the cause open.

The shared constructor described in `review/opencode-security/allocator.md`
lines 51–61 calls the Keymaster trusted app for both HALs. An app-load or
version error from `KeymasterUtils` can therefore belong to a matched Gatekeeper
PID. A peer HAL tag remains ambiguous. A failed first load can be followed by a
successful fallback. Categories identify observed errors only.

## Reproduce synthetic checks

Run from the fully patched project root.

```sh
python3 -I -B tests/test-tulip-boot-progress.py
python3 -I -B tests/test-tulip-first-failure.py
```

Six reporter and fourteen classifier tests passed. Elara independently verified
256 cases in `sprint/elara/check-same-boot.py` with `logcat-evidence.patch`.
Strict replay and reversal of the seven patches restored the original files.
