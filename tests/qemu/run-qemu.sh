#!/usr/bin/env bash
# Boot a debug-built kernel in QEMU with the feature-exercising init and judge the console log.
# usage: tests/qemu/run-qemu.sh <Image|Image.gz> <initramfs.cpio.gz> [log_file]
# Fails (non-zero) on any kernel BUG/WARNING/lockdep/KASAN/UBSAN/sleep-in-atomic message or if the init did not report OK.
set -euo pipefail
kernel="${1:?kernel image}"; initrd="${2:?initramfs}"; log="${3:-qemu-console.log}"
qemu_status=0
timeout 300 qemu-system-aarch64 -M virt -cpu max -smp 2 -m 2G -nographic -no-reboot \
  -kernel "$kernel" -initrd "$initrd" \
  -append "console=ttyAMA0 earlycon=pl011,0x9000000 panic=-1 loglevel=7 rdinit=/init" > "$log" 2>&1 || qemu_status=$?
echo "console log: $log ($(wc -l < "$log") lines)"
if [ ! -s "$log" ]; then
  echo "no console output at all: check CONFIG_SERIAL_AMBA_PL011_CONSOLE in the debug fragment" >&2
  exit 1
fi
# kmemleak's own "detector initialized" line is informational; real reports say "unreferenced object" or "BUG: memory leak".
patterns='BUG:|WARNING:|Oops|Kernel panic|possible (circular|recursive) locking|inconsistent lock state|scheduling while atomic|sleeping function called from invalid context|KASAN:|UBSAN:|use-after-free|unreferenced object|BUG: memory leak'
bad=0
if (( qemu_status != 0 )); then
  echo "QEMU exited with status $qemu_status" >&2; bad=1
fi
if grep -a -E "$patterns" "$log" > "$log.problems"; then
  echo "== kernel problems found =="; head -40 "$log.problems"; bad=1
fi
if tr -d '\r' < "$log" | awk '
  /^ANDROID-FEATURES: OK \(0 failures\)$/ { ok=1 }
  /reboot: Power down$/ && ok { powered_down=1 }
  END { exit !powered_down }
'; then
  echo "guest passed and powered down"
else
  echo "guest did not pass and power down"; grep -a 'ANDROID-FEATURES\|FAIL' "$log" | head -20 || true; bad=1
fi
exit "$bad"
