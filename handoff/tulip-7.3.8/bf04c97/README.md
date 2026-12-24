# Tulip kernel bf04c97 · Android first-stage test images

[Neutron run 48977410907](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/48977410907) builds Linux 7.3.8 with patches 0001 through 0015. This includes the UID table linkage change. Image.gz SHA-256 is `5eee4d44d08780a54f598503d1bbf9d4fafa536fa0982647602a9d099c20c863`. The matching modules.tar SHA-256 is `d51072ee0712f5e2c6ffe104016db41193479842c760cb15ad25bc3bc0b90621`.

The image ending in **retrofit.img** matches the five logical volumes in the supplied recovery mapping. It uses the same Shenchao DTB, Linux kernel and three early modules, with a new first-stage fstab. The original logical and mixed images are retained as two-volume test fixtures. The mixed layout conflicts with the observed logical vendor.

Each logical name has an ext4 entry per recovery and an EROFS fallback on the same mapped device. Recovery assigns physical logdump to /metadata. This diagnostic requests a read-only ext4 mount without journal replay and omits format, repair, cache and userdata instructions. It assumes LP metadata lives on system based on earlier serial evidence. It does not supply a complete Android data, encryption or AVB policy. Verify downloads with `sha256sum -c SHA256SUMS` in this directory.

[Current audit and QEMU results](../../../CURRENT_STATUS.md) · [Repacking instructions](../../../docs/TULIP_ANDROID_FIRST_STAGE.md)

## Qualcomm vendor test

Start [the USB serial reader](../../../docs/GETTING_THE_LOG.md#tulip-retrofit-on-linux-738) before temporarily booting `boot-tulip-qcom-serial.img`. Hardware verification of this new image is pending. It uses the 7.3.8 kernel, Shenchao DTB, modules, first-stage fstab and Android init payload verified against the earlier serial image. The diagnostic gadget occupies the USB controller and can affect Android USB startup.

Two captures from `boot-tulip-retrofit-serial.img` reached second-stage init after all five ext4 mounts. Android searched for `init.tulip.rc` and vold failed to find the default fstab. Init then waited for `vdc keymaster earlyBootEnded`. The captures include repeated missing Keymaster 3.0 and maintenance service messages.

The new cmdline uses `androidboot.fstab_suffix=tulip` to find the ramdisk first-stage file. After switching root, Android can fall back to `fstab.qcom` and import `init.qcom.rc` through `androidboot.hardware=qcom`. These names come from reference trees. The installed vendor image still needs confirmation. [Tulip fstab](https://github.com/sundrams-playground/device_xiaomi_tulip/blob/a17/rootdir/etc/fstab.qcom) · [Common board configuration](https://github.com/sundrams-playground/device_xiaomi_bouquet-common/blob/a17/BoardConfigCommon.mk) · [Qualcomm init imports](https://github.com/sundrams-playground/device_xiaomi_bouquet-common/blob/a17/rootdir/etc/init.qcom.rc)

The bootloader reported `c0c4000.sdhci`. During first-stage init a bounded helper creates a relative symlink in Android's temporary /dev from `block/platform/soc/c0c4000.sdhci` to the mainline controller at `block/platform/soc@0/c0c4000.mmc`. It checks that both paths reach the same system link. Vendor init can then create /dev/block/bootdevice. The reference vendor runs mount_all and starts qseecomd before waiting on its listeners. [Vendor init actions](https://github.com/sundrams-playground/device_xiaomi_bouquet-common/blob/a17/rootdir/etc/init.target.rc)

The launcher verifies the eMMC identity and physical system partition 61, sets the MMC driver's volatile force_ro flag, and checks both disk and partition readback before invoking Android. It halts on a mismatch. Writable data mounts and normal framework startup are outside this read-only test. Reboot to clear the flag. [Linux MMC driver](https://github.com/gregkh/linux/blob/v7.3.8/drivers/mmc/core/block.c)

## Keymaster dependency

The earlier Tulip kernel capture reports QSEECom version 0x1001000 followed by an untested-machine skip. Linux 7.3.8 lists a UEFI auxiliary client. The 4.19 vendor kernel exposes a character device with native and compat ioctls. The vendor interface still requires porting or a compatible HAL. The launcher reports whether /dev/qseecom exists before handing off. Check the next log for vendor init imports, mount failures, qseecomd startup, listener readiness and the exit status of earlyBootEnded. [Mainline QSEECom](https://github.com/gregkh/linux/blob/v7.3.8/drivers/firmware/qcom/qcom_qseecom.c) · [Vendor QSEECom](https://github.com/INFIYCOOL/android_kernel_xiaomi_sdm660_419/blob/back-susfs-bakasu-test/drivers/misc/qseecom.c)
