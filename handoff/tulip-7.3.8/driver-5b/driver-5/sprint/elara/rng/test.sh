#!/bin/sh
set -eu
cd "$(dirname "$0")"
tmp=$(mktemp -d ./test.XXXXXXXX)
trap 'rm -rf "$tmp"' EXIT
export TMPDIR="$PWD/${tmp#./}"
set -- -std=c11 -O2 -Wall -Wextra -Werror -pedantic
cc "$@" rng.c -o "$tmp/snapshot"

# Inject EACCES so denial works even for a privileged test runner.
cat > "$tmp/deny.c" <<'EOF'
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <stdlib.h>
#include <sys/stat.h>
int __real_openat(int, const char *, int, ...);
int __wrap_openat(int fd, const char *name, int flags, ...)
{
    if (getenv("TEST_LINK_ONLY")) return __real_openat(fd, name, flags);
    errno = EACCES;
    return -1;
}
int __wrap_fstatat(int fd, const char *name, struct stat *st, int flags)
{
    (void)fd; (void)name; (void)st; (void)flags;
    errno = EACCES;
    return -1;
}
EOF
cc "$@" rng.c "$tmp/deny.c" -Wl,--wrap=openat,--wrap=fstatat -o "$tmp/denied"
unset TEST_LINK_ONLY

root=$tmp/tree
hw=$root/class/misc/hw_random
bus=$root/bus/platform/devices
list=$hw/rng_available
current=$hw/rng_current
count=0
check() {
    count=$((count + 1))
    printf 'availability=%s selection=%s smccc_platform=%s smccc_binding=%s\n' \
        "$1" "$2" "$3" "$4" > "$tmp/expected"
    if ! "$tmp/${5:-snapshot}" "$root" > "$tmp/out" 2> "$tmp/err" ||
       ! cmp -s "$tmp/expected" "$tmp/out" || [ -s "$tmp/err" ]; then
        echo "snapshot $count failed" >&2
        exit 1
    fi
}

check missing missing missing unknown
mkdir -p "$hw" "$bus/unrelated"
check missing missing absent none
check denied denied denied unknown denied

# Simulate pre-setup, failure, and late registration on one boot.
printf '\n' > "$list"
printf 'none\n' > "$current"
check none none absent none
mkdir "$root/device" "$root/driver"
ln -s ../../../device "$bus/smccc_trng.0"
check none none present unbound
ln -s ../driver "$root/device/driver"
check none none present bound
printf 'synthetic-a\tfixture=private \n' > "$list"
check listed none present bound
printf 'fixture=private\n' > "$current"
check listed selected present bound
TEST_LINK_ONLY=1 check listed selected present denied denied

printf 'synthetic\n' > "$current"
check listed inconsistent present bound
printf 'synthetic-a injected=value\n' > "$current"
check listed inconsistent present bound
: > "$current"
check listed empty present bound
rm "$current"
check listed missing present bound
printf 'synthetic-a\n' > "$current"
rm "$list"
check missing selected present bound
: > "$list"
check none inconsistent present bound
printf 'none synthetic-a\n' > "$list"
check inconsistent inconsistent present bound
printf '%04096d' 0 > "$list"
check error selected present bound
printf 'fake\000extra' > "$current"
check error error present bound

printf 'none\n' > "$list"
printf 'none\n' > "$current"
mkdir "$bus/smccc_trng"
check none none present mixed
rmdir "$bus/smccc_trng" "$root/driver"
check none none present inconsistent

rc=0
"$tmp/snapshot" > "$tmp/out" 2> "$tmp/err" || rc=$?
[ "$rc" = 2 ] && [ ! -s "$tmp/out" ] && [ ! -s "$tmp/err" ] || exit 1
echo "PASS $count synthetic snapshots and missing-argument check"
