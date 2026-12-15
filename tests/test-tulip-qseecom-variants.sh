#!/usr/bin/env bash
# Compile-only checks in a prepared, gated CI kernel tree. The generated
# sources have unique names and no entry in the kernel's build lists.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
kernel=$(cd "${1:?prepared kernel tree required}" && pwd)
experiments="$root/handoff/tulip-7.3.8/driver-5b/driver-5/sprint/rowan"
misc="$kernel/drivers/misc"
grep -Fx 'CONFIG_TULIP_QSEECOM=y' "$kernel/.config"
cmp "$root/compat/tulip/tulip-qseecom.c" "$misc/tulip-qseecom.c"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
mkdir compat scripts
cp -r "$root/compat/tulip" compat/
cp "$root/scripts/prepare-kernel.sh" scripts/
# The normal gated build already compiled the reviewed shared-client driver.
cmp compat/tulip/tulip-qseecom.c "$experiments/shared-refs/work/compat/tulip/tulip-qseecom.c"
test -s "$misc/tulip-qseecom.o"
git apply --whitespace=error-all "$experiments/cold/stage-after-shared-refs.patch"
for file in tulip-qseecom.c qseecom-image.h; do
    cmp "compat/tulip/$file" "$experiments/cold/work/compat/tulip/$file"
done
cp compat/tulip/tulip-qseecom.c tulip-cold.c
git apply --whitespace=error-all "$experiments/cold/cmnlib-after-stage.patch"
cp compat/tulip/tulip-qseecom.c tulip-cmnlib.c
cp "$experiments/cold/qseecom-cmnlib.h" .
cp compat/tulip/qseecom-{image,listener}.h .
cp "$experiments/listener/qseecom-listener-map.h" .
# Force code generation for the worker entry points, even though the driver
# keeps listener transport disabled. No worker is registered or executed.
cat > tulip-listener-check.c <<'EOF'
/* SPDX-License-Identifier: GPL-2.0-only */
#include "qseecom-listener-map.h"
#define CHECK_FN(fn) static typeof(fn) * const __used check_##fn = fn
CHECK_FN(tulip_map_prepare);
CHECK_FN(tulip_map_begin_register);
CHECK_FN(tulip_map_registered);
CHECK_FN(tulip_map_post);
CHECK_FN(tulip_map_take_reply);
CHECK_FN(tulip_map_complete);
CHECK_FN(tulip_map_stop);
CHECK_FN(tulip_map_deregistered);
EOF
objects=(drivers/misc/tulip-{cold,cmnlib,listener-check}.o)
for file in *.h *.c; do
    test ! -e "$misc/$file"
    cp "$file" "$misc/$file"
done
scm="$kernel/drivers/firmware/qcom"
test ! -e "$scm/tulip-scm-check.c"
test ! -e "$scm/tulip-scm-check.h"
cp "$root/tests/qemu/tulip-scm-check.h" "$scm/"
printf '%s\n' '/* SPDX-License-Identifier: GPL-2.0-only */' '#include <linux/elf.h>' '#include "qcom_scm.c"' '#include "tulip-scm-check.h"' > "$scm/tulip-scm-check.c"
objects+=(drivers/firmware/qcom/tulip-scm-check.o)
cd "$kernel"
for obj in "${objects[@]}"; do test ! -e "$obj"; done
make -k -j"$(nproc)" "${objects[@]}"
llvm-nm --defined-only -P drivers/firmware/qcom/tulip-scm-check.o > "$work/scm.symbols"
grep -E '^tulip_trial_submit t ' "$work/scm.symbols"
grep -E '^tulip_trial_cold t ' "$work/scm.symbols"
for obj in "${objects[@]}"; do
    llvm-readelf -h "$obj" > "$work/header"
    grep -E 'Machine:[[:space:]]+AArch64$' "$work/header"
    grep -E 'Type:[[:space:]]+REL\b' "$work/header"
done
sha256sum "${objects[@]}"
