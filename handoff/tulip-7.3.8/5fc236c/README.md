# Tulip Shenchao · Linux 7.3.8 · read-only Qualcomm serial diagnostic

This image is for investigating Android startup on the Redmi Note 6 Pro. The launcher verifies read-only eMMC before it hands PID 1 to AOSP init. Android cannot complete normal writable `/data` setup under that restriction. The serial gadget occupies the USB controller and can prevent Android ADB from starting. Keep this image separate from recovery and normal boot images.

## Image identity

| Item | Value |
|---|---|
| [boot-tulip-qcom-serial.img](boot-tulip-qcom-serial.img) | 17,985,536 bytes, boot header v0, 4096-byte pages |
| Image SHA-256 | `a500bd3ad02df8938596ac6d109c5a289ae4fbe380bc377c95ff794b7332edc7` |
| Expected serial marker | `kernel+dtb sha256 prefix 65e77b1790dd16b8` |
| Shenchao DTB | MSM ID `0x159 0`, board ID `0x40008 0` |

The compressed kernel matches the Neutron artifact byte for byte. Its SHA-256 starts with `17c7d42390b9c7a0`. The old bf04c97 kernel starts with `5eee4d44d08780a5`. The serial marker includes the appended DTB. [Logging and rebuild details](../../../docs/GETTING_THE_LOG.md)

## What changed since e226274

- [Neutron kernel 5fc236c](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49014051430) includes patch 0016. Each configfs gadget gets its own Android USB state file and sends USB_STATE notifications. The launcher reports whether the host configured the gadget.
- The kernel enables the v1 memory controller requested by libprocessgroup, BFQ group scheduling, block I/O priority, bootconfig, synthetic trace events and F2FS compression. Older `blkio.weight`, `blkio.group_idle` and `cpu.uclamp.latency_sensitive` are separate interfaces. The new options do not implement them.
- The ramdisk loads 17 drivers before vendor is available. They cover random sources, Novatek touch, PMIC sensors, charging, battery, haptics, LEDs, IR and SoC statistics. The ARM firmware RNG is conditional on firmware support. The Qualcomm PRNG still carries its original entropy classification. The full vendor selection contains 82 modules.
- The builder verifies the input kernel, modules archive, DTB and SDK ramdisk against checksums. It compares all repacked paths, modes and contents with the intermediate image, allowing only the launcher and the AOSP init rename. The launcher built from `947f166` prints a digest prefix to distinguish kernels with identical release strings.

## Verification results

| GitHub Actions run | Result |
|---|---|
| [Before the USB and memory fixes](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49014477387) | Two failures on da82315. Android USB state was missing and the memory cgroup mount returned an unknown subsystem error. |
| [After the USB patch](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49015480511) | Only the memory controller failed on a5cbfa3. |
| [After both fixes](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49068219925) | All 37 checks passed on 5fc236c. The QEMU guest powered down cleanly. [Guest checks](qemu-results.txt) |
| [Separate debug build](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49012267250) | 31 checks passed on 079f78b, including fscrypt on virtio disks. AOSP first stage passed physical, logical-system and mixed layouts. This run predates the USB and memory changes. |
| [GCC and sparse](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49013720157) | Targeted checks including USB configfs passed on a5cbfa3. Checkpatch flagged a missing sign-off, Kconfig help length and an array declaration in patch 0016. |

The final QEMU guest used the exact Neutron kernel with a virtual board and a test initramfs. The kernel, modules archive and built configuration checksums match the locally downloaded artifact. The guest inserted all 17 modules, created and removed USB class devices, accepted the Android BFQ and I/O priority writes, read memory cgroup controls, created a synthetic trace event and recovered a damaged dm-verity block. Encryption tests wrote and synced a file, remounted, required keyless lookup to fail, restored the test key and compared the file on both ext4 and F2FS. They used disposable loop images with software crypto fallback. Physical USB transitions and eMMC hardware crypto are outside this test.

The final image passed offline header, kernel, DTB and ARM64 launcher checks. Each signed module matched the artifact after decompression and the load order matched modules.early. The AOSP init and retrofit fstab hashes were unchanged. Module selection reproduced the 82-entry vendor set and all hard dependencies passed validation. DT decompilation warned about I2C and SPI sharing address c1b7000. Both nodes are disabled. The Neutron warning file was empty.

## What the phone already showed

The two previous serial captures used the older three-module ramdisk. Five logical ext4 mounts completed, Android entered second stage and then waited for `vdc keymaster earlyBootEnded`. The last log still showed missing Keymaster 3.0 and `android.security.maintenance` after 223 seconds. There was no evidence of Zygote startup.

This image keeps the [Qualcomm vendor selection and eMMC alias](../bf04c97/README.md#qualcomm-vendor-test) introduced in e226274. The first-stage fstab uses Tulip's five logical partition names with LP metadata on system. The launcher verifies eMMC identity, sets the in-memory read-only flag and checks it on both the disk and system partition. A failure halts before Android init. The physical bootloader and installed vendor files still need independent confirmation.

## Remaining dependency for encrypted Android startup

An earlier kernel log found QSEECom version `0x1001000` and skipped this machine. [Linux SCM](https://github.com/gregkh/linux/blob/v7.3.8/drivers/firmware/qcom/qcom_scm.c) uses a machine allowlist. The [mainline client list](https://github.com/gregkh/linux/blob/v7.3.8/drivers/firmware/qcom/qcom_qseecom.c) does not supply the [4.19 Android userspace interface](https://github.com/INFIYCOOL/android_kernel_xiaomi_sdm660_419/blob/back-susfs-bakasu-test/drivers/misc/qseecom.c). Enabling a machine entry alone would leave the device ABI missing.

The [MSM8996 reference port](https://github.com/wh1ter0z3/gts3lwifi-mainline/tree/8319a3925adef47e082863a79ba868321dccc4ac/pmaports/linux-postmarketos-qcom-msm8996) targets different hardware. Before using that approach, check the actual Tulip HAL's 32/64-bit ioctl structures and shared-buffer allocator, SCM locking, listener lifetime and the firmware ABI. No alternate secure application, simulated key service or change to userdata encryption is included here.

Review a future serial log for the kernel digest, USB state, read-only guard and legacy controller alias, then the early module count and vendor init imports. Check vold's fstab lookup, QSEECom and Keymaster service registration and the exit of `earlyBootEnded` before drawing conclusions about framework startup. A read-only error under `/data` or `/metadata` is expected in this diagnostic.
