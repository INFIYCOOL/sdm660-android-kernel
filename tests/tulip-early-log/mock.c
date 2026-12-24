// SPDX-License-Identifier: GPL-2.0-only
/* Link-time doubles, never access USB, mount filesystems or exec a real init. */
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <linux/fs.h>
#include <stdarg.h>
#include <fcntl.h>
#include <setjmp.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <unistd.h>

extern int launcher(int argc, char **argv);
static jmp_buf done;
static int mode, mounts, attempts, waits, ready, restored;
static int identified, configured;
static const char *opened;

#ifdef TULIP_QCOM
static int protected_disk, reported, probes, cleanups, logged, saved;
static int modem, firmware_log;
int __wrap_openat(int dir, const char *path, int flags, ...) {
    assert(modem && dir == 100 && !strcmp(path, "image"));
    assert(flags == (O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW));
    return 100;
}
int __wrap_fstatat(int dir, const char *name, struct stat *st, int flags) {
    assert(modem && dir == 100 && flags == AT_SYMLINK_NOFOLLOW);
    if (!strcmp(name, "keymaster64.mdt")) {
        st->st_mode = S_IFREG;
        st->st_size = 1;
        return 0;
    }
    errno = ENOENT;
    return -1;
}
int __wrap_access(const char *path, int flag) {
    assert(protected_disk && flag == F_OK);
    assert(!strcmp(path, "/dev/qseecom") || !strcmp(path, "/dev/ion") ||
           !strcmp(path, "/dev/dma_heap/system") || !strcmp(path, "/dev/tee0"));
    return -1;
}
int __wrap_ioctl(int fd, unsigned long request, ...) {
    assert(fd == 100 && request == BLKROGET && protected_disk);
    va_list ap;
    va_start(ap, request);
    *va_arg(ap, int *) = mode != 15 && !(mode == 23 && !strcmp(opened, "/dev/mmcblk0p2"));
    va_end(ap);
    return 0;
}
ssize_t __wrap_pread(int fd, void *buf, size_t n, off_t offset) {
    assert(protected_disk && fd == 100 && n == 3072 && (offset == 1024 || offset == 5120));
    assert(strstr(opened, "p64") || strstr(opened, "p60"));
    unsigned char *p = memset(buf, 0, n);
    memcpy(p, "\x10\x20\xf5\xf2", 4);
    p[2180] = 0x99;
    p[2181] = strstr(opened, "p64") ? 0x14 : 0x04;
    p[2794] = 4;
    if (mode == 17 && offset == 5120)
        p[2180] ^= 1;
    return mode == 18 ? 0 : (ssize_t)n;
}
int __wrap_rmdir(const char *dir) {
    assert(!strcmp(dir, "/tulip-probe"));
    cleanups++;
    return 0;
}
ssize_t __wrap_readlink(const char *path, char *buf, size_t size) {
    assert(!strcmp(path, "/sys/block/mmcblk0"));
    const char *target = mode == 8 ? "../devices/platform/soc@0/c0c4000.mmc/mmc_host/mmc0/" :
            "../devices/platform/soc/c0c4000.sdhci/mmc_host/mmc0/mmc0:0001/block/mmcblk0";
    assert(strlen(target) < size);
    memcpy(buf, target, strlen(target));
    return mode == 9 ? -1 : (ssize_t)strlen(target);
}
int __wrap_pause(void) {
    assert((mode >= 4 && mode <= 14 && !reported) ||
           (mode == 15 && !probes && reported) || (mode == 16 && probes == 1 && reported) ||
           (mode == 23 && !modem && firmware_log) || (mode == 24 && modem && firmware_log));
    longjmp(done, 2);
}
#endif

