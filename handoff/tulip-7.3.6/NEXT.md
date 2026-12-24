# Next session

## Owner's scope

Work on Tulip, the Redmi Note 6 Pro, as a ROM-independent SDM636/SDM660 mainline Android port. Use the permitted PC folders `/home/infiycool-013/Projects/Github/` and `/home/infiycool-013/Projects/Codex/`. Put each project in its own folder. Only push to `mainline-android-port` on INFIYOP/sdm660-android-kernel. The owner reserves main and releases for separate work. Prefer GitHub Actions for full builds. Provide reviewable mbox or ZIP updates. Leave whyred aside. The latest testing instruction is **emulator only**. The owner handles the phone and has no removable SD card.

## Next milestone

1. **Boot real Android second-stage userspace in the emulator.** Start from passing run 47513459226. Preserve the two small mount fixtures as regression tests and add a separate test using compatible generic ARM64 system and vendor images with real `/system/bin/init`, linker, libraries and SELinux policies. Use a disposable virtual disk. An Infinity X download is not a prerequisite. Check system-as-root layout, Android version, fstab coverage and policy compatibility before interpreting failures.
2. **Collect a stricter success signal.** Capture the first SELinux setup or second-stage init error. Once policy loads, check service-manager registration, Binder devices and zygote startup. Record `sys.boot_completed=1` or an equivalent end-to-end framework signal before claiming Android boots. The current handoff marker alone cannot prove that.
3. **Keep evidence tied to the test environment.** QEMU covers storage discovery, device mapper and early userspace. Phone display, signed GPU execution, touch, audio, modem, Wi-Fi, Bluetooth, suspend and charging need separate hardware evidence once the owner changes the testing scope. A registered framebuffer alone cannot establish GPU acceleration.
4. **When handset testing is authorized again**, first obtain the stored diagnostic's system and vendor signature lines. A filesystem signature points to the physical path. LP geometry in system identifies the retrofit test candidate. Check other partition names, filesystems, AVB and encryption settings against the actual installation. The Android images package the port's fstab and may need additional installation-specific mount entries for e.g. product or system_ext. Real first-stage failures can occur before Android starts adbd. Earlier pstore retrieval was inconclusive.

## Repeat or diagnose the current tests

```bash
gh workflow run bughunt-qemu.yml --repo INFIYOP/sdm660-android-kernel \
  --ref mainline-android-port -f android_first_stage=true
```

Use the Actions job console or the `qemu-bughunt` artifact. Look for successful mount lines, `Switching root to '/system'`, `ANDROID FIRST STAGE HANDOFF PASS` and a clean power down in **each** layout. If there is a failure, preserve the log, identify the first failing mount or exec and compare against the last green run.

The vendor 4.19 tree was used for board and panel reference. The kernel, device tree and generic Android first-stage packaging are maintained separately so support for a device does not depend on a particular ROM. [4.19 reference](https://github.com/INFIYOP/android_kernel_xiaomi_sdm660_419/tree/back-susfs-bakasu-test) · [Pinned mainline kernel](https://github.com/sdm660-mainline/linux/commit/0118400a8373373d698f86f4a123f190d423a7ca)
