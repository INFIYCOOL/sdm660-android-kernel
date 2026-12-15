#!/usr/bin/env python3
"""Offline checks for the opt-in entropy startup diagnostic."""
import argparse
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
PATCH = Path(__file__).with_name("startup.patch")
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--modules-dep', type=Path, help='staged Android modules.dep')
args = parser.parse_args()

with tempfile.TemporaryDirectory() as directory:
    originals = {}
    for name in ('firmware/smccc/smccc.c', 'char/hw_random/arm_smccc_trng.c',
                 'char/hw_random/core.c'):
        source = Path(directory) / 'drivers' / name
        source.parent.mkdir(parents=True, exist_ok=True)
        originals[source] = (PATCH.parent / 'reference' / (source.name + '.in')).read_bytes()
        source.write_bytes(originals[source])
    for direction in ('--forward', '--reverse'):
        subprocess.run(['patch', '--batch', '--silent', '--fuzz=0', direction, '-p1',
                        '-i', PATCH], cwd=directory, check=True)
        for source, original in originals.items():
            assert (source.read_bytes() == original) == (direction == '--reverse'), source
print('PASS entropy patch forward/reverse replay on pinned excerpts')

patch = PATCH.read_text()
assert patch.count("TULIP_RNG smccc=") == 1
assert patch.count("TULIP_RNG platform=smccc_trng") == 1
assert patch.count("TULIP_RNG smccc_register=") == 1
assert patch.count("TULIP_RNG core=ready") == 1
assert patch.count("TULIP_RNG selected=") == 1
added = '\n'.join(line for line in patch.splitlines() if line.startswith('+'))
for forbidden in ('rng_buffer', 'buffer[', 'print_hex_dump', '%p', 'random bytes'):
    assert forbidden not in added, forbidden
assert "prng_seeder" in patch
assert "!strcmp(rng->name, \"smccc_trng\")" in patch
assert "!strcmp(rng->name, \"qcom_hwrng\")" in patch
assert "err=%d" in patch

early = (ROOT / "android/device/generic/sdm660/tulip/modules.early").read_text().split()
assert early[:3] == ["rng-core", "arm_smccc_trng", "qcom-rng"]

if args.modules_dep:
    rows = [line.split() for line in args.modules_dep.read_text().splitlines() if line.strip()]
    for name in early[:3]:
        key = name + '.ko:'
        expected = [] if name == 'rng-core' else ['rng-core.ko']
        if [row[1:] for row in rows if row[0] == key] != [expected]:
            raise SystemExit(f'Missing, duplicate or unexpected dependencies for {name}')
    print('PASS staged entropy module dependencies')

config = (ROOT / "configs/sdm660_android_defconfig").read_text()
assert "CONFIG_HW_RANDOM_QCOM=m" in config
assert "CONFIG_HW_RANDOM_ARM_SMCCC_TRNG=m" in config

assert "TULIP_RNG selected=%s step=%s copied=%zd err=%d" in patch
assert "TULIP_RNG empty=%s" in patch
print('PASS entropy diagnostic markers, logging checks and provider order')
