> **AI disclosure:** this document was prepared by an AI agent (OpenHands) on behalf of INFIYOP.

# v11-testing — pre-release, three ways to get the log off the phone

**Status: testing build. Not a release candidate. Nothing has been booted by this build.**

The v10 image relied on pstore alone. The report from the first attempt is that it produced
no log. v11 stops depending on pstore: the test init now offers three independent routes,
and the kernel underneath it carries the locking fixes from the `mainline-android-port`
branch.

## What changed

1. **Merged `mainline-android-port`** (3 commits, fast-forward):
   - `uid_sys_stats` (patch 0002): always look the UID entry up instead of reusing a
     pointer across a lock release; `uid_remove_write` walks the hash buckets under the
     bucket lock instead of locking `uid_start` in a loop; the exit-probe allocation is
     `GFP_ATOMIC` (the tracepoint runs with preemption disabled, so `GFP_KERNEL` was a bug).
   - Both workflows now cross-compile the test init with `aarch64-linux-gnu-gcc` and fail
     unless `readelf` reports `AArch64`. Before this, the **GCC** workflow built a host
     x86-64 init; only the clang release images were correct.
   - The init reports which Android partition labels (`system`, `vendor`, `super`,
     `userdata`) the kernel sees on internal eMMC.
2. **v11 test init** — three log routes plus a longer window:
   - **USB serial**: CDC-ACM gadget (`1d6b:0104`, "SDM636 mainline test") via configfs;
     the full kernel log is written to `/dev/ttyGS0` every 10 s.
   - **SD card**: the log is saved as `mainline-boot.log` on the first vfat/exfat partition
     of a disk whose sysfs type is `SD` (never the internal eMMC). `-DNO_SD_LOG` disables it.
   - **Screen**: every 10 s, a count of lines mentioning fail/error/warn/timeout/defer and
     the last 16 of them, so a photo is enough.
   - Countdown is now 180 s (`COUNTDOWN_SECONDS`) to leave time to attach a terminal.
3. `docs/GETTING_THE_LOG.md` and `docs/CODEX_BRANCH_REVIEW.md`.
4. Three `-Wformat-truncation` warnings in the new init code fixed with explicit precision;
   the file is now clean under `-Wall -Wextra`.

The gadget route needs `CONFIG_CONFIGFS_FS=y`, `CONFIG_USB_CONFIGFS=y`,
`CONFIG_USB_CONFIGFS_ACM=y`, `CONFIG_USB_DWC3=y` and `dr_mode = "peripheral"`. The built
`.config` has all of them, and both tulip and whyred set `dr_mode = "peripheral"`. It has
not been tried on a phone.

| | |
|---|---|
| Tag | `v11-testing` |
| Kernel | Linux **7.2.3**, `sdm660-mainline/linux` @ `qcom-sdm660-7.2.y` (release `v7.2.3-sdm660-r1`) |
| Compiler | **Neutron Clang** tag `06092026`, `clang version 24.0.0git` |
| Build | `make LLVM=1 ARCH=arm64`, fresh clone, `patches/0001`–`0005` |
| Devices | Redmi Note 6 Pro (`tulip`), Redmi Note 5 Pro (`whyred`, tianma + shenchao) |
| Booted? | **No.** |

## Result

| | v10-testing | v11-testing |
|---|---:|---:|
| `Image.gz` (local build) | 13,240,704 | 13,240,312 |
| Warnings / errors | 0 / 0 | **0 / 0** |
| Modules | 688 | 688 |
| `modules.tar` | 147,896,320 | 147,896,320 |
| DTBs (tulip / whyred) | 58,733 / 56,933 | 58,733 / 56,933 (**identical**) |
| `boot-*-test.img` | 13,598,720 | 13,639,680 |
| ramdisk `init` | 705,808 | 777,464 |

The DTBs are byte-identical to v10 (`f9e2fe80…` / `2244afca…` / `79391231…`): v11 changes
the kernel source and the ramdisk, not the device trees. `Image.gz` changed because patch
0002 changed.

## Verification

```
boot-tulip-test.img   page 4096, kernel 13,299,045 B @ 0x8000, header v0
  appended DTB: "Xiaomi Redmi Note 6 Pro", compatible xiaomi,tulip
  qcom,msm-id = <0x159 0x0>      qcom,board-id = <0x40008 0x0>              PASS

boot-whyred-test.img  page 4096, kernel 13,297,245 B @ 0x8000, header v0
  appended DTB: "Xiaomi Redmi Note 5 Pro (Tianma)"
  qcom,msm-id = <0x159 0x0>      qcom,board-id = <0x30008 0x0 0x10008 0x0>   PASS
```

The ramdisk `init` is an AArch64 static ELF (`readelf`: `Machine: AArch64`), the same
check the workflows now enforce. Extracting the packed initramfs gives the same binary
hash as the one built.

CI run [47027761773](https://github.com/INFIYOP/sdm660-android-kernel/actions/runs/47027761773)
reproduced the clang build on a clean clone: 0 warnings, both boot images PASS,
`Image.gz` 13,240,246 B (timestamp-only difference from the local build). The GCC workflow
([47027757652](https://github.com/INFIYOP/sdm660-android-kernel/actions/runs/47027757652))
also passed on the same commit, this time cross-compiling the init and checking `AArch64`
before packing the boot images.

## How to test

```bash
fastboot boot boot-tulip-test.img     # writes nothing to the phone
```

Then pick a route from `docs/GETTING_THE_LOG.md`:

- **USB serial** — the phone should appear as `/dev/ttyACM0` (Linux) or a COM port
  (Windows) a few seconds after the kernel starts; capture for ~200 s.
- **SD card** — with a card inserted, `mainline-boot.log` appears in its first partition.
- **Screen** — photograph the `LOG SUMMARY:` and `STORAGE:` lines.

Success is still `MAINLINE BOOT OK - kernel reached userspace` plus the version and
cmdline lines. `docs/FIRST_BOOT_TEST.md` lists what each outcome would mean.

## Assets

| Asset | Bytes | SHA-256 (first 16) |
|---|---:|---|
| `Image.gz` | 13,240,312 | `0494017893b5095d` |
| `Image.gz-dtb-tulip` | 13,299,045 | `1248ef02cee36c17` |
| `sdm636-xiaomi-tulip.dtb` | 58,733 | `f9e2fe80655523ac` |
| `sdm636-xiaomi-whyred-tianma.dtb` | 56,933 | `2244afca6379141e` |
| `sdm636-xiaomi-whyred-shenchao.dtb` | 56,933 | `7939123194d0fa15` |
| `modules.tar` | 147,896,320 | `4183443724c42e01` |
| `sdm660_android_defconfig.built` | 229,314 | `698e8864e086d176` |
| `toolchain-config.txt` | 105 | `f663c59e5f8d58b7` |
| `boot-tulip-test.img` | 13,639,680 | `5b9732fbd9bfe3e0` |
| `boot-whyred-test.img` | 13,639,680 | `0ba73fb6d2bedc2f` |
| `SHA256SUMS` | — | full digests |

## Known issues

- Nothing booted. `FEATURE_MATRIX.md` is still all `untested`.
- The USB-serial route assumes dwc3 probes as a peripheral and the host enumerates it;
  untested. `USB: no UDC found` on screen would mean dwc3 did not probe.
- SD logging only accepts `vfat`/`exfat` on a disk whose sysfs type is `SD`; an
  `ext4` card will report "no mountable vfat/exfat partition".
- ThinLTO not attempted (`CONFIG_LTO_NONE=y`).
- whyred still has no sound card in its DTS; tulip does.
