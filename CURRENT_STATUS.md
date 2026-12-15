# Tulip kernel status · 15 December 2026

Linux **7.3.8-sdm660+** for Xiaomi Redmi Note 6 Pro (Snapdragon 636), branch `tulip-driver-5b`. The [v18 testing beta](https://github.com/INFIYCOOL/sdm660-android-kernel/releases/tag/v18-testing) uses Neutron Clang at `83ce757`. **Android framework startup and encrypted unlock on Tulip remain unverified.** The three beta boot images contain a minimal ARM64 test init.

The [v18 build](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49635205707) enabled strict kCFI, software PAN, KFENCE and ARM compatibility instructions. All 11 payload checks and 96 [prebuilt ZIP](docs/RELEASE-NOTES-v18-testing.md) hashes passed. The 18 GitHub assets matched their local hashes and sizes. [ARM64 QEMU](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49640531047) reported zero feature failures.

The [90-minute Android 16 SDK guest](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49613486936) used a separate debug kernel at `ce693f2`. PL031 registered as `rtc0`. Android mounted encrypted userdata, completed the four ordered storage commands and activated 47 APEX packages. The clean user 0 check failed because SELinux denied one directory write on tracefs at 2681.659 seconds. Init reported success writing the existing `error_report_end/enable` file immediately afterward.

The same run recorded 13 SurfaceFlinger aborts, 16 sensor service aborts and 17 primary Zygote starts. Logcat shows the emulator graphics connection failing in PID 539, followed by `EGL_NOT_INITIALIZED` and a fatal RenderEngine configuration error. The sensors HAL reported that its transport was unavailable. Android never reported `sys.boot_completed`. These failures involve Ranchu services on QEMU virt. Console SHA-256 `ce6394a8f22cc15ecbdf23f3c9dceafc8daf63bee9dbc0555efbab9b664b9976`, logcat SHA-256 `bb313f9b2ef27ea7945d88dc25f3094bd991aba9c3c2853dfcfe1ed816d85a6d`.

The [v17 build](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49614883905) passed all 11 payload checks. The [standard kernel in ARM64 QEMU](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49618986211) passed USB class and FunctionFS checks and reported zero feature failures. All 18 published asset hashes matched. The [release notes](docs/RELEASE-NOTES-v17-testing.md) include the prebuilt ZIP digest.

At `bbc3a66`, [Android first-stage init](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49620394354) mounted metadata first and five distinct read-only logical partitions using the product retrofit fstab on a synthetic disk. The [encrypted F2FS test](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49620394414) verified the fs-verity SHA-256 measurement, full file contents and refusal of writable opens before and after remount.

The [60-minute Android 16 SDK run](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49584166781) at `1f7c400` reached Zygote under enforcing SELinux with zero observed AVCs. Writable userdata mounted on `dm-52` at 1042 seconds. APEX activated 47 packages. Init observed the Keystore module hash acknowledgement and `init_user0` exited zero at 2866 seconds. `odsign` requested its own stop, then received signal 9. `apexd-snapshotde` exited zero. Init acknowledged the odsign verification property before starting Zygote PID 469 at 3471 seconds. The guest still used software KeyMint with vold's rollback-resistance fallback. The SDK vendor module loader aborted on incompatible modules. The console ended during HAL startup, before the main logcat service or `sys.boot_completed`. Console SHA-256 `224eb17378bc155ce42be6f0fe5012ede1025d7a71e8bdc89b0857644028a6ea`.

The [post-v16 Neutron build](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49599611730) at `f9ced3e` includes patch 0022 for deferred haptics register access and synchronous stop on close. All 11 payload digests matched. `Image.gz` SHA-256 `0fa5c4963859f54a77ec8392f7744fbce4d35c96f5073bf23d26041b2858c76e`. The [ARM64 feature run](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49608963101) reported zero failures. The [stacked quota test](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49608963063) retained 65,536 bytes and one inode on project 4242 after remount. All 16 raw blocks matched independently on each filesystem.

The [Android 16 SDK run](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49553496437) confirmed that upstream VFS fixes 0019 and 0020 preserved Android property access after PID 1 changed its mount namespace. With the same policy, the 20 property denials disappeared. Init acknowledged coldboot at 392 seconds and reached `post-fs-data` at 592 seconds. The run failed on 92 `kdevtmpfs` denials and skipped both writable partitions. The [guest tests and product checks](docs/TULIP_ANDROID_FIRST_STAGE.md) explain the separate SDK storage experiment and required phone partition evidence.

In the [next SDK control](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49560993954), disabling `DEVTMPFS` for the second-stage guest removed all 92 `kdevtmpfs` denials. SELinux stayed enforcing. The guest lacked writable metadata and userdata. Vold reported `earlyBootEnded` error `-129` and Keystore received signal 6, even though the `vdc` child exited zero. APEX activation was acknowledged. `init_user0` exited 25 after vold failed to prepare `/data/data` on the read-only filesystem. All eight AVCs involved crash collection. The console does not establish the cause of the Keystore abort.

The [isolated default-key test](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49569724804) passed on ARM64. It compared the first and last ciphertext blocks of two 4 KiB AES-XTS data units with independent vectors and read back the full 8 KiB through the mapper. The test used a synthetic key and a RAM-backed loop disk. The default-key patches are confined to the guest.

The [stacked ARM64 test](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49576486929) mounted ext4 over default-key with fscrypt and the eMMC IV policy. It verified key removal, failed keyless lookup and full 64 KiB readback after key restoration and again after mapper recreation and remount. The kernel reported `AES-256-XTS using blk-crypto-fallback`. This run predates comparison of the raw file ciphertext.

The [raw ciphertext run](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49580729862) at `1114253` also compared all 16 file blocks against independently computed AES-XTS ciphertext. The 64 KiB matched SHA-256 `acf0e7b09483ea397cbfc138c4170fdea84e9173ab948f1f8555d15866fa2033`. Replaying the console with a plaintext, doubly encrypted or truncated block failed each time. See the [guest test](tests/qemu/default-key-fscrypt.md) for the synthetic inputs.

The [combined ARM64 run](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49587690104) at `f89ce54` repeated the ext4 result and passed key eviction, restoration, remount and all 16 ciphertext comparisons on F2FS. The F2FS ciphertext SHA-256 was `171b0841ebfa2e577402d5b4bbb80037d740e520a3ad6331c895730f94421f6c`. This run used a synthetic F2FS image with feature mask `0x29`. Tulip userdata reported `0x1499`.

The [Tulip feature test](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49592290018) at `2692367` verified `0x1499` on both F2FS superblocks through the mapper. After key restoration and again after remount, the guest opened `Å.TXT` using a lowercase decomposed spelling. All 16 raw blocks matched on each filesystem. F2FS used inode 8 and ciphertext SHA-256 `2035960f12ab2575dae5e11fda4f0251bc1945cb97198bed868fb4154458420b`. The image used synthetic keys and fresh quota inodes.

The [gated driver](docs/TULIP_SECURITY.md) linked in [Neutron CI](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49509982645). It remains disabled in v16. [Neutron object checks](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49580729810) at `1114253` passed with the full-width app ID checks and the isolated cold-load ownership test. No verified handset results establish secure app loading, hardware entropy, Keymaster or Gatekeeper operations.

The [first writable Android 16 guest](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49566264522) mounted metadata at 84 seconds and acknowledged coldboot at 390 seconds. SELinux stayed enforcing with zero observed AVCs. The original workflow failed because the final vold mount message was absent from the serial console. The ext4 UUID from the read-only `/data` probe reappeared on `dm-52` after `encryptFstab`, with a temporary filesystem check and a final writable mount at 715 seconds. Android installed a v2 policy on `/data/vendor`. `prepareCheckpoint`, `enablefilecrypto` and `earlyBootEnded` exited zero. The SDK software key service lacked rollback resistance and vold used its documented fallback. No Keystore termination was observed. APEX packages were still mounting when the 30-minute window ended, before `init_user0` or Zygote. The [startup checker](docs/TULIP_ANDROID_FIRST_STAGE.md) now correlates the UUID and tracks those later milestones.

## Earlier builds and handset evidence

[Latest Shenchao serial diagnostic](handoff/tulip-7.3.8/b863606/README.md) · [Neutron build](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49075197195) · [57 passing checks on the same kernel](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49152377259). The QEMU guest used a virtual board and test init. The packed Qualcomm diagnostic keeps the handset eMMC read-only and cannot validate a normal writable Android boot.

[QSEECom kernel tests](handoff/tulip-7.3.8/8972c2e/README.md) passed nine ARM64 checks for buffer ownership, listener registration, reply routing, interruption and teardown. The [same workflow](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49204556783) passed all 57 Neutron checks. Only the isolated guest includes the new kernel code. The phone still lacks the legacy device interface and secure transport. This series adds no replacement handset image.

The [previous security and storage review](handoff/tulip-7.3.8/16ad5fe/README.md) covers the 32-bit and 64-bit Xiaomi QSEECom request tests and encrypted crash-file writes on a temporary F2FS snapshot.

[Tulip product changes and packaging](handoff/tulip-7.3.8/be09c0d/README.md) include the sensor registry, protection-domain mapper, modem storage and signed wireless database. QEMU loaded 17 early and 75 additional signed modules and verified multi-block QRTR transfers, a read-only modem storage round trip and Android system UID access to synthetic Keymaster files. A host test confirmed that interrupted uploads preserve the previous file. The phone diagnostic contains only the 17 early modules. The Android device files need a product build and hardware validation.

[Patch 0017](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49073349907) selects the ERM motor on both Tulip panels. [Stock firmware staging](docs/FIRMWARE.md) now checks DSP and trusted app segments, TAS2557 headers and Bluetooth ROM pairs.

Patch 0016 exposes Android USB gadget state. The kernel also supports the legacy memory controller, BFQ, I/O priority, synthetic events and F2FS compression. The full GCC phone build below predates patch 0015. [Targeted GCC and sparse checks](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49013720157) cover patch 0016. The older [bf04c97 images](handoff/tulip-7.3.8/bf04c97/README.md) remain available for comparison.

## Handset update

The last handset capture lasted 234 seconds. The [28632a1 image](handoff/tulip-7.3.8/28632a1/README.md) verified the native SDHCI path. Android mounted the five logical volumes and metadata. The previous generic block denials and repeated qseecomd exits disappeared. The vendor listener wait finished in 79 ms. Keymaster and Gatekeeper then aborted 43 times each. Android waited at `vdc keymaster earlyBootEnded`. No Zygote launch was recorded.

Userdata reported F2FS 0x1499 with casefold and cache reported 0x0499. The earlier kernel lacked Unicode support. The new kernel passed encrypted remounts, key removal and restoration on both guest layouts. A saved `invalid_blkaddr` bit alone allowed read-only mounts of otherwise valid fixtures. Actual block health, encrypted data access, hardware RNG and [security service failures](docs/TULIP_SECURITY.md) remain open. The [latest diagnostic](handoff/tulip-7.3.8/b863606/README.md) has no handset result yet.

### Earlier captures

Two USB serial captures from the retrofit launcher reached Android second-stage init. In the longer capture, the five ext4 mounts completed by 11.02 seconds, second-stage init started at 11.49 seconds and init began waiting for `vdc keymaster earlyBootEnded` at 19.10 seconds. The log still reported missing Keymaster 3.0 and `android.security.maintenance` after 223 seconds. There was no observed Zygote startup.

Both captures show a failed import of `/vendor/etc/init/hw/init.tulip.rc` and a missing default fstab in vold. The [Qualcomm serial candidate](handoff/tulip-7.3.8/bf04c97/README.md#qualcomm-vendor-test) corrects vendor file selection for the reference tree and adapts the eMMC controller path. The installed vendor files and the Keymaster service still require handset validation.

## Recovery layout update

The owner's recovery maps **system, system_ext, product, vendor and odm** through device mapper and labels all five logical in recovery.fstab. Physical GPT names system and vendor also exist. They do not mean vendor should be mounted directly. The new [retrofit candidate](handoff/tulip-7.3.8/bf04c97/README.md) covers these five logical mount points and maps logdump to /metadata read-only. It keeps the kernel and DTB from bf04c97. The older logical candidate omitted three mount points. The mixed candidate assumes physical vendor.

Earlier serial evidence placed LP geometry on the physical system partition. The handset mounted all five logical volumes as ext4. Full backing extents remain unconfirmed. The earlier SDK layout uses system_dlkm in place of odm.

## Which evidence applies

| Input | Verified | Still open |
|---|---|---|
| 7.3.6 handset diagnostic | Serial logs show diagnostic PID 1, eMMC and DRM registration. | Android init on the phone, current kernel hardware behavior. |
| 7.3.8 debug guest `547bc55` | 29 feature checks, three first-stage layouts and Android 16 SDK second-stage init. | The old success result allowed property denials and mixed-version ramdisk fixtures. The log ends at the coldboot wait. |
| 7.3.8 phone kernel `4bc108a` | [GCC](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/48958486111), [Neutron](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/48958486113), matching panel DTBs and 81 vendor modules. | Real hardware, including IPA and BAM, and installed product compatibility. |
| [Earlier 7.3.8 Shenchao images](handoff/tulip-7.3.8/README.md) | Both candidates packaged and checked. SHA-256 digests are stored with them. | Superseded for this recovery layout by the five-volume retrofit test image. |

The active series is in `patches/`. [Build provenance](docs/UPSTREAM_7.3.md) · [Android init tests](docs/TULIP_ANDROID_FIRST_STAGE.md) · [Product verification](docs/TULIP_DEMO_ROM.md) · [Subsystem evidence](FEATURE_MATRIX.md). The older `out-73/` and 7.3.6 handoff files remain historical fixtures. Current CI takes the guest inputs from the same build.

## Review of the 12 December audit

The supplied audit covers `4bc108a` (file SHA-256 `7d46901807b5d57382fb1603f5792447f535f6cd55b6823cc334bf0476ee6193`). The next two commits already refreshed the handoff. Changes below follow that checkpoint, `8b98693`.

| Finding | Disposition |
|---|---|
| F-01–03 | No proof of package overwrite. The repository requests audio.primary.tulip but contains no implementation. Resolve the providing tree and check the final product graph, installed services and VINTF on an Android builder. A kernel build cannot prove these. |
| F-04–05 | The SDK job builds fresh physical, logical, mixed and SDK inputs. The console checker distinguishes mounts, entry, enforcement, denials, coldboot, service manager, zygote and completion. An explicit entry-only run is diagnostic. |
| F-06–07 | Recovery confirms a logical vendor. The actual LP extents, AVB details and userdata encryption remain unverified. No release was published. Use the complete matching kernel artifact for product validation. |
| F-08–12 | QEMU cannot verify modem, radio firmware selection, Android hardware services or device-specific sysfs labels. Avoid speculative SELinux grants. [Current device evidence](FEATURE_MATRIX.md) |
| F-13 | Both panel trees contain 15 non-overlapping fixed reservations. The framebuffer covers 9,849,600 bytes (4,320 × 2,280) from 0x9d400000. No evidence establishes how much of the larger stock splash region remains live after handoff. The test protects the stated scanout and checks overlap. No memory reservation was changed. |
| F-14 | Tulip requests toolbox for modprobe. The product checker requires the full CI artifact and checks the loader, indexes, load command, release and driver bytes. Runtime loading and binding remain unverified. |
| F-15–16 | The shared health code can select the first supply with a status file. Validate power supply types and actual sysfs names before relying on those readings. Product API, fstab, metadata encryption and compatibility still require installed product evidence. |
| F-17–19 | The status page and build instructions distinguish archived fixtures. Both phone workflows check DT memory. Targeted analysis is manually dispatched. Full schema checks, Coccinelle, a reviewed warning baseline and required branch checks remain open. |

## Local checks

The 16 init tests and 11 product tests passed with both archived fixtures and fresh 7.3.8 packaging using saved guest logs. The memory tests include bad stride, undersized reservation and overlapping region cases. The diagnostic harness and both actual Neutron diagnostic images passed verification. A disposable ext4 vendor image and ramdisk made from the Neutron modules passed all 81 vendor and three early byte comparisons, then rejected a substituted qcom-rng. This exercise did not build a ROM or run the drivers.

## Compiler and source review

To run the focused job, dispatch `build-kernel.yml` on this branch with `analysis_only=true`. The full kernel build remains the default. The job uses `scripts/prepare-kernel.sh` and targets quota2, UID statistics, fsync, panel, DPU, BAM and IPA objects. It requires evidence that sparse checked every selected translation unit. Ubuntu's stock sparse failed Linux 7.3's typeof_unqual probe in [the first analysis](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/48976766189), so the workflow builds a pinned sparse revision.

[Pinned sparse](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/48977148872) found a global UID hash table used only within one C file. Patch 0015 gives it internal linkage. [The follow-up analysis](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/48977411398) passed for all ten selected files with empty diagnostics. This covers a subset of the kernel.

Checkpatch is a separate style report. Across the 15 submitted diffs it reported 17 errors, 32 warnings and 55 checks. Thirteen errors concern missing sign-offs, two concern quota2 indentation and two flag writable UID controls. No sign-offs were fabricated. The [Android common UID driver](https://android.googlesource.com/kernel/common/+/refs/heads/android16-6.12/drivers/misc/uid_sys_stats.c) uses the same modes. Android's [genfs labels](https://android.googlesource.com/platform/system/sepolicy/+/refs/heads/android16-release/private/genfs_contexts) and [system_server policy](https://android.googlesource.com/platform/system/sepolicy/+/refs/heads/android16-release/private/system_server.te) identify the intended caller. Verify those controls in the compiled enforcing policy. The submitted diffs include earlier versions of files changed again later in the series.

## Android boundary

The [Android 16 init source](https://android.googlesource.com/platform/system/core/+/refs/heads/android16-release/init/init.cpp) waits for ro.cold_boot_done=true. The checker requires an explicit already-set or wait-completed message, or a matching property action. The ueventd timing message alone cannot establish that the property service accepted the signal. On the previous SDK log, the denial and later wait were both visible. Avoid treating emulator denials as instructions to relax handset policy.

## Matched QEMU rerun

[Run 48975614594](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/48975614594) at `e7b27e7` used 7.3.8 with the IPA series. It precedes the UID linkage fix. All 29 guest checks passed. The three freshly packed physical, logical and mixed fixtures reached their handoffs. The SDK control then failed its required enforcing check.

The SDK contained both /etc/fstab.ranchu and /etc/init/hw/init.ranchu.rc on vendor. The guest used Ranchu hardware with the Tulip first-stage fstab suffix. It mounted all five partitions, switched root, entered enforcing mode at 131.512 s and reached second-stage init at 136.097 s. The earlier default-fstab lookup error disappeared. The log still shows 20 property permission failures. At 234.171 s the property service rejected ro.cold_boot_done, followed by a ueventd timing message. At 391.181 s the last observed init action waited for coldboot. The [log excerpt](docs/TULIP_QEMU_48975614594.txt) includes the result after applying the additional positive acknowledgement check to the saved log.

The next emulator investigation should compare the SDK's actual compiled policy for the init and ueventd property writes with the guest SELinux access decisions. Service manager readiness, a zygote PID and framework completion were all absent from the captured evidence. Keep hardware genfs rules separate from this SDK investigation.
