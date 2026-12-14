# Tulip first-boot progress

`tulip-boot-progress-from-cba306f.patch` targets `cba306f1193095b33c2e7ecd556689bfc54c9bc1`.
It adds an offline Python reporter and synthetic tests. It exposes the existing
property matcher in `tests/qemu/android_second_stage.py` without changing the guest checks.

Run from the patched project root.

```sh
python3 -I -B tests/test-tulip-boot-progress.py
python3 -I -B scripts/tulip-boot-progress.py < "$CAPTURE"
```

Supply one boot including the second-stage init marker. JSON contains only fixed
labels, counts and flags. Exit zero means the report was generated. The reporter
counts distinct PIDs per service, separates start requests from launches and flags
two or more SIGABRT PIDs. The latest `earlyBootEnded` wait needs a matching exec
name and PID to record an exit. Missing exits can reflect a truncated capture.
Completion requires a Zygote PID followed by an explicit init acknowledgement of
`sys.boot_completed=1`. A panic or reboot stops parsing and is flagged separately.

All 6 new tests and 9 synthetic `ConsoleEvidence` regressions passed, including
43 aborts per HAL, duplicate events, mismatched exits, denials and ordering.
`git diff --check`, `git apply --check --whitespace=error-all` against the baseline,
isolated replay, byte comparison and reverse apply check passed.

Host fixtures only. Missing lines, PID reuse and different init formats can
undercount events. The report cannot establish HAL readiness, SELinux enforcement,
encrypted data access or a successful writable handset boot.
