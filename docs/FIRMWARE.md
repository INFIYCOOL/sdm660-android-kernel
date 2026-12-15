# Firmware the mainline kernel asks for (tulip / whyred)

The table lists typical locations in Xiaomi SDM660 images. Check your dump against the current device trees and driver sources. The Android product adds `/vendor/firmware/` via `firmware_class.path`. The standalone serial diagnostic uses `/lib/firmware/` in its ramdisk.

| Consumer | File requested | Where the name comes from | Typical stock location | Notes |
|---|---|---|---|---|
| Modem (remoteproc_mss) | `mba.mbn`, `modem.mdt` (+ `modem.bNN`) | `firmware-name` in tulip.dts / whyred-common.dtsi | firmware_mnt/image (NON-HLOS) | verified in dts |
| ADSP (adsp_pil) | `adsp.mdt` (+ `adsp.bNN`) | `qcom_q6v5_pas.c` (`msm8996_adsp_resource` for SDM660) | firmware_mnt/image | dts sets no override |
| Tulip Adreno 509 command processor | `qcom/a530_pm4.fw`, `qcom/a530_pfp.fw` | A509 entry in mainline `a5xx_catalog.c` and Xiaomi 4.19 `adreno-gpulist.h` | vendor/firmware | The keyed diagnostic includes the linux-firmware copies and license in its ramdisk for early probe. |
| GPU zap shader | `a512_zap.mbn` | `&adreno_gpu_zap firmware-name` | vendor/firmware | The Tulip diagnostic installs the complete, digest-pinned [Tulip vendor ELF](https://github.com/M0Rf30/postmarketos-vendor-xiaomi-tulip/blob/466518cfbaa8dfc70f3cd83adbc989537cbe48f8/qcom/a512_zap.elf) as `/lib/firmware/a512_zap.mbn` for early probe. A split MDT header also requires its matching segments. |
| Venus video | `qcom/venus-4.4/venus.mdt` (+ `.bNN`) | `&venus firmware-name` | Tulip `firmware_mnt/image/venus.*` | verified in dts |
| Wi-Fi (WCN3990, ath10k_snoc) | `ath10k/WCN3990/hw1.0/firmware-5.bin` and `board-2.bin` in the same directory | `WCN3990_HW_1_0_FW_DIR` in ath10k hw.h | Tulip `firmware_mnt/image/bdwlan.*` | See the board conversion below. |
| Tulip WLAN DSP | `wlanmdsp.mbn` beside `mba.mbn` | `tqftpserv` read-only translation | `firmware_mnt/image/wlanmdsp.mbn` | The actual remote request needs hardware evidence. |
| Bluetooth (WCN3990) | `qca/crbtfw<rom>.tlv`, `qca/crnv<rom>.bin` | name pattern in `btqca.c` for WCN399x | bt_firmware / vendor/firmware | `<rom>` = chip ROM version, known only at runtime |
| Tulip sensor registry | `qcom/sensors/sns.reg-xiaomi,tulip` | `qcom_sns_reg` | board-specific registry or `sns.reg` in the dump | Prefer the board-specific file. Keep device-specific calibration private. |
| Tulip modem storage | partitions `modemst1`, `modemst2`, `fsg`, `fsc` | `rmtfs -P -r -s` in `init.tulip.rc` | eMMC partitions | The service opens backing files read-only and keeps modifications in RAM. |

## Tulip firmware checks

The Linux 7.3.8 staging script reads the ELF program headers for the modem, ADSP and Venus. It checks external segments against their expected sizes and leaves inline data inside the original file. See the [Qualcomm MDT loader](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/drivers/soc/qcom/mdt_loader.c) and the [modem loader](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/drivers/remoteproc/qcom_q6v5_mss.c).

* Both Tulip panel DTBs select `qcom,wcn3990-bt` without a `firmware-name` override. Staging requires `qca/crbtfwXX.tlv` and `qca/crnvXX.bin` with the same two lowercase hexadecimal ROM digits. It also preserves `qca/crnvXXu.bin` when supplied for that pair. The [driver](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/drivers/bluetooth/btqca.c#L898-L906) selects the `u` suffix only for controller SoC ID `0x40014320`. The two NVM files are distinct and neither substitutes for the other. The actual Tulip controller ID and ROM remain unverified.
* The TAS2557 speaker amplifier requests `tas2557_uCDSP.bin` or `tas2557_pg1p0_uCDSP.bin` depending on chip revision. Staging checks the minimum header length and magic. The amplifier driver must validate the rest.
* The sensor registry must extend beyond offset `0x611c` for the last SMGR group. This size check cannot validate the calibration or board identity.
* Staging preserves `keymaster.mdt`, `keymaster64.mdt` and `gatekeeper.mdt` independently when supplied. Each needs its numbered segments and a matching `cmnlib` or `cmnlib64` based on ELF class. Each image must contain payload bytes and the total header and segment size must fit the 32-bit QSEECom image length. Both public [Keymaster references](TULIP_SECURITY.md) contain `/vendor/firmware_mnt/image`. The staging directory under `/vendor/firmware` serves the kernel.
* Common-library segments must be nonempty. The [firmware loader](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/drivers/base/firmware_loader/main.c#L549) calls `kernel_read_file_from_path_initns`. The [kernel reader](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/fs/kernel_read_file.c#L55-L59) rejects empty files. It uses `scoped_with_init_fs()` for path resolution. Patches 0019 and 0020 preserve that filesystem view across the Android init namespace switch. The actual firmware mount and secure app acceptance still require device evidence.
* Leave `TULIP_QSEE_LOADER_FILES` unset on the tested handset layout. Android mounts firmware VFAT over `/vendor/firmware_mnt` there. For a Tulip product using the QTI loader **without** that mount, rerun staging and set `TULIP_QSEE_LOADER_FILES=true` before reading the product makefiles. This also copies the validated trusted apps and common libraries to `/vendor/firmware_mnt/image`. The build rejects missing or outdated staging and requires at least one Keymaster set. Match its name to the actual vendor loader. This option supplies files only. It cannot implement the kernel QSEECom interface or prove secure-world acceptance.

Use a single stock dump. Invalid sets stop publication. Missing optional apps or amplifier revisions cannot silently replace a previously staged copy. The offline tests use synthetic files. They establish file layout only. Signature verification and device operation remain untested. No stock dump is included in the diagnostic.

## Tulip wireless regulatory database

The product copies `regulatory.db` and `regulatory.db.p7s` from `android/device/generic/sdm660/tulip/wireless-regdb/` to `/vendor/firmware/` and the license to `/vendor/etc/wireless-regdb/`. QEMU uses the same pair under `/lib/firmware/`. The built kernel requires a signed database and includes regulatory keys. `tests/test-tulip-product.py` checks all three deployed digests.

The [upstream archive](https://www.kernel.org/pub/software/network/wireless-regdb/wireless-regdb-2026.09.03.tar.xz) matched [kernel.org's checksum list](https://mirrors.edge.kernel.org/pub/software/network/wireless-regdb/sha256sums.asc) at SHA-256 `b22e0901227b820cd1c280abe681a15b773a5103a5e10dc442e94ebb34cbf58d`. Both binaries are byte-for-byte upstream copies. The license omits the final blank line. The guest rejects missing or malformed regulatory data. Hardware association still needs WCN3990 board data and a physical radio.

## Tulip WLAN DSP and Wi-Fi board data

The stock Tulip [fstab](https://github.com/AkhilmsAchu/xiaomi_tulip_dump/blob/b8e7db3f547136a11abc53bd5253aa622fd79590/vendor/etc/fstab.qcom#L14-L17) mounts the modem partition at `/vendor/firmware_mnt`. The [MPSS read-only firmware link](https://github.com/AkhilmsAchu/xiaomi_tulip_dump/blob/b8e7db3f547136a11abc53bd5253aa622fd79590/vendor/rfs/msm/mpss/readonly/firmware) points there. The [modem image directory](https://github.com/AkhilmsAchu/xiaomi_tulip_dump/tree/b8e7db3f547136a11abc53bd5253aa622fd79590/modem/image) and the [Tulip Linux firmware package](https://github.com/M0Rf30/postmarketos-vendor-xiaomi-tulip/tree/466518cfbaa8dfc70f3cd83adbc989537cbe48f8) both place `wlanmdsp.mbn` alongside `mba.mbn` and `adsp.mdt`.

Rerun staging and rebuild the Tulip vendor image to install `/vendor/firmware/wlanmdsp.mbn`. The Android [tqftpserv translator](../android/device/generic/sdm660/shared/vendor/tqftpserv/translate.c) resolves `/readonly/firmware/image/wlanmdsp.mbn` relative to the remoteproc firmware directory and requires a regular file. The earlier ath10k subdirectory placement missed this lookup. Availability depends on the service starting and the remote processor requesting that path.

The WCN3990 SNOC driver requests board calibration by QMI board ID. The staging script prefers an existing `ath10k/WCN3990/hw1.0/` pair. For raw Tulip dumps it packs the 19,152-byte `bdwlan.bXX`, `bdwlan.XXX` and `bdwlan.bin` records into `board-2.bin`. The last filename maps to board ID `ff`. Conflicting IDs, multiple source directories and mismatched lengths stop publication. If the descriptor is absent during conversion, the script writes the Tulip non-BMI API 5 capabilities and TLV versions. [Tulip firmware recipe](https://github.com/M0Rf30/postmarketos-vendor-xiaomi-tulip/blob/466518cfbaa8dfc70f3cd83adbc989537cbe48f8/extract-ath10k.sh) · [Driver lookup](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/drivers/net/wireless/ath/ath10k/core.c#L1564)

An offline round trip preserved all 25 board IDs and their calibration bytes from the reference package. The generated descriptor matched its feature, WMI and HTT fields. The phone's actual board selection and radio operation remain unverified.

## Tulip serial GPU diagnostic (Linux 7.3.6)

The Shenchao serial diagnostic from [kernel run 48546882991](https://github.com/INFIYCOOL/sdm660-android-kernel/actions/runs/48546882991) reached its countdown on Tulip. The driver requested `qcom/a530_pm4.fw` at 0.884 s and got `-2` (file not found). The shipped test ramdisk contained only `/init`. An earlier capture with both command-processor files present progressed to a request for `a512_zap.mbn`.

To isolate firmware availability, use the original kernel artifact and a local cache containing `a530_pm4.fw`, `a530_pfp.fw`, `a512_zap.elf`, `LICENSE.qcom` and `NOTICE.qcom`:

```bash
bash scripts/make-tulip-gpu-test-image.sh out/neutron-48546882991 out/tulip-reference/adreno \
  out/tulip-gpu/boot-tulip-shenchao-gpu-7f83f94.img
```

This local-only repack checks the pinned input digests and verifies the firmware at the requested paths **inside the finished image**. The kernel, Shenchao DTB, command line and serial diagnostic `/init` are kept unchanged. It does not add ADB, fetch missing inputs, or publish firmware. The offline packaging regression is `bash tests/test-tulip-gpu-image.sh ARTIFACT_DIR LOCAL_FIRMWARE_DIR`.

The follow-up Tulip [serial capture](GETTING_THE_LOG.md) showed `qcom/a530_pm4.fw` and `qcom/a530_pfp.fw` both loading at 0.86 s. None of its 16 complete snapshots reported the previous firmware-not-found or GPU-init error. The log did not report secure-world acceptance of `a512_zap.mbn` or a completed GPU submission; framebuffer registration does not establish 3D acceleration.

## Use
1. Extract/mount your stock images so one directory holds vendor/firmware, firmware_mnt (NON-HLOS) and bt_firmware.
2. `scripts/stage-firmware.sh <that_dir> tulip` (or `whyred`). It reports found/missing per pattern and writes
   `android/device/generic/sdm660/<device>/firmware/device.mk`. Files go to a git-ignored `vendor-firmware/` and are not redistributed.
3. On the phone: `dmesg | grep -i -E "firmware|fw"` shows the exact filenames requested; fix any mismatch here, not by guessing.

The staging logic was tested only against a fake file tree, not against real stock images.
