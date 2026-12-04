#!/usr/bin/env bash
# Exercise file handling and the QEMU verdict without mounting a device.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cat > "$work/snapshot.c" <<'EOF'
#define main diagnostic_init
#include "tests/minimal-initramfs/init.c"
#undef main
#include <assert.h>
#include <signal.h>
#include <sys/resource.h>

int main(int argc, char **argv)
{
	char first[40], second[40], failed[40];
	struct rlimit limit = { 2, 2 };

	assert(argc == 2);
	char backing[PATH_MAX];
	snprintf(backing, sizeof(backing), "%s/system", argv[1]);
	int fd = open(backing, O_CREAT | O_RDWR, 0600);
	assert(fd >= 0);
	assert(!strcmp(partition_signature(fd), "unrecognized or unreadable"));
	assert(pwrite(fd, "\x53\xef", 2, 1080) == 2);
	assert(!strcmp(partition_signature(fd), "ext-family"));
	assert(pwrite(fd, "\xe2\xe1\xf5\xe0", 4, 1024) == 4);
	assert(!strcmp(partition_signature(fd), "EROFS"));
	assert(pwrite(fd, "gDla", 4, 8192) == 4);
	assert(!strcmp(partition_signature(fd), "Android LP geometry"));
	close(fd);
	assert(save_snapshot(argv[1], "early", 5, first, sizeof(first)) == 0);
	assert(save_snapshot(argv[1], "late", 4, second, sizeof(second)) == 0);
	assert(strcmp(first, second));
	assert(signal(SIGXFSZ, SIG_IGN) != SIG_ERR);
	assert(setrlimit(RLIMIT_FSIZE, &limit) == 0);
	assert(save_snapshot(argv[1], "partial", 7, failed, sizeof(failed)) < 0);
	return 0;
}
EOF
cc -std=gnu11 -Wall -Wextra -Werror -I"$root" "$work/snapshot.c" -o "$work/snapshot"
mkdir "$work/card"
printf old > "$work/card/mainline-boot.log"
"$work/snapshot" "$work/card"
[[ "$(cat "$work/card/mainline-boot.log")" == old ]]
[[ "$(cat "$work/card/mainline-boot-0001.log")" == early ]]
[[ "$(cat "$work/card/mainline-boot-0002.log")" == late ]]
[[ ! -e "$work/card/mainline-boot-0003.log" ]]

cat > "$work/qemu-system-aarch64" <<'EOF'
#!/usr/bin/env bash
cat "$FIXTURE"
exit "$GUEST_STATUS"
EOF
chmod +x "$work/qemu-system-aarch64"
export PATH="$work:$PATH"
export FIXTURE="$root/docs/qemu-console-v12.log" GUEST_STATUS=0
judge() { bash "$root/tests/qemu/run-qemu.sh" kernel ramdisk "$work/console.log"; }
judge
GUEST_STATUS=124
if judge; then echo "accepted a timed-out guest" >&2; exit 1; fi
GUEST_STATUS=0
FIXTURE="$work/incomplete"
printf 'ANDROID-FEATURES: OK (0 failures)\n' > "$FIXTURE"
if judge; then echo "accepted an incomplete shutdown" >&2; exit 1; fi
echo 'PASS: SD snapshots and QEMU verdicts'
