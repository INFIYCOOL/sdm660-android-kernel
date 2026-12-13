# Firmware the mainline kernel asks for (tulip / whyred)

Only firmware is reused from the stock vendor side. Names below are taken from the mainline device trees and driver source
in qcom-sdm660-7.2.y; "stock location" is where such files are typically found on Xiaomi SDM660 images and must be checked on
your own images. Android can add `/vendor/firmware/` via `firmware_class.path`; the standalone serial diagnostic has no vendor mount and uses `/lib/firmware/` in its ramdisk.

| Consumer | File requested | Where the name comes from | Typical stock location | Notes |
|---|---|---|---|---|
| Modem (remoteproc_mss) | `mba.mbn`, `modem.mdt` (+ `modem.bNN`) | `firmware-name` in tulip.dts / whyred-common.dtsi | firmware_mnt/image (NON-HLOS) | verified in dts |
| ADSP (adsp_pil) | `adsp.mdt` (+ `adsp.bNN`) | default in `qcom_q6v5_pas.c` (`adsp_resource_init`) | firmware_mnt/image | dts sets no override |
| Tulip Adreno 509 command processor | `qcom/a530_pm4.fw`, `qcom/a530_pfp.fw` | A509 entry in mainline `a5xx_catalog.c` and Xiaomi 4.19 `adreno-gpulist.h` | vendor/firmware | The keyed diagnostic includes the linux-firmware copies and license in its ramdisk for early probe. |
| GPU zap shader | `a512_zap.mbn` | `&adreno_gpu_zap firmware-name` | vendor/firmware | The Tulip diagnostic installs the complete, digest-pinned [Tulip vendor ELF](https://github.com/M0Rf30/postmarketos-vendor-xiaomi-tulip/blob/466518cfbaa8dfc70f3cd83adbc989537cbe48f8/qcom/a512_zap.elf) as `/lib/firmware/a512_zap.mbn` for early probe. A split MDT header also requires its matching segments. |
| Venus video | `qcom/venus-4.4/venus.mdt` (+ `.bNN`) | `&venus firmware-name` | vendor/firmware/venus.* | verified in dts |
| Wi-Fi (WCN3990, ath10k_snoc) | files under `ath10k/WCN3990/hw1.0/` (`firmware-5.bin`, `board-2.bin`, `wlanmdsp.mbn`) | `WCN3990_HW_1_0_FW_DIR` in ath10k hw.h | wlanmdsp.mbn in firmware_mnt/image | The SNOC driver requests board data and a firmware descriptor. The WLAN DSP loading path still needs hardware verification. |
| Bluetooth (WCN3990) | `qca/crbtfw<rom>.tlv`, `qca/crnv<rom>.bin` | name pattern in `btqca.c` for WCN399x | bt_firmware / vendor/firmware | `<rom>` = chip ROM version, known only at runtime |
| rmtfs (modem storage) | partitions `modemst1`, `modemst2`, `fsg`, `fsc` | `rmtfs -P` in init.vendor.rc; file_contexts | eMMC partitions, not files | back up with scripts/00-backup-partitions.sh first |

## Tulip firmware checks

The Linux 7.3.8 staging script reads the ELF program headers for the modem, ADSP and Venus. It checks external segments against their expected sizes and leaves inline data inside the original file. See the [Qualcomm MDT loader](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/drivers/soc/qcom/mdt_loader.c) and the [modem loader](https://github.com/sdm660-mainline/linux/blob/7932d6f404dee758d47fd428c8ea7867b3202fb6/drivers/remoteproc/qcom_q6v5_mss.c).

* Bluetooth requires a WCN3990 patch and NVM with the same two ROM digits. Only matched pairs are staged. The actual ROM version still needs a handset probe.
* The TAS2557 speaker amplifier requests `tas2557_uCDSP.bin` or `tas2557_pg1p0_uCDSP.bin` depending on chip revision. Staging checks the minimum header length and magic. The amplifier driver must validate the rest.
* When present, Keymaster and Gatekeeper need their numbered segments and a matching 32-bit or 64-bit common library. These files alone cannot provide the vendor QSEECom driver or unlock encrypted data.

Use a single stock dump. Invalid sets stop publication. Missing optional apps or amplifier revisions cannot silently replace a previously staged copy. The offline tests use synthetic files. They establish file layout only. Signature verification and device operation remain untested. No stock dump is included in the diagnostic.

## Tulip Wi-Fi board data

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