pid_t __wrap_getpid(void) { return 1; }
int __wrap_open(const char *path, int flags, ...) {
    (void)flags;
#ifdef TULIP_QCOM
    if (!strncmp(path, "/dev/mmcblk", 11))
        assert(protected_disk && flags == (O_RDONLY | O_CLOEXEC | O_NOFOLLOW));
#endif
    opened = path;
    return 100;
}
int __wrap_close(int fd) { assert(fd == 100); return 0; }
int __wrap_rename(const char *from, const char *to) {
    assert(!strcmp(from, "/init.aosp") && !strcmp(to, "/init"));
    restored++;
    return 0;
}
int __wrap_mkdir(const char *dir, mode_t flags) {
#ifdef TULIP_QCOM
    if (!strcmp(dir, "/tulip-probe")) {
        assert(protected_disk && flags == 0700);
        return 0;
    }
#endif
    assert(!strncmp(dir, "/mnt/usb_gadget/", 16) && flags == 0755);
    return 0;
}
int __wrap_symlink(const char *from, const char *to) {
    assert(strstr(from, "/functions/acm.usb0") && strstr(to, "/configs/c.1/acm.usb0"));
    return 0;
}
int __wrap_mount(const char *src, const char *target, const char *type, unsigned long flags, const void *data) {
    (void)src; (void)target; (void)flags; (void)data;
#ifdef TULIP_QCOM
    if (!strcmp(target, "/tulip-probe")) {
        assert(protected_disk && flags == (MS_RDONLY | MS_NOATIME | MS_NODEV | MS_NOSUID | MS_NOEXEC));
        if (!strcmp(src, "/dev/mmcblk0p2")) {
            assert(!strcmp(type, "vfat") && strstr(data, "uid=1000,gid=1000"));
            modem++;
        } else if (!strcmp(src, "/dev/mmcblk0p53"))
            assert(!strcmp(type, "ext4") && !strcmp(data, "noload"));
        else
            assert(!strcmp(type, "f2fs") && !strcmp(data, "norecovery"));
        if (!modem)
            probes++;
        if (mode == 19) {
            errno = EINVAL;
            return -1;
        }
    }
#endif
    if (mode == 2 && !strcmp(type, "configfs"))
        return -1;
    mounts++;
    return 0;
}
int __wrap_umount2(const char *path, int flags) {
    (void)path;
#ifdef TULIP_QCOM
    if (!strcmp(path, "/tulip-probe")) {
        assert(flags == 0 && mounts > 0);
        if (mode == 16 || (mode == 24 && modem)) {
            errno = EBUSY;
            return -1;
        }
        mounts--;
        return 0;
    }
#endif
    assert(flags == MNT_DETACH && mounts > 0);
    mounts--;
    return 0;
}
ssize_t __wrap_write(int fd, const void *data, size_t size) {
    assert(fd == 100);
#ifdef TULIP_QCOM
    if (strstr(data, "mmcblk0p5 partition fixture")) {
        assert(protected_disk);
        reported++;
    }
    if (strstr(data, "read-only probe="))
        logged++;
    if (strstr(data, "firmware-v1")) {
        firmware_log++;
        if (mode == 21)
            assert(strstr(data, "errno=0 keymaster=0 keymaster64=1 gatekeeper=0"));
        if (mode == 22)
            assert(strstr(data, "duplicate modem"));
    }
    if (strstr(data, "saved_errors=1"))
        saved++;
    if (!strcmp(opened, "/sys/block/mmcblk0/force_ro")) {
        assert(size == 1 && !memcmp(data, "1", size));
        if (mode == 5)
            return -1;
        protected_disk++;
    }
#endif
    if (strstr(opened, "/UDC")) {
        assert(size == strlen("a800000.usb") && !memcmp(data, "a800000.usb", size));
        attempts++;
        if (mode == 1 || attempts < 3)
            return -1;
    }
    if (strstr(data, "waiting for host"))
        ready++;
    if (strstr(data, "kernel+dtb sha256 prefix "))
        identified++;
    if (strstr(data, "android_usb reports CONFIGURED"))
        configured++;
    return size;
}
ssize_t __wrap_read(int fd, void *buf, size_t size) {
    assert(fd == 100);
    const char *value = strstr(opened, "/state") ? (mode == 3 ? "idle" : "configured") : "ttyGS0 tty0";
    if (strstr(opened, "android_usb"))
        value = mode == 3 ? "DISCONNECTED\n" : "CONFIGURED\n";
#ifdef TULIP_QCOM
    if (strstr(opened, "/device/type"))
        value = mode == 4 ? "SD\n" : "MMC\n";
    if (strstr(opened, "/uevent"))
        value = mode == 7 ? "PARTNAME=other\n" : "PARTNAME=system\n";
    if ((mode >= 21 && strstr(opened, "mmcblk0p2/uevent")) ||
        (mode == 22 && strstr(opened, "mmcblk0p3/uevent")))
        value = "MAJOR=179\nPARTNAME=modem\n";
    if (strstr(opened, "mmcblk0p64/uevent"))
        value = mode == 10 ? "PARTNAME=other\n" : "PARTNAME=userdata\n";
    if (strstr(opened, "mmcblk0p60/uevent"))
        value = mode == 20 ? "PARTNAME=other\n" : "PARTNAME=cache\n";
    if (strstr(opened, "mmcblk0p53/uevent"))
        value = "PARTNAME=persist\n";
    if (strstr(opened, "mmcblk0p5/uevent"))
        value = "MAJOR=179\nPARTNAME=fixture\nPARTUUID=not-for-log\n";
    if (strstr(opened, "/ro")) {
        assert(protected_disk);
        value = (mode == 6 && strstr(opened, "mmcblk0p61")) ? "0\n" : "1\n";
        if ((mode == 11 && strstr(opened, "p64/ro")) || (mode == 12 && strstr(opened, "p5/ro")) ||
            (mode == 13 && strstr(opened, "p53/ro")) || (mode == 14 && strstr(opened, "p60/ro")))
            value = "0\n";
    }
#endif
    assert(strlen(value) < size);
    memcpy(buf, value, strlen(value));
    return strlen(value);
}
unsigned int __wrap_sleep(unsigned int seconds) { waits += seconds * 10; return 0; }
int __wrap_usleep(useconds_t usec) { assert(usec == 100000); waits++; return 0; }
int __wrap_execv(const char *path, char *const argv[]) {
    assert(!strcmp(path, "/init") && !strcmp(argv[0], "/init") && !strcmp(argv[1], "test"));
    assert(restored == 1 && mounts == 0);
    longjmp(done, 1);
}
int main(int argc, char **args) {
    int cases = 4;
#ifdef TULIP_QCOM
    cases = 25;
#endif
    (void)argc;
    (void)args;
    for (mode = 0; mode < cases; ++mode) {
        char *argv[] = { "/init", "test", NULL };
        mounts = attempts = waits = ready = restored = 0;
        identified = configured = 0;
#ifdef TULIP_QCOM
        protected_disk = reported = 0;
        probes = cleanups = logged = saved = 0;
        modem = firmware_log = 0;
#endif
        switch (setjmp(done)) {
        case 0:
            launcher(2, argv);
            return 1;
        case 2:
            assert((mode >= 4 && mode <= 16) || mode == 23 || mode == 24);
            continue;
        }
#ifdef TULIP_QCOM
        assert((mode < 4 || mode >= 17) && reported == 1 && protected_disk == 1);
        assert(logged == 3 && cleanups == 1);
        assert(firmware_log == 1 && modem == (mode == 21));
        assert(probes == ((mode == 17 || mode == 18) ? 1 : mode == 20 ? 2 : 3));
        assert(saved == (mode == 18 ? 0 : mode == 20 ? 1 : 2));
#endif
        assert(waits <= 300);
        assert(identified == 1 && configured == (mode == 0 || mode >= 17));
        assert(ready == ((mode == 0 || mode == 3 || mode >= 17) ? 8 : 0));
        assert(attempts == (mode == 1 ? 100 : mode == 2 ? 0 : 3));
    }
    puts("PASS Android handoff after delayed UDC, absent UDC, configfs failure and no host");
#ifdef TULIP_QCOM
    puts("PASS native controller, partition names, storage identity and read-only checks");
    puts("PASS read-only probes, short and inconsistent superblocks, mount and guard failures");
    puts("PASS firmware metadata, duplicate labels, read-only and unmount guards");
#endif
    return 0;
}
