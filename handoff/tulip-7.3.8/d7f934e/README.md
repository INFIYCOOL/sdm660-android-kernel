# Tulip · 90-module Android kernel package and hardware integration

## What ran

[Neutron build 49075197195](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49075197195) supplied Linux 7.3.8-sdm660+ from 4b94c34. [QEMU run 49097787175](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/49097787175) used the expanded module list from d7f934e. The guest [passed 47 checks](qemu-results.txt), including insertion of 17 early and 73 additional signed modules. It registered the sensor manager and five Industrial I/O drivers. This was a virtual ARM64 board with test init.

The [Qualcomm serial diagnostic](../4b94c34/README.md) remains unchanged. It has a different device tree, a read-only eMMC guard and only the 17 early drivers. The Android changes below require a product build. Neither a ROM nor a new phone image was built in this round.

## Kernel and product changes

- The [Qualcomm sensor manager](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/drivers/iio/common/qcom_smgr/qcom_smgr.c) discovers devices at runtime. The selector reads Tulip's modules.extra for non-DT drivers. The payload now includes kfifo_buf, sns_smgr, qcom_smgr and accelerometer, gyroscope, magnetometer, proximity/light and pressure drivers. A Shenchao selection matched the 90 names in modules.all. Probe results depend on the DSP, firmware and sensors fitted.
- 3f6cc56 adds Tulip brightness and timed white notifications, corrects PMIC paths and installs the [ueventd configuration](https://android.googlesource.com/platform/system/core/+/refs/heads/android16-release/init/README.ueventd.md) under vendor/etc. It prefers qcom-battery status and removes the blocking Wi-Fi MAC override on Tulip. Charging limits are unchanged.
- ca1a6c2 connects [Android consumer IR](https://android.googlesource.com/platform/hardware/interfaces/+/refs/heads/android16-release/ir/aidl/android/hardware/ir/IConsumerIr.aidl) to /dev/lirc0. The bring-up service accepts 30–60 kHz and caps each pulse train at 100 ms because [gpio-ir-tx masks interrupts](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/drivers/media/rc/gpio-ir-tx.c) while sending. It handles the trailing idle interval separately. Confirm node numbering, policy, timings and physical output on Tulip.
- GCC and Clang passed the host tests in `bash tests/test-tulip-hardware.sh` using Android 16 light headers, simulated sysfs and wrapped LIRC calls. `python3 -I -B tests/test-tulip-product.py` passed six tests. Binder, the Android service binaries and combined SELinux policy still require an AOSP build.

## Reproduce the AOSP input archive

With the matching Neutron artifact extracted into out/neutron, run from the port root with Python 3, kmod and zstd available.

```sh
python3 -I -B scripts/package-tulip-prebuilt.py out/neutron out/tulip-aosp.zip
```

The script requires a new destination. It verifies checksums, both native DTBs, storage config, the init list, dependencies and module signature trailers. QEMU exercises actual insertion. The generated ZIP contains Image.gz, native Shenchao and Tianma DTBs, 90 signed .ko files, the built config and SHA256SUMS. The device/ subtree maps into an AOSP source root containing this branch's Android changes. Choose `TULIP_PANEL=shenchao` for the Shenchao variant. The archive omits proprietary firmware and userspace. **Do not flash the ZIP.**

The local archive tulip-7.3.8-49075197195-90-modules-aosp.zip was independently read back and all payload hashes matched. Its SHA-256 is `0931a47aa2aaff453dc270033d65f07cad2d3a4d6f990707315daabc47b47952`. New ZIP timestamps can change the outer checksum.

## What still blocks Android

The latest handset log identifies 28632a1. It reached Android second-stage init and mounted the five logical volumes and metadata. Keymaster 3.0 and Gatekeeper 1.0 each aborted 43 times. No HAL abort message was captured. The early /dev/qseecom node was absent. A listener property wait finishing cannot prove secure communication. Obtain the matching vendor service and library versions, allocator and listener ABI, and a HAL abort reason before choosing a compatibility implementation. The hardware RNG path also needs a verified entropy source. Do not substitute a pseudo-random source for a true hardware RNG.

The next read-only serial capture should identify kernel+dtb prefix `5f34af44bbff4516`. Check the storage probes, saved F2FS errors, cache, persist and early device nodes. The new Unicode kernel passed guest filesystem tests. Handset invalid block reports and encrypted userdata remain unresolved. The diagnostic cannot validate writable /data, persistent tombstones, successful decryption or a full Android framework boot. Do not clear F2FS errors, format storage or bypass encryption to advance this test.

Zygote, system_server, Android ADB, USB file transfer, suspend and resume and the remaining [physical hardware checks](../../../FEATURE_MATRIX.md) have no new handset results.
