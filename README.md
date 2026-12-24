# sdm660-android-kernel

> **AI disclosure:** this document was prepared by an AI agent (OpenHands) on behalf of INFIYOP. Verify anything before acting on it.


This branch ports mainline Linux **7.3.11** to Android on the Snapdragon 636 Redmi Note 6 Pro (Tulip).

| Device | Codename | Status |
|---|---|---|
| Redmi Note 6 Pro | `tulip` | primary target |
| Redmi Note 5 Pro | `whyred` | second target (tianma / shenchao panel variants) |

The build starts from [sdm660-mainline/linux at 7932d6f404de](https://github.com/sdm660-mainline/linux/commit/7932d6f404dee758d47fd428c8ea7867b3202fb6). It verifies five kernel.org stable updates (7.3.6 → 7.3.11), applies them and then applies the 42 numbered patches (0001–0041 and 0043; 0042 was retired because its SLIMbus fixes are part of Linux 7.3.10). Use `scripts/prepare-kernel.sh` to reproduce the complete series. [Upgrade notes](docs/UPSTREAM_7.3.md)

## Tulip status

[Current validation, audit findings and next checks](CURRENT_STATUS.md)

A Tulip serial capture shows Linux 7.3.6 running diagnostic PID 1 and enumerating internal eMMC. In QEMU, Android 16 SDK init entered second stage with SELinux enforcing. Android framework boot, screen output from the mainline panel driver and usable touch on the handset still require evidence. [Latest test images and build handoff](handoff/tulip-7.3.8/bf04c97/README.md) · [Hardware feature matrix](FEATURE_MATRIX.md)

## Historical Linux 7.2.3 build

The 22 November 2026 build produced the following results.

- `Image.gz` — 13,443,377 bytes
- `sdm636-xiaomi-tulip.dtb` — 58,610 bytes
- `sdm636-xiaomi-whyred-tianma.dtb` / `-shenchao.dtb` — 56,786 bytes each
- 688 modules, vermagic `7.2.3-sdm660+ SMP preempt mod_unload modversions aarch64`
- All 36 Android config options in the fragment resolve to `=y`
- Patches 0001-0003 apply cleanly (45 insertions / 7 files)

DTB sizes are byte-identical to the ones shipped in `mainline-port-kit-v3.zip`,
which confirms the kit was built from this tree with this toolchain.

## Layout

```
README.md                    this file
PLAN.md                      phases and gates
PORTING.md                   per-feature decisions for Android-only kernel features
FINDINGS.md                  verified facts and config gotchas
FEATURE_MATRIX.md            per-feature status table (fill in on hardware)
JOURNAL.md                   running log - update after every session
docs/RELEASE-NOTES.md        release notes for v7.2.3-sdm660-r1
docs/RELEASE-NOTES-v5-testing.md  notes for the v5-testing pre-release
docs/RELEASE-NOTES-v7-testing.md  notes for the v7-testing pre-release (LK ids, boot images)
docs/RELEASE-NOTES-v9-testing.md  notes for the v9-testing pre-release (first Neutron Clang build)
docs/RELEASE-NOTES-v10-testing.md notes for the v10-testing pre-release (pstore-readable boot test)
docs/RELEASE-NOTES-v11-testing.md notes for the v11-testing pre-release (USB serial / SD / screen log routes)
docs/RELEASE-NOTES-v12-testing.md notes for the v12-testing pre-release (QEMU bug hunt, pinned source)
docs/RELEASE-NOTES-v14-testing.md notes for the v14-testing pre-release (Linux 7.3.6, Shenchao panel)
docs/FIRST_KERNEL_LOG_ANALYSIS.md what the first real phone logs show
docs/UPSTREAM_7.3.md the 7.3 move and what broke
docs/BUG_HUNT.md how the harness works and what static review already found
docs/SESSION-NOTES.md        what was done, how, and what broke
docs/CHAT-TRANSCRIPT.md      condensed transcript of the working session
docs/COMPILE-AGENT-REPORT.md results of the v5 task list: lint, fetch, modules, checkpatch
docs/FIRMWARE.md             firmware the mainline drivers ask for, and how to stage it
docs/LK_IDS.md               bootloader IDs (blocked on a stock boot.img)
patches/                     numbered port patches (0001-0041, 0043); 0042 retired into 7.3.10
patches/stable/              kernel.org incremental deltas 7.3.6 -> 7.3.11 and MSFT rebase patches
configs/                     sdm660_android_defconfig, android-base-6.12, android-mainline.fragment
dtbs/                        prebuilt DTBs for tulip / whyred
android/device/generic/sdm660 AOSP device tree for tulip/whyred (source only, never built)
tests/                       tests for the tooling (no real firmware)
scripts/                     backup, postmarketOS bring-up, local build
.github/workflows/           CI build
```

## Build locally

```bash
sudo apt-get install -y gcc-aarch64-linux-gnu flex bison bc libssl-dev libelf-dev \
                        device-tree-compiler zstd kmod
bash scripts/prepare-kernel.sh linux
cd linux
cp ../configs/sdm660_android_defconfig arch/arm64/configs/
export ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu-
make sdm660_android_defconfig
make -j"$(nproc)" Image.gz modules
make -j"$(nproc)" qcom/sdm636-xiaomi-tulip.dtb qcom/sdm636-xiaomi-tulip-shenchao.dtb
make INSTALL_MOD_PATH=../out/modules modules_install
depmod -b ../out/modules "$(make -s kernelrelease)"
```

`scripts/02-build-kernel.sh` builds the Tulip kernel, DTBs and diagnostic boot image. Use the complete CI artifact for the Android module archive.

## Boot image

The Neutron workflow packages a minimal diagnostic init in its test images. The Android image builder uses the same build's kernel, DTB and modules with Google's API 36 first-stage init. [Android image builder and storage layouts](docs/TULIP_ANDROID_FIRST_STAGE.md)

## Hardware bring-up

Read `PLAN.md` and run the scripts in order. `scripts/00-backup-partitions.sh`
first - it saves `persist`, `modemst1/2`, `fsg`, `modem`, `dsp`, `bluetooth`,
`boot`, `recovery` over adb.

## Scope

**Vulkan is out of scope (decision D003).** Adreno 509 (`a5xx`) tops out at Vulkan 1.1 in
hardware: 32-bit GPU VA blocks `bufferDeviceAddress` (Vulkan 1.2), there is no DP4A or
subgroup-size control (1.3), no tile local read (1.4), and `libllvm-glnext` is a closed
SPIR-V compiler. Mesa turnip targets `a6xx` and newer, so there is no path above 1.1.
Freedreno **OpenGL** is the graphics path here. Minecraft Java 26.2+ requires Vulkan 1.2
and will keep falling back to OpenGL on these phones. See `docs/RELEASE-NOTES.md`.
