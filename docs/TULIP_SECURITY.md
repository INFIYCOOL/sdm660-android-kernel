# Tulip early Android security services

## Evidence from the phone

The [28632a1 diagnostic](../handoff/tulip-7.3.8/28632a1/README.md) kept eMMC read-only. In the 234-second capture the modem VFAT partition mounted at `/vendor/firmware_mnt` at 20.266 seconds. The Bluetooth and DSP firmware mounts also succeeded. Android started `vendor.qseecomd` at 21.228 seconds and the listener property wait completed. The first `gatekeeper-1-0` and `keymaster-3-0` aborts occurred at 21.788 and 21.811 seconds. Each service aborted 43 times. The log ends without a HAL abort message or Zygote start. `vdc keymaster earlyBootEnded` was still waiting. A successful mount or property change cannot establish which trusted app loaded.

The same capture reported `/dev/qseecom` absent before Android init. An earlier capture logged `qseecom: found qseecom with version 0x1001000` and `qseecom: untested machine, skipping`. The [pinned SCM implementation](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/drivers/firmware/qcom/qcom_scm.c) checks a machine list. The [kernel QSEECom clients](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/drivers/firmware/qcom/qcom_qseecom.c) do not expose Android's 4.19 `/dev/qseecom` listener and app-loading ABI. A machine-list entry alone cannot satisfy that interface.

Both Tulip DTBs describe `qcom,prng-ee`. The handset loaded rng-core, arm_smccc_trng and qcom-rng before `prng_seeder`. The [Qualcomm driver](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/drivers/char/hw_random/qcom-rng.c) reports `TRNG support not detected` for this compatible. The seeder's hardware read failed with `ENODEV` even though Linux had initialized its own CRNG. A verified hardware entropy source remains necessary.

## What the reference files establish

The public [Bouquet device files](https://github.com/Bouquet-Dynamic-Development/android_vendor_xiaomi_bouquet/tree/ac2cae459bdceb7055ca6201676ec2f85a62347f/proprietary/vendor) define both early service names seen in the log. Their [common vendor files](https://github.com/Bouquet-Dynamic-Development/android_vendor_xiaomi_bouquet-common/tree/7d2a1763776ffa4d29dc3be04012c1455019a58e/proprietary/vendor) provide the loader. Static ELF inspection found the following dependencies.

| Component | Evidence |
|---|---|
| Keymaster 3.0 and Gatekeeper 1.0 | The QTI service executables are ELF64. Both corresponding `lib64/hw` implementations need `libkeymasterdeviceutils.so`. Check the implementation libraries as well as the service executables. |
| `libkeymasterdeviceutils.so` | Imports `QSEECom_start_app`, `QSEECom_send_cmd` and `QSEECom_shutdown_app`. Contains `keymaster`, `keymaster64` and `/vendor/firmware_mnt/image`. |
| `libQSEEComAPI.so` | Contains `/dev/qseecom` and imports `ion_open`, `ion_alloc_fd` and `ion_close` from the ION API. Check the installed `libion.so` backend before drawing conclusions about the allocator device. A successful system DMA heap test covers only that heap. |
| `vendor.qti.hardware.qseecom@1.0-impl.so` | Imports listener registration, request/response and modified command interfaces. |

For a second comparison, nine files from the [sundrams-playground reference](https://github.com/sundrams-playground/vendor_xiaomi_bouquet-common/tree/e89da7d6ee48f0d2ead0043af604430f5fba2c19/proprietary/vendor) matched the hashes in its [device list](https://github.com/sundrams-playground/device_xiaomi_bouquet-common/blob/029a3dbbb2bdab2a34e09363090516d24db5e960/proprietary-files.txt). They comprise `qseecomd` and both ELF classes of `libQSEEComAPI`, `libkeymasterdeviceutils`, `libkeymasterprovision` and `libkeymasterutils`. These files differ from the first reference. Both sets have the same loader, firmware path and allocator indicators described above. Neither set has been matched to the installed build.

| ELF64 file relative to vendor | Bouquet SHA-256 | Second reference SHA-256 |
|---|---|---|
| `lib64/libkeymasterdeviceutils.so` | `2e4e0a7244bd76b35e6055506c5a32c6a4dbb47ec7c7743ac8971110cdb11a54` | `6b0a1020ee828cae9dd5ab035915758e34407fd7dbeea7571b67407bc4051fd2` |
| `lib64/libQSEEComAPI.so` | `a0e92923f71b3420eca4bb19ec7eb4e7b42aad834d6b437b1572e636e971a986` | `1ee138316ba09b06b7fa7c0e2c3bef5ef0308491d7792446e37d70457805b41e` |

## Compare an extracted vendor tree offline

Use the exact installed build. From the port root, with Python 3.9+ and GNU readelf, point the tool at the directory containing `etc/init`, `bin`, `lib` and `lib64`.

```sh
mkdir -p out
python3 -I -B scripts/tulip-vendor-services.py out/extracted/vendor > out/tulip-services.json
```

The tool reads metadata without executing the binaries. It prints partial JSON and returns nonzero for missing early service families or expected vendor paths. Init rules in other partitions, VNDK libraries, dynamically constructed paths and late loads may require manual checks. A match establishes file identity only. Look for the first matching Android crash log or tombstone to distinguish loader, service registration, allocator, trusted app and SELinux failures. The public sample lacks the platform-built HIDL interface libraries, so its inventory is partial.

The repository's generic Android product uses its own security service packages. The serial diagnostic loads the installed vendor configuration. Changes to that generic product cannot resolve a crash in the installed HALs without an appropriate integration build. No proprietary files are included here.
