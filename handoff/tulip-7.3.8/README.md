# Tulip · Linux 7.3.8 · 12 December 2026

[Updated images after the UID patch](bf04c97/README.md) · [Audit status](../../CURRENT_STATUS.md)

These Android 16 first-stage development images use the Shenchao panel tree for the Xiaomi Redmi Note 6 Pro. Neither file is a complete ROM. Both remain handset-untested. The partition tables determine which layout applies.

| Image suffix | LP metadata location | System | Vendor |
|---|---|---|---|
| `logical.img` | system | logical | logical |
| `mixed.img` | system | logical | physical ext4 |

Both include Google's API 36 r02 ARM64 init, pinned Adreno firmware and the three early modules from the same Neutron build. Only first-stage mounts are included. There is no userdata format rule. Run `sha256sum -c SHA256SUMS` in this directory.

## Build and verification

[Neutron Clang](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/48958486113) and [GCC](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/48958486111) passed at `4bc108a`. The Neutron artifact is `kernel-artifacts-neutron`. The CI images ending in `-test.img` run the diagnostic init.

- Neutron Image.gz SHA-256 is `9a5764a7849afe181fd2c02df654cea3278c1463a20861ddd91e416571b6faac`. The Clang warnings file is empty. Both checked-in Tulip DTBs match independent builds and Neutron artifacts byte for byte.
- The Shenchao DT and `--extra rmnet` select exactly 81 vendor modules including dependencies. Both DTBs enable IPA and BAM. The module and firmware checks cover packaging only.
- The packer at `2f2df82` omits the redundant rdinit option that the kernel rewrote to rd_nit. Logs show Linux ran /init by default. The final images passed checks of kernel, DTB, init digest, fstab, firmware path and early module bytes.

To repack from the repository root, use the extracted Neutron artifact and the [pinned SDK ramdisk](../../docs/TULIP_ANDROID_FIRST_STAGE.md).

```sh
bash scripts/make-tulip-android-image.sh ARTIFACT_DIR ramdisk.img logical.img logical system
bash scripts/make-tulip-android-image.sh ARTIFACT_DIR ramdisk.img mixed.img mixed system
```

## Emulator results and remaining work

[QEMU 48956131832](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/48956131832) ran a debug kernel from `547bc55` before the IPA series. It used a virtual board, test ramdisks and an Android SDK control disk. [Console excerpts](qemu-evidence.txt) show 29 passing feature checks, no failures and three successful first-stage handoffs using physical, logical and mixed layouts. This run did not exercise the final phone images, IPA, real eMMC or the panel.

The SDK mounted system, vendor, system_ext, product and system_dlkm. SELinux entered enforcing mode at 188.519 s. Android second-stage init started at 197.997 s and started ueventd at 251.056 s. At 340.776 s the property service rejected ro.cold_boot_done. The final line at 534.476 s shows init waiting for coldboot completion. The workflow checks entry into second stage. Android framework startup remains unverified.

The SDK vendor partition contains Ranchu services. With hardware set to Tulip, the log reports missing Tulip init files and no default fstab after the root switch. Check the vendor hardware files and compiled SELinux policy from this same SDK disk. Compare the policy's property_service set decisions for init and ueventd to the enforcing guest. Keep the first-stage mount and enforcing checks. Confirm that init advances past the coldboot wait before testing later services.

Comparing Neutron to the [Android 16 base for 6.12](https://android.googlesource.com/kernel/configs/+/refs/heads/android16-release/b/android-6.12/android-base.config) yielded seven differences across 260 entries. HID_PLAYSTATION is modular. ASHMEM, CPU_FREQ_TIMES, DM_DEFAULT_KEY, NF_CT_PROTO_DCCP, NF_CT_PROTO_UDPLITE and SCHED_DEBUG are absent. This comparison does not establish VINTF compliance. A product requiring dm-default-key metadata encryption needs additional support before mounting its data.

[Changes and audit reports](../tulip-2026-12-11/kernel-progress.md) · [Device verification matrix](../../FEATURE_MATRIX.md)
