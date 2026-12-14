# Tulip hardware entropy — blocked

The strongest explanation for the seeder's `ENODEV` is **no selected hardware RNG at read time**. The Qualcomm device binds successfully but deliberately supplies no entropy. Firmware TRNG discovery and probe results are still unknown. Linux CRNG initialization alone cannot answer either question.

## Evidence

Paths are relative to the port checkout. `D` means `out/tulip-dec13`, `M` means `D/full-set/lib/modules/7.3.8-sdm660+`. All three modules below matched the decompressed entries in `D/neutron/modules.tar` byte for byte. These are build references. The handset observations come from `docs/TULIP_SECURITY.md:9` and `handoff/tulip-7.3.8/9b4c823/README.md:51`.

- `D/neutron/sdm660_android_defconfig.built:2755–2762` enables the core and both drivers as modules. `android/device/generic/sdm660/tulip/modules.early:1–3` lists them. The handset report places all three loads before `prng_seeder`. Loading alone does not establish registration.
- Both `D/neutron/sdm636-xiaomi-tulip{,-shenchao}.dtb` files have `/soc@0/rng@793000`, `qcom,prng-ee`, size `0x1000`, clock `core`, no disabled status. See `out/tulip-738/dt/arch/arm64/boot/dts/qcom/sdm630.dtsi:539–544`. `D/qrng-hw.c:99–106,113–129,132–154` sets PRNG-EE support false. The reported `TRNG support not detected` path returns success before MMIO, clock acquisition or `devm_hwrng_register`. The message follows match data, not a hardware self-test. `D/qcom-rng.c` is a saved 404 response.
- `D/main.rs:41–42,87–90,115–127` defaults to `/dev/hw_random`, opens the file and parks on setup failure. `D/conditioner.rs:32–36,55–61` distinguishes the initial `read_exact` from reseed. The reported read error is consistent with an accessible node. In `M/rng-core.ko` (`llvm-objdump -dr`, `.text` offsets), `rng_dev_open` at `0xf78` checks file mode. `rng_dev_read` at `0xbd8–0xbdc` tests `current_rng` (`.bss+0x28`), branches on NULL to `0xe5c–0xe64` and returns `-19` if no bytes were read (`0xf20–0xf24`). Provider errors can propagate too (`0xe78`).
- `M/modules.alias:8` maps `platform:smccc_trng` to `arm_smccc_trng`. Its `.ko` calls `devm_hwrng_register` from probe at `.text+0x5c`. The read path maps hard errors to `-EIO` (`0x214,0x220`). No saved evidence confirms a firmware platform device, bound driver or selected provider on this phone.

## Next measurement and decision

On an authorized diagnostic boot, timestamp `/sys/class/misc/hw_random/{rng_available,rng_current}` immediately before seeder setup and again after failure. Record the actual source path, open vs initial read vs reseed, byte count and errno only. Check `/sys/bus/platform/devices/smccc_trng*`, its `driver` link, and firmware discovery, deferred probe and registration errors. Keep missing or denied sysfs reads distinct from empty values. Never log random bytes.

- Empty list and `none` confirm no selected provider at that instant. Absent platform device calls for checking SMCCC TRNG discovery and firmware support. A present unbound device calls for its probe errno. A listed but unselected source calls for checking selection and initialization.
- A later working provider supports fixing readiness ordering before seeder setup, since a parked seeder cannot recover on its own. A selected provider at failure calls for checking the actual node and provider read result. Validate initial seed and reseed with the verified source.

No source or DT change is justified yet. Retain the PRNG-EE compatible and existing quality. Do not substitute software random output or claim hardware entropy without a verified source.
