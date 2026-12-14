# First HAL abort evidence

Apply `first-failure.patch` after `tulip-boot-progress-from-cba306f.patch`. The
classifier reuses the first patch's init start and exit expressions. From the
patched root, run

```sh
python3 -I -B tests/test-tulip-first-failure.py
python3 -I -B scripts/tulip-first-failure.py < "$SYNTHETIC_THREADTIME"
```

Use one ordered boot in Android `logcat -v threadtime` format with PID 1 init
records. JSON has two keys, `keymaster` and `gatekeeper`. Values are `loader`,
`qsee_open`, `allocator`, `app_load`, `ta_version` or `unknown`. Each service's
first init signal 6 fixes its result, even when a retry has clearer evidence.

Only recognized E/F records from the matching process between init's start
and abort count. Duplicate categories agree. Conflicting categories, missing
boundaries and unrecognized evidence alone yield `unknown`. Unrelated records
are ignored. The classifier assumes capture order and cannot detect lost
events or all PID reuse. A category identifies an observed error and cannot
establish the cause of the abort. Host coverage uses synthetic messages only.
