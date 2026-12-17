# SDM660 mainline port — status report and comparison

**Date:** 2026-12-16
**Revision:** 2 — adds his published field report (Telegram release catalogue) and revises the conclusions it changes
**Our tree:** `INFIYCOOL/sdm660-android-kernel`, branch `tulip-driver-5b` @ `30396b4`
**Compared with:** `user-why-red/android_kernel_xiaomi_sdm660_73` @ `139742a3` (fork of `sdm660-mainline/linux`, branch `sdm660-7.3.y`)

Nothing was built, flashed or pushed while producing this report. Every number below was
read out of the two git trees, their release metadata, or the documents already in the
branch. Where a statement is an inference rather than a measurement it says so.

---

## 0. TL;DR

- The kernel side is far along: **23 patches, 6,818 lines of kernel code, Linux 7.3.8**, four
  published betas (v15–v18), CI and a QEMU harness.
- The hardware side is not: **0 features fully verified, 8 partial, 2 blocked, 12 untested**.
  The phone reaches Android second-stage init and stops at the TEE.
- The other developer's tree is a **thin Android-enablement layer** (17 commits, 3,024 lines,
  7.3.6) dropped under an existing custom ROM.
- On everything both trees touched we are equal or better, **except four items**: ashmem +
  memfd shim, memshare, an IR device-tree node, and a 4.4 V charge cap.
- **ashmem is the one that matters.** It is what made his display produce a frame; we ship
  neither the driver nor the memfd ioctl shim, and our own VINTF matrix still requires the
  ashmem-backed HIDL allocator/mapper.
- He **does boot to the home screen** on whyred (Tianma panels only), on a reworked
  LineageOS 23 / Android 16 userspace: Mesa freedreno + minigbm + DRM HWComposer replace
  KGSL and the SDM composer, and **AOSP gatekeeper** replaces the vendor Keymaster.
- He has no QSEECom either and says he will not port it; the price is "do not set a lock
  screen". That reframes our first blocker: reaching a home screen does not require the TEE,
  it requires not depending on the vendor Keymaster HAL.
- His kernel carries **exactly one** out-of-tree port — ashmem — and states Android needs it.

---

## 1. Method

Read only:

| Input | What was extracted |
|---|---|
| `git log/diff/grep` on `origin/tulip-driver-5b` and `origin/mainline-android-port` | commit counts, patch inventory, config, DTS, docs |
| `CURRENT_STATUS.md`, `FEATURE_MATRIX.md`, `PORTING.md`, `docs/LINEAGEOS_24_PORT.md` on the branch | verification status, per-feature state |
| GitHub API: commits, releases, artifacts of both repos | dates, asset lists, CI outcomes |
| Shallow clone of the comparison tree + `git fetch --depth 1 7932d6f` | its 17 commits, full diffs, configs, DTS |
| Unpacked ramdisks of the boot images in `ab6d08a` | contents check (see the separate blob finding) |

Not done: no kernel build, no QEMU run, no phone interaction, no code change.

---

## 2. Status of the port

### 2.1 Branch topology

| Ref | SHA | Date | Relation |
|---|---|---|---|
| `main` | `b3b51a8` | 2026-12-05 | last build I produced (v14) |
| `mainline-android-port` | `cba306f` | 2026-12-14 | 101 commits ahead of `main` |
| **`tulip-driver-5b`** | **`30396b4`** | **2026-12-16** | **66 more; most advanced** |

### 2.2 Scale

| Metric | Value |
|---|---|
| Commits over `main` | 167 |
| Kernel patches | 23 (`0001`–`0023`) |
| Kernel code added | 6,818 lines |
| Files touched | 555 (+90,898): 258 `handoff/`, 108 `android/`, 91 `tests/`, 30 `scripts/`, 20 `patches/`, 15 `docs/` |
| Modules in `sdm660_android_defconfig` | 388 |
| Test assets | 22 shell tests, 25 C sources, 40 files under `tests/qemu/` |
| CI workflows | 4 (`build-kernel`, `build-kernel-neutron`, `bughunt-qemu`, `check-tulip-qseecom`) |
| Published betas | v15, v16, v17, v18 — 18 assets each, all 2026-12-15 |

Largest patches: `0013` IPA v2.6L + BAM (5,453 lines), `0002` uid_sys_stats (509),
`0001` xt_quota2 (405), `0018` QSEECom (142), `0016` USB gadget state (122),
`0007` Shenchao panel (53), `0022` haptics defer (33), `0019` pivot_root (17).

