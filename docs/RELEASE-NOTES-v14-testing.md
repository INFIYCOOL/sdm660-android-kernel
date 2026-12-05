> **AI disclosure:** this document was prepared by an AI agent (OpenHands) on behalf of INFIYOP.

# v14-testing — pre-release: Linux 7.3.6, and an image built for the panel your phone actually has

**Status: testing build. Not a release candidate. The kernel has booted on the phone (v12 image);
this 7.3.6 image has not been booted on hardware yet.**

The first real captures from the phone changed the priorities. The kernel already reaches
userspace in 1.9 s with eMMC, DPU, DSI, GPU and USB ADB working — and the bootloader line
`mdss_mdp.panel=...nt36672a_e7t_shenchao_fhdplus_video...` says the unit has the **Shenchao**
E7T panel, while v12 shipped the Tianma init sequence. So v14 does two things: it builds the
Shenchao variant of the Tulip image, and it moves the whole series to Linux 7.3.6.

## What the first phone boot proved

From `tulip-kernel-bWV4WUul.log` (81.8 s capture, v12 image), analysed in
`docs/FIRST_KERNEL_LOG_ANALYSIS.md`:

| Works | Detail |
|---|---|
| Userspace | at 1.9 s, 8 CPUs, 3.67 GiB available |
| eMMC | HS400 with Enhanced Strobe, 58.2 GiB, 53 partitions, CQ on |
| Display | DPU rev 0x30020000, DSI and Adreno bind, `msm 1.13.0`, msmdrmfb |
| Inputs | power/volume/reset keys, GPIO keys, hall sensor |
| USB | dwc3 gadget up at 2.7 s — this is how the log reached the PC |
| ramoops | pstore backend registered at 0xa0000000 |

Known and being worked: `mdp_clk_src: rcg didn't update its configuration` (patch 0006),
missing `a530_pm4.fw` (firmware staging), spurious PM660L WLED interrupt before the driver
loads, SD LDO asked for 3.3 V where the hardware tops out near 3.1 V, and
`Kernel image misaligned at boot` (harmless; `--kernel_offset` may remove it).

## What changed

1. **Kernel base 7.2.3 → 7.3.6**, pinned to `sdm660-7.3.y` commit `0118400a` (the branch was
   renamed from `qcom-sdm660-X.Y.y`). Patch 0002 needed a rebase only because 7.3 added
   `drivers/misc/issei`; 0001 and 0003-0008 applied unchanged. `series-7.3/` keeps the 7.3
   copies and `scripts/check-series.sh <branch|sha> [dir]` re-checks the whole series against
   any base in ~30 s.
2. **Three new kernel patches** (from the branch): 0006 requests the DPU core clock after
   runtime resume instead of before it (the `mdp_clk_src` warning), 0007 adds the Shenchao E7T
   NT36672A panel with the 12-command init table from the Xiaomi 4.19 tree, 0008 numbers the
   Tulip eMMC as `mmc0` to match what LK expects.
3. **`boot-tulip-shenchao-test.img`** — same kernel and ramdisk, Shenchao DTB. CI now packs
   and verifies it next to the Tianma and whyred images.
4. **Diagnostic image work from the branch**: keyed USB ADB (`sdbd` pinned by SHA-256, chroot,
   uid 2000, read-only `dmesg` shell), USB log transfer bounded in time, one SD snapshot per
   boot instead of overwriting, capture script that survives a lost connection.
5. **7.3 config fallout, fixed rather than papered over:**
   - `CRYPTO_DEV_QCE` is now `depends on (BROKEN && ARCH_QCOM)` — unselectable on arm64, removed.
   - `QCOM_GSBI` depends on `ARM`, which arm64 does not set — removed.
   - The RNG moved: `CRYPTO_DEV_QCOM_RNG` no longer exists, `HW_RANDOM_QCOM=m` takes its place.
   - The haptics module is now `qcom-pmi8998-haptics`, so `modules.all` was updated in both
     device trees; CI checks every listed module really exists in `modules.tar`.

## Build

| | v12-testing (7.2.3) | v14-testing (7.3.6) |
|---|---:|---:|
| `Image.gz` | 13,253,791 | **13,826,748** |
| Warnings / errors | 0 / 0 | **0 / 0** |
| Modules | 688 | **801** |
| `modules.tar` | 147,435,520 | 159,498,240 |
| `boot-tulip-test.img` | 13,656,064 | 14,237,696 |
| `boot-tulip-shenchao-test.img` | — | **14,237,696** |
| `boot-whyred-test.img` | 13,651,968 | 14,233,600 |

