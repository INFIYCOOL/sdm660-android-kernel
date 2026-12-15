# Tulip entropy startup diagnostic

This directory contains an opt-in patch against pinned Linux 7.3.8 sources
and an offline structural check. The patch reports SMCCC firmware discovery,
platform creation, provider registration, hwrng core readiness, and the
provider and result used by a `prng_seeder` read. It does not log random bytes
or change provider policy.

Run from the repository root:

```sh
python3 -I -B tests/tulip-entropy/test_startup.py
```

The offline test uses GNU patch to apply and reverse each change on the source
excerpts in `reference/`. Both Neutron and gated CI also pass `--modules-dep`
with the `modules.dep` generated for the staged first-stage modules. The test
requires one entry each for the core and its two providers and checks their
dependency lists exactly. The hashes below identify the full upstream files.

`startup.patch` was applied and reversed with zero fuzz against the pinned
reference files. It has not been applied to a kernel tree or compiled. Keep it
out of normal builds; use only in an explicitly authorized diagnostic image.
See [the investigation](../../docs/TULIP_ENTROPY.md) for source findings and
the interpretation of each marker.

Pinned source SHA-256:

| Linux source | SHA-256 |
| --- | --- |
| `drivers/firmware/smccc/smccc.c` | `36fc831335186bf40d5e482dddf0dd019400711e8098efba3fe6db266c8d2135` |
| `drivers/char/hw_random/arm_smccc_trng.c` | `6c625dafaec2cc475c3586881c16a821d1d0fac5d5fa5c7dbc35b60a790b20f5` |
| `drivers/char/hw_random/core.c` | `9bc0b0c68a9ec6d43b7002b767807931999d0baa24bee4efd7d74c60d35f5a05` |