### 2.3 Kernel base

`sdm660-7.3.y` @ `7932d6f` = Linux **7.3.6**, plus kernel.org stable deltas
`patch-7.3.6-7.xz` and `patch-7.3.7-8.xz` → reports as **7.3.8-sdm660+**.

### 2.4 Subsystem status (from `FEATURE_MATRIX.md`)

| Status | Count | Items |
|---|---|---|
| works | **0** | — |
| partial | 8 | boot+USB gadget, storage+keys, display (Shenchao), touch, GPU, eMMC, sensors, vibrator |
| blocked | 2 | QSEECom, hardware entropy |
| untested | 12 | buttons, charging, Wi-Fi, Bluetooth, audio, modem voice, modem data (IPA), GPS, backlight/LED, IR, fingerprint, camera |

### 2.5 Proven on the phone

- Kernel boots; USB/ADB; eMMC enumerated as `mmcblk0`, 58.2 GiB, 53 partitions.
- DSI bound, `msmdrmfb` registered. **Visible output not confirmed.**
- NT36672A touch registered as `input4`; `spmi_haptics` as `input5`.
- Android second-stage init reached; five logical volumes plus metadata mounted.
- Then: Keymaster and Gatekeeper abort 43 times each, init waits at
  `vdc keymaster earlyBootEnded`, no Zygote.

### 2.6 Proven in emulation

Android 16 SDK guest: Zygote at 3471 s, 47 APEX packages, encrypted userdata on `dm-52`,
enforcing SELinux with zero AVCs. Never `sys.boot_completed`. 13 SurfaceFlinger and 16
sensor-service aborts — both attributed to ranchu (emulator graphics, no sensor transport),
so they carry no information about the phone.

### 2.7 Android userspace

Target `lineage_tulip` on **LineageOS 24 / Android 17** (`android-17.0.0_r1`). 108 files of
product tree (HALs, VINTF, SELinux, thermal, audio policy, DRM Composer3). **Never built.**
Physical power HAL missing. The branch's own document states that a completed Android 17
boot, encrypted unlock, rendering, audio and radios are unverified.

### 2.8 Blockers, ranked by how much they gate everything else

1. **TEE path (QSEECom → Keymaster/Gatekeeper).** Blocks encrypted userdata and therefore
   Zygote on the phone. Driver exists (patch 0018) but is gated off and has no secure
   transport or trusted-app execution.
2. **Display output.** DSI binds, no confirmed frame. Directly gates any visible progress.
3. **Modules in the boot image.** The 64 MB boot partition cannot hold the 177 MB
   uncompressed module set, so touch/Wi-Fi/audio depend on a load-from-vendor design that is
   not yet validated.
4. **Hardware entropy.** Qualcomm RNG reports no TRNG; Android's hardware read returns ENODEV.
5. Everything else (audio, radios, sensors, camera, IR) — no hardware evidence yet.

---

## 3. Comparison with `user-why-red/android_kernel_xiaomi_sdm660_73`

### 3.1 What that tree is

A **fork of `sdm660-mainline/linux`**, branch `sdm660-7.3.y`, kernel **7.3.6** with no stable
deltas. Its own work is **17 commits, 25 files, +3,024 lines** on top of `7932d6f` — the same
upstream commit we pin. It contains no docs, no tests, no CI, no boot-image tooling and no
Android product tree.

His published field report (Telegram release catalogue, 2026-12-16) is the only evidence of
runtime behaviour from that project:

| Works | Does not work |
|---|---|
| Boots to home screen | camera ("not touching this yet") |
| Display 1080×2160 @ 60 Hz, GPU rendering via Mesa freedreno / OpenGL ES | Wi-Fi, RIL, network, data, GPS, Bluetooth — "entire modem is dead" |
| Touchscreen, fully | vibration (broken) |
| Brightness and backlight, fully | sensors |
| Battery reading and charging, fully | hardware encode/decode |
| USB and ADB | fingerprint (deliberately disabled) |
| Notification LED, partially (lights, does not blink) | Vulkan |
| LineageOS charging-control service runs (function untested) | lock screen (would need the dead TEE) |

Constraints he states: `fastboot boot boot.img` only (a reboot restores the stock kernel);
Android 15–17, tested on 16 (LineageOS 23); **Tianma panels only, others get a black screen**.
Kernel policy: "keep it mainline — no CAF or vendor kernel code is ported; **only ashmem is
ported from ACK as out of tree (Android needs it)**". Userspace: the ROM is 4.19-based and
reworked so Mesa, minigbm, DRM HWComposer and AOSP gatekeeper replace KGSL, the Adreno GLES
blobs and the SDM composer.

