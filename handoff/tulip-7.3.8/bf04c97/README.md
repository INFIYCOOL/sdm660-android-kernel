# Tulip kernel bf04c97 · Android first-stage test images

[Neutron run 48977410907](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/48977410907) builds Linux 7.3.8 with patches 0001 through 0015. This includes the UID table linkage change. Image.gz SHA-256 is `5eee4d44d08780a54f598503d1bbf9d4fafa536fa0982647602a9d099c20c863`. The matching modules.tar SHA-256 is `d51072ee0712f5e2c6ffe104016db41193479842c760cb15ad25bc3bc0b90621`.

The image ending in **retrofit.img** matches the five logical volumes in the supplied recovery mapping. It uses the same Shenchao DTB, Linux kernel and three early modules, with a new first-stage fstab. The original logical and mixed images are retained as two-volume test fixtures. The mixed layout conflicts with the observed logical vendor.

Each logical name has an ext4 entry per recovery and an EROFS fallback on the same mapped device. Recovery assigns physical logdump to /metadata. This diagnostic requests a read-only ext4 mount without journal replay and omits format, repair, cache and userdata instructions. It assumes LP metadata lives on system based on earlier serial evidence. It does not supply a complete Android data, encryption or AVB policy. No handset test was performed. Verify downloads with `sha256sum -c SHA256SUMS` in this directory.

[Current audit and QEMU results](../../../CURRENT_STATUS.md) · [Repacking instructions](../../../docs/TULIP_ANDROID_FIRST_STAGE.md)

## USB serial from first-stage Android init

Use `boot-tulip-retrofit-serial.img` for a temporary diagnostic boot if the ADB watcher stays disconnected. Start [the Linux reader](../../../docs/GETTING_THE_LOG.md#tulip-retrofit-on-linux-738) on the PC first. The launcher sets up `ttyGS0`, then hands PID 1 to the original Android init. The kernel, Shenchao DTB, fstab, modules and Android init payload match the retrofit image. This diagnostic occupies the USB controller and may affect Android USB startup. Handset validation is pending.

The host and ARM64 user-mode QEMU tests simulated a delayed or absent controller, configfs failure and a missing host. A virtual serial port test covered device filtering and reconnects. The next evidence needed is a phone log around `handing PID 1` and the first mount or init error after it.
