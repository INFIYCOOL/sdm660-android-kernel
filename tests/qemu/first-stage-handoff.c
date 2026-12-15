/* Runs on a synthetic system partition only after AOSP init switches root. */
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <unistd.h>

#ifdef TULIP_FIVE
static int verify_five(int log)
{
    static const char *const paths[] = {"/", "/system_ext", "/product", "/vendor", "/odm", "/metadata"};
    struct stat devices[6];
    struct statvfs fs;
    char marker[64];

    for (int i = 0; i < 6; ++i) {
        const char *name = i ? paths[i] + 1 : "system";
        snprintf(marker, sizeof(marker), "%s/qemu-%s-marker", i ? paths[i] : "", name);
        if (stat(paths[i], &devices[i]) || statvfs(paths[i], &fs) || access(marker, R_OK) ||
            !!(fs.f_flag & ST_RDONLY) != (i < 5))
            return 0;
        for (int j = 0; j < i; ++j)
            if (devices[i].st_dev == devices[j].st_dev)
                return 0;
        dprintf(log, "<5>Verified distinct %s mount %s\n", name, i < 5 ? "ro" : "rw");
    }
    int fd = open("/metadata/qemu-after-switch", O_RDWR | O_CREAT | O_EXCL, 0600);
    char byte;
    return fd >= 0 && write(fd, "x", 1) == 1 && pread(fd, &byte, 1, 0) == 1 &&
           byte == 'x' && close(fd) == 0;
}
#endif

int main(int argc, char **argv)
{
    struct stat root, vendor;
    struct statvfs root_fs, vendor_fs;
    int log = open("/dev/kmsg", O_WRONLY);
    int ok = getpid() == 1 && argc == 2 && !strcmp(argv[1], "selinux_setup") &&
             stat("/", &root) == 0 && stat("/vendor", &vendor) == 0 &&
             root.st_dev != vendor.st_dev && access("/vendor/qemu-vendor-marker", R_OK) == 0 &&
             statvfs("/", &root_fs) == 0 && (root_fs.f_flag & ST_RDONLY) &&
             statvfs("/vendor", &vendor_fs) == 0 && (vendor_fs.f_flag & ST_RDONLY);
#ifdef TULIP_FIVE
    ok = ok && verify_five(log);
    dprintf(log, "<5>ANDROID FIVE VOLUME HANDOFF %s\n", ok ? "PASS" : "FAIL");
#endif
    dprintf(log, "<5>ANDROID FIRST STAGE HANDOFF %s\n", ok ? "PASS" : "FAIL");
    reboot(RB_POWER_OFF);
    return 1;
}