> Correction to an earlier draft: the three ath10k firmware-feature commits are **upstream**
> ancestors of `7932d6f`, present in both trees. They are not his work.

### 3.2 Patch-by-patch

| # | His change | Lines | Ours | Verdict |
|---|---|---|---|---|
| 1 | whyred `msm-id`/`board-id`/`pmic-id` (`93a5554`) | 7 | patch 0004: same `msm-id`, same three `pmic-id` variants, `board-id` with **two** values (`0x30008`, `0x10008`), plus tulip (`0x40008`) | **ours better** — wider board coverage |
| 2 | `constant-charge-voltage-max-microvolt = <4400000>` (`b21e037`) | 1 | absent; our battery node has `voltage-max-design = 4.408 V` and no constant-charge cap | **we lack it** |
| 3–8 | memshare: bindings, driver (`563`), QMI messages (`370` + `228`), `qcom,vmid` extension, whyred DTS (`54`), config | ~1,250 | absent; our modem path is QRTR + RMTFS + PD-mapper | **we lack it** (different mechanism) |
| 9–10 | Android defconfig fragment: SELinux, binderfs, cgroup v1 (`CPUSETS_V1`, `MEMCG_V1`), F2FS security/compression, `UNICODE`, FUSE, dm-verity, fscrypt, fs-verity, BPF/netfilter, 32-bit blob emulation | 179 | full `sdm660_android_defconfig` with all of those **plus** IPA, QSEECOM, quota2, uid_sys_stats | **ours broader**, minus `ANON_VMA_NAME` and ashmem |
| 11 | `fs: keep PID 1's fs_struct valid while its threads still share it` (`a58b0b9`) | 18 | patch 0020 = Christian Brauner's upstream fix (9 ins / 31 del, `Cc: stable`, reporter-tested) | **ours better** — same bug, upstream-accepted, drops the reset instead of guarding it |
| 12–15 | **ashmem**: legacy driver (`1,216`), unnamed-area fix, **memfd ashmem ioctl shim** (`192`), config | ~1,420 | absent — no `CONFIG_ASHMEM`, no `CONFIG_MEMFD_ASHMEM_SHIM` | **we lack it** — see 3.5 |
| 16 | whyred IR: `ir-spi-led` on `blsp_spi7` + alias | 15 | LIRC + `gpio-ir-tx` module + AIDL IR service + sepolicy, **no device-tree node** | **mixed** — ours cleaner, his actually bound |
| 17 | `CONFIG_SPI_SPIDEV=y` | 1 | `CONFIG_SPI_SPIDEV=m` | equivalent |

### 3.3 Where we lead

- **LK ids**: two whyred board-ids vs one; tulip covered.
- **PID 1 / fs_struct**: upstream fix vs a local refcount guard.
- **Breadth**: IPA v2.6L + DTS (he has no SDM660 IPA at all — upstream IPA targets SDM845+),
  QSEECom, QRTR/RMTFS/QMI rework, xt_quota2 rev3, uid_sys_stats, fsync counter, USB gadget
  configfs state, ERM haptics, pivot_root, Shenchao panel, WLED string detection, eMMC
  numbering and current limits, thermal/audio/DRM Composer3 providers, VINTF, SELinux.
- **Process**: 22 shell tests, 25 C test sources, 40 QEMU fixtures, 4 workflows, hashed
  release assets, per-feature status matrix. His tree has none of this.

### 3.4 Where he leads

| Item | Size | Why it matters |
|---|---|---|
| ashmem + memfd ioctl shim | ~1,420 lines | His stated reason for frames reaching the panel (see 3.5) |
| memshare QMI | ~1,250 lines | Modem/GPS shared memory if the firmware asks for it |
| IR device-tree node | 15 lines | Ours has driver + HAL + no hardware binding |
| 4.4 V charge cap | 1 line | Battery protection |

### 3.5 ashmem: the finding worth acting on

His commit message states the mechanism plainly:

> libcutils only switches to memfd when the device declares Treble support and the memfd
> ashmem ioctl compatibility is available, which is not the case for the LineageOS build
> running on whyred. Mainline removed the ashmem driver in 5.18, so every
> `ashmem_create_region()` fails. Among others this breaks the fast message queue between
> SurfaceFlinger and the HIDL composer, and no frame is ever presented.

Our position, from `PORTING.md`:

