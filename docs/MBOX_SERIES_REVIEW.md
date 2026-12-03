# Review of tulip-fixes-7626956-eef3268.mbox (5 patches, 2026-12-03)

Applied with `git am --3way` on 7626956: all five apply cleanly. Read-only review; nothing built or run.

| # | Subject | Verdict |
|---|---|---|
| 1 | Serialize UID snapshots, honor quota flags, build in QRTR | Defconfig change (QRTR/QRTR_SMD =y) is reasonable. uid_sys_stats rewrite reads sound but removes the deferred-work path: needs lockdep (see BUG_HUNT.md). xt_quota2: error-path cleanup of the netlink socket is correct; the inversion/no-change semantics differ from the Android common kernel (unverified). The committed DTB only gained the ramoops change |
| 2 | Pin the kernel source, verify packed Tulip diagnostic | Good: kernel pinned to 5690ded61, idempotent patch apply (`apply --reverse --check`), CI verifies the init is a static aarch64 ELF and the DTB ids. verify-bootimg.py --dtb requires the committed dtbs/ file to match the fresh build, so dtbs/ must be refreshed whenever DTS patches change |
| 3 | Backlight limits, Tulip labels | liblight scaling fixed zero-rounding in 0006; removing the sw_sync debugfs lines is fine; permissive removal reverted to opt-in in 0006; genfscon paths unverified |
| 4 | Transactional firmware staging, backup length checks | Improvement: backup copies are size-verified before being renamed; stage-firmware adds locking, `*.jsn` pd-mapper maps and strict a512_zap.mbn. Uses GNU `stat -c` and bash 4.1+ features (Linux only) |
| 5 | Tulip codec routes, matching first-stage layout | Audio routes come from alsa-ucm-conf for tulip (data I cannot validate without hardware); fstab.logical is opt-in through TULIP_FSTAB |
