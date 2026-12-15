#!/usr/bin/env bash
# Run inside the full_link step after make vmlinux, before the final ELF checks.
set -euo pipefail
export LC_ALL=C
die() { echo "Tulip modules: $*" >&2; exit 1; }
[[ ${FULL_LINK:-} == true && ${ARCH:-} == arm64 && ${LLVM:-} == 1 ]] ||
    die 'expected FULL_LINK=true ARCH=arm64 LLVM=1 in the Neutron step'
kernel=$(cd "${1:-.}" && pwd -P)
root=$(cd "$kernel/.." && pwd -P)
device="$root/android/device/generic/sdm660/tulip"
scripts="$root/scripts"
cd "$kernel"
[[ -s vmlinux && -s .config ]] || die 'expected an already linked gated kernel'
[[ ! -e arch/arm64/boot/Image.gz ]] || die 'unexpected pre-existing Image.gz'
for tool in make depmod modinfo modprobe python3 zstd tar sha256sum; do
    command -v "$tool" >/dev/null || die "missing $tool"
done

# Preserve the reviewed Android selection even if lists and init change together.
(
    cd "$device"
    sha256sum -c - <<'EOF'
be147e588b80200a9d25199da374425bc6f6730053640850bace5d0cedb5e012  modules.all
a5c6c4b6bb7705af6e77d9c82add45102ec1441b8d785d74ecd1339cd44334ca  modules.early
EOF
)
bash "$scripts/check-tulip-storage.sh" .config
for option in ARM64 CC_IS_CLANG SECURITY_SELINUX DM_CRYPT DM_VERITY DM_VERITY_FEC \
              CPUSETS_V1 USERFAULTFD QRTR QRTR_SMD QCOM_SCM QCOM_QSEECOM COMPAT \
              TULIP_QSEECOM DMA_SHARED_BUFFER MODULES MODULE_UNLOAD MODVERSIONS \
              MODULE_SIG MODULE_SIG_ALL MODULE_COMPRESS_ZSTD MODULE_DECOMPRESS SMP PREEMPT; do
    grep -Fxq "CONFIG_$option=y" .config || die "required CONFIG_$option=y"
done

work=$(mktemp -d "${RUNNER_TEMP:?expected runner temp directory}/tulip-gated.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
cp .config "$work/gated.config"
release=$(make -s kernelrelease)
[[ $release =~ ^[0-9]+\.[0-9]+[a-zA-Z0-9._+-]*$ ]] || die 'invalid kernelrelease'
make -j"$(nproc)" Image.gz modules
[[ -s arch/arm64/boot/Image.gz && -s Module.symvers && -s modules.order ]] || die 'missing build output'
make INSTALL_MOD_PATH="$work/install" modules_install
cmp "$work/gated.config" .config || die 'configuration changed during module build'
[[ $(make -s kernelrelease) == "$release" ]] || die 'kernelrelease changed during build'
dir="$work/install/lib/modules/$release"
[[ -d $dir/kernel && -s $dir/modules.builtin && -s $dir/modules.builtin.modinfo ]] ||
    die "missing installed modules or built-in metadata for $release"
rm -f -- "$dir/build" "$dir/source"
depmod -b "$work/install" "$release"
[[ -s $dir/modules.dep ]] || die 'missing installed dependency index'
tar -C "$work/install" -cf "$work/modules.tar" lib/modules
cp arch/arm64/boot/Image.gz "$work/Image.gz"
(cd "$work" && sha256sum Image.gz modules.tar > SHA256SUMS)
cat "$work/SHA256SUMS"
sha256sum .config Module.symvers
python3 -I -B "$scripts/check-tulip-modules.py" "$work/modules.tar"
stage="$scripts/stage-tulip-early-modules.py"
python3 -I -B "$stage" "$work" "$work/early"
python3 -I -B "$root/tests/tulip-entropy/test_startup.py" --modules-dep "$work/early/lib/modules/$release/modules.dep"
python3 -I -B "$stage" "$work" "$work/vendor" --qemu-vendor

# Check the same decompressed bytes Android packaging uses. kmod only reads files.
python3 -I -B - "$work" "$device" "$release" <<'PY'
import gzip
from pathlib import Path
import subprocess
import sys

work, device = map(Path, sys.argv[1:3])
release = sys.argv[3]
names = (device / 'modules.all').read_text().split()
early = (device / 'modules.early').read_text().split()
vendor_dir = work / 'vendor/lib/modules' / release
early_dir = work / 'early/lib/modules' / release

def require(ok, detail):
    if not ok:
        raise SystemExit('Tulip modules: ' + detail)

for directory, selected in ((vendor_dir, names), (early_dir, early)):
    require({p.stem for p in directory.glob('*.ko')} == set(selected), f'unexpected payload in {directory}')
    require((directory / 'modules.load').read_text().splitlines() == [n + '.ko' for n in early],
            'early load order changed')
exports = {}
for line in Path('Module.symvers').read_text().splitlines():
    crc, symbol, *_ = line.split()
    exports[symbol] = int(crc, 16)
require('module_layout' in exports, 'missing module_layout CRC')
magic = f'{release} SMP preempt mod_unload modversions aarch64'
with gzip.open(work / 'Image.gz') as image:
    data = image.read()
    require(any((magic + suffix).encode() in data for suffix in ('\0', ' \0')),
            'kernel image lacks expected vermagic ' + magic)
    del data
imports = 0
for name in names:
    path = vendor_dir / (name + '.ko')
    data = path.read_bytes()
    require(data[:6] == b'\x7fELF\x02\x01' and data[16:20] == b'\x01\x00\xb7\x00',
            f'{name} is not an AArch64 ELF relocatable')
    require(data.endswith(b'~Module signature appended~\n'), f'{name} missing signature trailer')
    if name in early:
        require(data == (early_dir / path.name).read_bytes(), f'{name} differs in early staging')
    actual = subprocess.check_output(['modinfo', '-F', 'vermagic', path], text=True).strip()
    require(actual == magic, f'{name} vermagic mismatch {actual!r}')
    versions = subprocess.check_output(['modprobe', '--show-modversions', path], text=True)
    seen = set()
    for line in versions.splitlines():
        crc, symbol = line.split()
        require(exports.get(symbol) == int(crc, 16), f'{name} incompatible symbol {symbol}')
        seen.add(symbol)
    require('module_layout' in seen, f'{name} missing module_layout version')
    imports += len(seen)
print(f'Verified {len(names)} Tulip modules, {len(early)} early, {imports} symbol versions')
print('Kernel and module vermagic:', magic)
PY
for module in qcom-rng novatek-nvt-ts; do
    modprobe -d "$work/early" -S "$release" --show-depends "$module"
done
echo "PASS Tulip gated module compatibility for $release"