> ashmem | ALTERNATIVE: memfd | AOSP libcutils uses memfd_create with seals when /dev/ashmem
> is absent; CONFIG_MEMFD_CREATE=y here. **Needs verifying on a booted system.**

He reached the opposite conclusion on the same question and shipped the driver: his kernel
policy is "only ashmem is ported from ACK as out of tree (Android needs it)", and his
commit message names the symptom — SurfaceFlinger's fast message queue to the composer dies
without it, so no frame is presented. Two independent trees, same SoC family, opposite
answers; only a boot settles it.

So the decision was deliberate — and explicitly unverified. Three facts sharpen the risk:

1. `init.sdm660.rc` sets `sys.use_memfd true` on `post-fs-data`, i.e. after early userspace.
2. Our `compatibility_matrix.xml` declares `android.hidl.memory@1.0::IMapper/ashmem` and
   `android.hidl.allocator@1.0::IAllocator/ashmem` as **required, non-optional** instances.
   Those instances are the ashmem-flavoured ones; the kernel must be able to back them.
3. We ship neither `CONFIG_ASHMEM` nor `CONFIG_MEMFD_ASHMEM_SHIM`. Android's own base config
   (`configs/android-base-6.12.config` in this repo) still carries `CONFIG_ASHMEM=y`.

Inference, not measurement: if any layer in our boot path (especially 32-bit blobs from the
stock vendor partition in the retrofit layout) issues ashmem ioctls, its FMQ fails and no
frame is presented — exactly the symptom our matrix reports as "display: partial, visible
output not confirmed". The QEMU SurfaceFlinger aborts were attributed to ranchu EGL and are
not evidence either way.

### 3.6 Why he reaches a home screen and we do not

This is no longer an open question: he boots to the launcher. Three things carry that, and
only one of them is kernel-side.

1. **He reworked the userspace, not just the kernel.** Mesa freedreno, minigbm and DRM
   HWComposer replace KGSL, the Adreno GLES blobs and the SDM composer. The ROM is 4.19-based
   and adapted, so it expects mainline interfaces everywhere.
2. **He replaced the TEE consumer.** AOSP gatekeeper instead of the vendor Keymaster, with the
   explicit warning not to set a lock screen because "qseecom trustzone is dead, I'll not port
   it". That is the same wall we are stopped at — he walked around it rather than through it.
3. **ashmem**, the single out-of-tree port, which is what lets SurfaceFlinger hand frames to
   the composer.

Kernel-side he is *smaller* than us: no IPA, no QSEECom, no quota2, no uid_sys_stats, no
QRTR/RMTFS work, no ERM haptics, no Shenchao panel, no sensor staging. He is further along in
demonstrated behaviour because the userspace was rebuilt around mainline drivers.

Consequence for us: our phone log shows the **vendor** Keymaster and Gatekeeper aborting 43
times each before `vdc keymaster earlyBootEnded`. That is a userspace HAL-selection problem
at least as much as a kernel problem. A first boot with AOSP gatekeeper and no lock screen is
a legitimate milestone that does not require QSEECom.

### 3.7 Side by side

| Dimension | Us | Him |
|---|---|---|
| Kernel | 7.3.8 (7.3.6 + stable) | 7.3.6 |
| Own commits / lines | 167 / 6,818 kernel | 17 / 3,024 |
| Model | port repo: patches, DT, CI, releases | downstream fork, direct commits |
| Devices | tulip + whyred | whyred |
| Modules enabled | 388 | 427 (DRM_MSM=m, panel=m, touch=m) |
| Android userspace | built from source (A17), unbuilt | borrowed from a working ROM |
| Hardware evidence in tree | serial logs, handoff dirs, matrix | field report only, no logs |
| Home screen on the phone | no | **yes** (whyred, Tianma, LineageOS 23) |
| Display | DSI bound, output unconfirmed | 1080×2160 @ 60 Hz, Mesa freedreno |
| Touch / backlight / battery / USB | touch registered, rest unverified | all four working |
| Vibration | patches 0017 + 0022, unverified | broken |
| Sensors | 5 IIO drivers staged, unverified | none |
| Modem, Wi-Fi, BT, GPS | IPA + QRTR/RMTFS staged, unverified | all dead |
| Panels | Tianma **and** Shenchao (patch 0007) | Tianma only |
| TEE / Keymaster | blocked; vendor HAL aborts | avoided via AOSP gatekeeper, no lock screen |
| Install method | flash or `fastboot boot` | `fastboot boot` only, reversible |

### 3.8 What his field report changes for us

