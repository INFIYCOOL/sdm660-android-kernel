# v21-testing — pre-release: RRADC built-in so the SMB2 charger can bind

Beta pre-release. Compiles cleanly. Built by Neutron Clang; the kernel reaches
userspace on the phone with the minimal test initramfs, but the charger binding
and Android HAL behaviour are still unproven on hardware.

## What changed since v20-testing

- `CONFIG_QCOM_SPMI_RRADC=y`: the PM660 Round Robin ADC provides the
  `usbin_i` / `usbin_v` IIO channels the `qcom-smbx` charger reads at probe.
  As a module it never registered in the minimal test initramfs (which loads
  no modules), so the charger stayed deferred with
  `Couldn't get usbin_v IIO channel`. Built-in makes the provider available
  before the SMB2 charger probes.
- `qcom-spmi-rradc` removed from `modules.all`, `modules.early`,
  `modules.sizes.txt` and both `init.modules.rc` (tulip and whyred).
- `CONFIG_CHARGER_QCOM_SMB2=y` (from the previous series) keeps `qcom_smbx`
  built-in alongside it.

## Verified off the phone

- CI run 51341303766 on `mainline-android-port` @ 03d40b4: Neutron Clang
  build, module-payload check and `verify-bootimg.py` all pass.
- `modules.builtin` in `modules.tar` lists `qcom_smbx.ko` and
  `qcom-spmi-rradc.ko`; neither is shipped as a loadable module.
- `check-tulip-modules.py`: all 90 Tulip vendor modules and the init load list
  match the payload.
- `verify-bootimg.py` on `boot-tulip-test.img`: `PASS` (msm-id 0x159,
  board-id 0x40008).

## Still open (needs the handset)

- Charger binding: flash `boot-tulip-test.img` and confirm `qcom-smbx-charger`
  probes and `usbin_v`/`usbin_i` channels resolve.
- Keymaster/Gatekeeper HAL aborts and hardware entropy `ENODEV` (patch 0022
  is in this build; no handset retest yet).
- Boot-log noise from upstream DT: `anoc2_smmu` SPI 374-378 declared
  `LEVEL_LOW`, SD `vqmmc` 3.3 V vs 3.1 V L2 cap, and missing `a530_pm4.fw`.