`CONFIG_SHADOW_CALL_STACK=y` now resolves under Neutron Clang (it does not under GCC, which is
why the 7.3 upgrade note predicted this). `CONFIG_LTO_NONE=y` still.

Panel compatibles in the two Tulip DTBs, checked directly:

```
sdm636-xiaomi-tulip.dtb           tianma,tl063fvmc43-02  + novatek,nt36672a
sdm636-xiaomi-tulip-shenchao.dtb  shenchao,e7t-nt36672a  + novatek,nt36672a
```

All three images PASS `verify-bootimg.py --dtb … --test-init --exact-ids`: kernel area
identical to `Image.gz`, appended DTB identical to the committed `dtbs/` file, static AArch64
init with no interpreter, `msm-id <0x159 0>`, `board-id <0x40008 0>` for both Tulip variants.

## Verification on the new base

| Check | Run | Result |
|---|---|---|
| Neutron Clang build + packed images | [47475770597](https://github.com/INFIYOP/sdm660-android-kernel/actions/runs/47475770597) | success, 0 warning kinds, 3 image checks PASS |
| GCC build + packed images | [47475767830](https://github.com/INFIYOP/sdm660-android-kernel/actions/runs/47475767830) | success |
| QEMU bug hunt (KASAN, lockdep, atomic sleep) | [47475736111](https://github.com/INFIYOP/sdm660-android-kernel/actions/runs/47475736111) | success, 19 PASS, 0 FAIL, 0 kernel problems |

The harness on 7.3.6 now also demands that every worker reports real progress and that QEMU
powers down cleanly; it ran 317 console lines, ended with
`ANDROID-FEATURES: OK (0 failures)` and `reboot: Power down` at 102.8 s, with an empty
problems file.

## Assets

| Asset | Bytes | SHA-256 (first 16) |
|---|---:|---|
| `Image.gz` | 13,826,748 | `b29ac9dfbd3699b8` |
| `Image.gz-dtb-tulip` | 13,885,461 | `6ee0b99fdfa1faa7` |
| `sdm636-xiaomi-tulip.dtb` | 58,713 | `f0196715a4ff48c1` |
| `sdm636-xiaomi-tulip-shenchao.dtb` | 58,713 | `43c1922bc67f71e8` |
| `sdm636-xiaomi-whyred-tianma.dtb` | 56,913 | `25a07baee650d86a` |
| `sdm636-xiaomi-whyred-shenchao.dtb` | 56,913 | `b03d4f350adb090e` |
| `modules.tar` | 159,498,240 | `ee30f3e2cf85ca48` |
| `sdm660_android_defconfig.built` | — | `6d7248e23e1728c0` |
| `boot-tulip-test.img` | 14,237,696 | `df04808af8dd3287` |
| `boot-tulip-shenchao-test.img` | 14,237,696 | `8287a417e500b06f` |
| `boot-whyred-test.img` | 14,233,600 | `53962364360192bd` |
| `qemu-console-v14.log` | 19,945 | `17c65bb1964ea813` |

## How to test

```bash
fastboot boot boot-tulip-shenchao-test.img     # your unit: Shenchao panel
```

What to look for this time: no `mdp_clk_src: rcg didn't update its configuration`, and a
correct picture instead of a blank/white panel. Then the same three log routes as before
(`docs/GETTING_THE_LOG.md`), plus the ADB diagnostic image if the serial route misbehaves.

## Known issues

- 7.3.6 image not booted on hardware. v12 (7.2.3) did boot; see the table above.
- Panel variants: only Tianma and Shenchao E7T are supported. A BOE FT8719 unit needs a new
  panel driver and FocalTech touch (`docs/REFERENCE_4_19.md`).
- Touch still probes at i2c 0x1 (mainline binding); the 4.19 tree uses 0x62. First thing to try
  if touch does not appear.
- Modules are not loaded by the test ramdisk, so touch, audio, modem, Wi-Fi, Bluetooth, haptics
  and backlight have no evidence either way yet.
- `Kernel image misaligned at boot`, PSCI `failed to set PC mode: -3`, the WLED interrupt and
  the SD LDO range are all logged and unexplained-but-harmless so far.
- `xt_quota2` still differs from the Android common kernel in inversion/no-change handling.
- genfscon paths remain guesses until checked on the phone.
