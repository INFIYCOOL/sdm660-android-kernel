# Tulip hardware entropy startup

## Confirmed source path

The Tulip DTBs in the saved 7.3.8 output expose `qcom,prng-ee` at
`/soc@0/rng@793000`. The Qualcomm driver maps that compatible to match data
with `hwrng_support = false`; its probe prints `TRNG support not detected` and
returns success before MMIO, clocks or `devm_hwrng_register`. Binding this node
does not create an hwrng provider.

The same DTBs use PSCI 1.0 with the SMC conduit. Linux's PSCI startup calls
`arm_smccc_version_init` only after a successful SMCCC version query. That
function calls `smccc_probe_trng`, which invokes `ARM_SMCCC_TRNG_VERSION`.
Only a supported version at least `0x10000` sets `smccc_trng_available`. The
SMCCC init function then registers a `smccc_trng` platform device. The module
probe registers the `smccc_trng` hwrng provider.

This makes firmware discovery the first decision point. Loading
`arm_smccc_trng.ko` cannot create the platform device when SMCCC discovery
reported unsupported TRNG. Loading `qcom-rng.ko` for `qcom,prng-ee` cannot
create a provider because that compatible is deliberately unsupported. This is
the ARM SMCCC/PSCI discovery path; the Qualcomm SCM platform driver's probe is
separate and does not establish that SMCCC TRNG was discovered.

## Ordering and selection

The saved Tulip early module list is:

```text
rng-core
arm_smccc_trng
qcom-rng
```

The saved `modules.dep` gives both drivers a dependency on `rng-core`, and the
module configuration enables all three as modules. This order is valid for
module dependencies. It does not prove that a platform device was discovered,
that either driver probed, or that a provider became current.

The hwrng core creates `/dev/hw_random` when `rng-core` initializes. It selects
the registered provider with the greatest quality unless userspace selected one.
On a read, it returns `-ENODEV` when `current_rng` is null. A provider read can
return its own error; the SMCCC provider returns `-EIO` for an unsupported
firmware response and may return zero after repeated `NO_ENTROPY` responses.
The saved seeder reads `/dev/hw_random` during setup and parks forever when
that initial read fails.

The hwrng core retries a zero-byte blocking read internally. Thus, a provider
that repeatedly returns zero can leave `prng_seeder` blocked inside the initial
read without an ioctl return or final seeder error. The diagnostic's one-time
`empty=<provider>` marker distinguishes this path from a completed read; lack
of a final `selected=` line alone is inconclusive.

Therefore the existing `ENODEV` observation is consistent with an empty hwrng
selection at seeder time. It does not distinguish missing SMCCC discovery,
failed provider registration, a late module load, or a provider removed before
the read. No source change to the genuine entropy path is justified from the
existing evidence.

## Diagnostic correction

`tests/tulip-entropy/startup.patch` is an opt-in diagnostic for the saved Linux
7.3.8 sources. It records:

- SMCCC version, conduit and TRNG discovery result when the platform device
  registration initcall runs;
- whether the `smccc_trng` platform device was registered;
- the SMCCC hwrng allocation and registration return values;
- hwrng core readiness;
- for the `prng_seeder` task only, the selected provider, read stage, bytes
  copied and errno.

It never logs random bytes, changes provider quality, changes selection, retries
with another provider, substitutes software randomness or changes module order.
The provider name is reduced to `smccc_trng`, `qcom_hwrng` or `other`.

The patch applies with zero fuzz and reverses cleanly against the three pinned
Linux 7.3.8 files. Run the offline checks from the repository root:

```sh
python3 -I -B tests/tulip-entropy/test_startup.py
```

The normal boot diagnostic must remain opt-in. A useful capture should contain
the `TULIP_RNG smccc=` line before module loading, `smccc_register=` if the
firmware path was discovered, `core=ready`, and a final `selected=` line from
the seeder read. Interpret them as follows:

| Evidence | Meaning |
| --- | --- |
| `trng=0` and no platform line | Firmware SMCCC TRNG discovery failed or was unsupported |
| `trng=1`, platform line absent | Platform-device registration failed or its log is missing |
| register nonzero | Provider registration failed |
| core ready, selected `none`, `err=-19` | No current provider at the seeder read |
| selected `smccc_trng`, `err=-5` | Firmware provider was selected but its read failed |
| `empty=smccc_trng`, no final read line | Provider returned zero; blocking hwrng core may be retrying `NO_ENTROPY` |
| selected provider, copied bytes positive | Initial hwrng read succeeded |
| no `selected=` line | Seeder did not reach `/dev/hw_random` or log delivery is incomplete |

The diagnostic should be placed in the same kernel image and module set as the
seeder run. Compare timestamps with module load messages. A provider selected
after the seeder has already parked does not repair that boot.

## Evidence limits

The saved module objects and source references establish the control flow and
the module dependency order. They do not establish the target firmware's
SMCCC TRNG version, its returned random data, the live provider selection or
the seeder's exact read errno on hardware. Preserve genuine entropy and keep
the existing `qcom,prng-ee` compatible until a target diagnostic proves a
different provider path.
