// SPDX-License-Identifier: GPL-2.0-only
/* Link-time doubles, never access USB, mount filesystems or exec a real init. */
#define _GNU_SOURCE
#include <assert.h>
#include <fcntl.h>
#include <setjmp.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <unistd.h>

extern int launcher(int argc, char **argv);
static jmp_buf done;
static int mode, mounts, attempts, waits, ready, restored;
static int identified, configured;
static const char *opened;

#ifdef TULIP_QCOM
int link_controller(int dev);
static int protected_disk, workers;
int __wrap_access(const char *path, int flag) {
    assert(!strcmp(path, "/dev/qseecom") && flag == F_OK);
    return -1;
}
pid_t __wrap_fork(void) {
    assert(protected_disk && mounts == 0);
    workers++;
    return 1;
}
int __wrap_pause(void) {
    assert(mode >= 4 && workers == 0);
    longjmp(done, 2);
}
#endif

pid_t __wrap_getpid(void) { return 1; }
int __wrap_open(const char *path, int flags, ...) {
    (void)flags;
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
    assert(!strncmp(dir, "/mnt/usb_gadget/", 16) && flags == 0755);
    return 0;
}
int __wrap_symlink(const char *from, const char *to) {
    assert(strstr(from, "/functions/acm.usb0") && strstr(to, "/configs/c.1/acm.usb0"));
    return 0;
}
int __wrap_mount(const char *src, const char *target, const char *type, unsigned long flags, const void *data) {
    (void)src; (void)target; (void)flags; (void)data;
    if (mode == 2 && !strcmp(type, "configfs"))
        return -1;
    mounts++;
    return 0;
}
int __wrap_umount2(const char *path, int flags) {
    (void)path;
    assert(flags == MNT_DETACH && mounts > 0);
    mounts--;
    return 0;
}
ssize_t __wrap_write(int fd, const void *data, size_t size) {
    assert(fd == 100);
#ifdef TULIP_QCOM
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
    if (strstr(opened, "/ro")) {
        assert(protected_disk);
        value = (mode == 6 && strstr(opened, "mmcblk0p61")) ? "0\n" : "1\n";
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
    cases = 8;
    assert(argc == 2 && chdir(args[1]) == 0);
    assert(link_controller(AT_FDCWD) == 1);
    assert(symlinkat("/dev/block/mmcblk0p61", AT_FDCWD,
                     "block/platform/soc@0/c0c4000.mmc/by-name/system") == 0);
    assert(link_controller(AT_FDCWD) == 0);
    assert(link_controller(AT_FDCWD) == 0);
    assert(unlink("block/platform/soc/c0c4000.sdhci") == 0);
    assert(symlinkat("other", AT_FDCWD, "block/platform/soc/c0c4000.sdhci") == 0);
    assert(link_controller(AT_FDCWD) == -1);
#else
    (void)argc;
    (void)args;
#endif
    for (mode = 0; mode < cases; ++mode) {
        char *argv[] = { "/init", "test", NULL };
        mounts = attempts = waits = ready = restored = 0;
        identified = configured = 0;
#ifdef TULIP_QCOM
        protected_disk = workers = 0;
#endif
        switch (setjmp(done)) {
        case 0:
            launcher(2, argv);
            return 1;
        case 2:
            assert(mode >= 4);
            continue;
        }
#ifdef TULIP_QCOM
        assert(mode < 4 && workers == 1 && protected_disk == 1);
#endif
        assert(waits <= 300);
        assert(identified == 1 && configured == (mode == 0));
        assert(ready == ((mode == 0 || mode == 3) ? 8 : 0));
        assert(attempts == (mode == 1 ? 100 : mode == 2 ? 0 : 3));
    }
    puts("PASS Android handoff after delayed UDC, absent UDC, configfs failure and no host");
#ifdef TULIP_QCOM
    puts("PASS controller alias, storage identity, read-only write failure and readback mismatch");
#endif
    return 0;
}
