# First real kernel logs from the phone (three ADB captures, 2026-12-03/04)

Files: tulip-kernel-bWV4WUul.log (reaches 81.8 s), tulip-kernel-E1Y1VwJD.log (ends 3.3 s), tulip-kernel-EBXJXbHu.log (ends 2.7 s).
The two short ones are early snapshots; all analysis below is from the long one. Kernel: Linux 7.2.3 built with Neutron clang (banner), test ramdisk,
panel patches 0006/0007 not yet in this build (the branch has since gained them).
Read only. Nothing was built or run by me.

## What works (visible in the log)
- Userspace reached at about 1.9 s. 8 CPUs online, about 4 GB RAM (3.67 GB available).
- eMMC: HS400 with Enhanced Strobe, 58.2 GiB, 53 partitions, command queueing on. The test init finds system, vendor and userdata by name.
- Display: DPU (hardware revision 0x30020000), DSI and the Adreno GPU all bind; `Initialized msm 1.13.0`; framebuffer console moves from simpledrm to msmdrmfb.
- Inputs: power key, volume/reset key, GPIO keys and the hall sensor register. RTC and zram register. ramoops registers as the pstore backend at 0xa0000000.
- USB: the dwc3 controller (a800000.usb) binds the gadget; ADB and serial come up at about 2.7 s, which is how these logs reached your PC.
- The second SD controller probes; "no SD card" because none was inserted.

## Not in the log, and why (expected for this test image)
Touchscreen, audio, modem, Wi-Fi, Bluetooth, haptics and the backlight driver are loadable modules and this image loads none. No evidence either way yet.

## Findings
1. **Your phone has the Shenchao panel.** The bootloader passes `mdss_mdp.panel=...nt36672a_e7t_shenchao_fhdplus_video...` on the kernel command line. This build used the Tianma tulip init sequence. Patch 0007 in the branch adds the Shenchao E7T variant; I checked its 12 DSI commands against the Xiaomi 4.19 Shenchao table and they are byte-for-byte identical (the first byte of each, incl. the 80 ms wait after 0x11). Use the `tulip-shenchao` DTB for this phone.
2. **Display clock warning.** `mdp_clk_src: rcg didn't update its configuration` (a WARNING from dpu_kms_init). Patch 0006 moves the initial clock request to after the DPU is powered, which matches the cause (it ran before runtime PM). Needs a new build to confirm.
3. **GPU firmware not found** (`qcom/a530_pm4.fw`). Already handled on the branch (stage-firmware.sh and the diagnostic ramdisk).
4. **Spurious PMIC interrupt.** `spmi: cleanup_irq apid=52 sid=0x3 per=0xd8` is the PM660L WLED peripheral (leds@d800, interrupts <0x3 0xd8 ...) firing before its driver is loaded. Harmless here; check again once the WLED module loads.
5. **SD card I/O voltage.** `l2: unsupportable voltage range: 3300000-3096000uV`: the SD host asks for 3.3 V from an LDO whose hardware maximum is about 3.1 V. Harmless without a card; test with a card inserted before calling the SD slot working.
6. **Boot image alignment.** `[Firmware Bug]: Kernel image misaligned at boot` because the kernel is loaded at base + 0x8000. The kernel runs anyway. If you want to remove it, try a larger `--kernel_offset` (for example 0x80000) in make-bootimg.sh; unverified how this bootloader handles it.
7. **PSCI.** `failed to set PC mode: -3` is a firmware limitation of this bootloader/TZ; harmless for now.
8. **Bootloader-added arguments.** It appends `_oot=/dev/dm-0`, a `dm="system none ro,0 1 android-verity /dev/mmcblk0p61"` table, `androidboot.bootdevice=c0c4000.sdhci`, `androidboot.verifiedbootstate=orange` and others. The kernel ignores the dm table (reported as unknown parameters), good. For the Android tree note the bootloader's device name is `c0c4000.sdhci` while mainline calls it `c0c4000.mmc`; the Android tree's `androidboot.boot_devices=soc@0/c0c4000.mmc` is the right one for mainline.
9. Minor boot time: about 0.6 s goes to RAID6 benchmarking from the arm64 defconfig; the IOMMU debugfs banner is also on. Both can be switched off in a later config pass.

## Next
Build with 0006 and 0007 and the Shenchao DTB, reboot-test, and check: no `mdp_clk_src` warning, panel shows a correct picture, then add module loading to the test image to see touch, audio, modem and Wi-Fi probe.
