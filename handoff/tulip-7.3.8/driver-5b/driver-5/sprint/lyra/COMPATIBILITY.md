# Tulip init message compatibility

No direct mismatch found. Both patches stand as delivered.

`cba306f` lists `vendor.qseecomd`, `keymaster-3-0`, `gatekeeper-1-0` and
`vdc keymaster earlyBootEnded` in `docs/TULIP_SECURITY.md` line 5. The reporter
uses all four. The classifier follows only the two HALs. The saved review in
`review/opencode-security/README.md` lines 14–20 confirms `has pid` and 43
PID-matched SIGABRTs per HAL. The `on zygote-start` trigger in `android/device/generic/sdm660/tulip/init.tulip.rc`
line 48 alone cannot establish a Zygote launch.

Both tools match `started service '<name>' has pid <pid>` with an optional
leading `... ` and `Service '<name>' (pid <pid>)` followed by `received signal`,
`killed by signal` or `exited with status`. The saved summaries omit the full
templates. The baseline lacks Android init's `system/core/init/service.cpp`.
Exact capitalization, punctuation, the `SVC_EXEC` wait form and PID 1 logcat
visibility remain unverified. Missing records can undercount launches or leave
the first abort `unknown`.

Both synthetic suites passed (12 tests). A separate check passed 24 combinations
across both tools using three names, two start forms and four exits. The two
signal 6 forms counted as aborts. Exit status 6 and signal 60 did not.
