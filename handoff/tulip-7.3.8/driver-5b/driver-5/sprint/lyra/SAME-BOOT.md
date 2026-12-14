# Keep HAL abort evidence within one boot

Apply `same-boot-after-first-failure.patch` after `first-failure.patch`.
Run `python3 -I -B tests/test-tulip-first-failure.py` in the patched tree.

The original classifier could match a launch to an abort across an init restart
or combine two separate boots into one report. A PID 1 `init` second-stage
marker after a previous marker or a recognized service start or exit now
returns `unknown` for both services. This also rejects duplicated markers or
out-of-order records. Switching between main, system and crash buffers is fine.

Use one chronological threadtime stream. If a boundary is missing, the
classifier cannot establish that all records came from one boot. Tests use
synthetic inputs only. The cause of the handset aborts remains unknown.
