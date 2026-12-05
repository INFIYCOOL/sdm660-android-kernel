# Review of branch mainline-android-port, round 2 (tip 425c98f, 4 commits ahead of main aca624e)

Read-only. Nothing built or run. The mbox tulip-fixes-7626956-eef3268_1.mbox is byte-identical to the earlier upload.

| Commit | Change | Verdict |
|---|---|---|
| 680047d | Each SD snapshot goes to a new file (O_EXCL, never truncated); USB log write bounded in time; USB bring-up retried every 10 s; error handling (EINTR, short writes, unmount check) | Good. One design limit: the whole USB dump is capped at 1 second, so a large log can be cut off at the same point every time. Prefer sending the newest part, or allow about 5 s |
| 0d3fb9c | QEMU harness: atomic stop flag, every worker must report real progress, QEMU exit status and "Power down" required | Good hardening of my first version |
| 999580c | Keyed USB ADB diagnostic: pinned `sdbd` binary, chroot, uid 2000, no_new_privs, RSA key, read-only "dmesg" shell, kernel log published to /run/kernel.log | Sound design. I verified: the pinned sha256 still matches the published nightly asset; the binary is aarch64 and statically linked (runs in the stripped jail); it contains the `--authfile` option; it is a public ADB-compatible daemon. The USB serial name `tulip-diag` agrees between device init and host script |
| 425c98f | Capture script keeps collecting through the countdown, retries 25 s after a lost connection, keeps earlier files when the buffer wraps | Good |

Caveats: sdbd comes from a moving "nightly" tag. The digest pin makes a changed asset fail the build, but it does not make an unknown third-party daemon trustworthy; the risk is limited by RSA-key auth, the chroot and dropping to uid 2000, and by this only running in a `fastboot boot` test ramdisk. The sdbd README also lists `push` and `reboot` support, so confirm the jail leaves nothing writable that matters.
None of it has run on the phone.