| His result | Implication |
|---|---|
| Boots to home screen without QSEECom | Our #1 blocker is not "port QSEECom before anything boots". A first boot with AOSP gatekeeper and no lock screen is reachable and would validate display, touch, backlight, battery and USB in one step |
| Display works via Mesa freedreno + minigbm + DRM HWComposer | The proven graphics stack on this SoC is the mainline DRM one, not vendor blobs. Our product should align with it rather than expect the SDM composer |
| ashmem is his only out-of-tree port, "Android needs it" | Independent confirmation that the memfd substitution is incomplete without the ioctl shim |
| Tianma only, others black | Our Shenchao patch 0007 covers the handset we actually have; this is a real advantage to verify |
| Vibration broken, no sensors, no codec, no camera | Our ERM haptics patches, five staged IIO drivers and venus staging are differentiators — but all still unverified |
| `fastboot boot` only, reversible | Same approach we use for test images; no reason to flash during bring-up |
| "Remove fake bpf version override", "fix some selinux labels" | Our tree does not fake the BPF version (`BPF_JIT_ALWAYS_ON=y`, no override); labels live in `android/.../sepolicy` |

---

## 4. Recommendations (analysis only — no code was changed)

Ordered by expected effect per unit of work:

1. **Target a home screen without the TEE.** Follow the proven path: AOSP gatekeeper, no lock
   screen, Mesa freedreno + minigbm + DRM HWComposer. That converts our two strongest blockers
   (Keymaster aborts, unconfirmed display) into a reachable milestone and stops QSEECom from
   gating everything.
2. **Settle ashmem by measurement, not argument.** Either confirm `sys.use_memfd` reaches
   every consumer in our userspace, or carry the memfd ashmem ioctl shim (small, upstream,
   `CONFIG_MEMFD_ASHMEM_SHIM`). Our matrix requires the ashmem mapper instance, and the only
   other tree that reached a home screen needed the driver.
3. **Boot once with hwprobe** (the v17 patch) to replace twelve "untested" rows with data in a
   single boot: touch, charger, fuel gauge, haptics, LEDs, IR, RNG.
4. **Decide the module delivery path** (built-in vs vendor-side modprobe) before more drivers
   are written; it gates touch, Wi-Fi, audio and sensors simultaneously.
5. **Take the three one-liners from his tree** where they apply: 4.4 V charge cap, IR DT node,
   memshare if the modem firmware asks for it.
6. **Keep QSEECom as a separate, later goal.** It is what unlocks encrypted userdata and a lock
   screen, but it is no longer the gate in front of a first boot.

---

## Appendix A — Evidence in this repo

- `CURRENT_STATUS.md` — dated narrative with run links and hashes
- `FEATURE_MATRIX.md` — 22 features, per-item status
- `PORTING.md` — Android-required features and how each was satisfied
- `docs/LINEAGEOS_24_PORT.md` — Android 17 target, reviewed project SHAs
- `handoff/tulip-7.3.8/` — 16 evidence directories (logs, READMEs, hashes)
- `docs/TULIP_ANDROID_FIRST_STAGE.md`, `docs/TULIP_SECURITY.md`, `docs/FIRMWARE.md`

## Appendix B — Reproducing this comparison

```bash
# our side
git log --oneline main..origin/tulip-driver-5b | wc -l          # 167
git ls-tree --name-only origin/tulip-driver-5b patches/ | grep -c '^patches/00'   # 23
git show origin/tulip-driver-5b:configs/sdm660_android_defconfig | grep -c '=m$'  # 388

# his side
git clone --depth 1 https://github.com/user-why-red/android_kernel_xiaomi_sdm660_73
cd android_kernel_xiaomi_sdm660_73
git fetch --depth 40 origin sdm660-7.3.y
git log --oneline -18
git diff --stat 7932d6f4 HEAD        # 25 files, +3024
```

## Appendix C — Errata

- Earlier drafts questioned whether his boot screen meant a completed boot. His catalogue
  states "boots to home screen" on LineageOS 23 (Android 16). That skepticism was wrong.

- Earlier drafts credited the three `ath10k` firmware-feature commits to the comparison tree's
  author. They are upstream ancestors of `7932d6f` and exist in both trees.
- The organisation was renamed `INFIYOP` → `INFIYCOOL`; both URLs resolve.
- A separate finding, outside this report's scope: commit `ab6d08a` on
  `mainline-android-port` adds boot images containing `a512_zap.mbn` and an ADB public key
  to the public branch. It is not reachable from `main` or any tag.
