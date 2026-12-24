/* Runs on a synthetic system partition only after AOSP init switches root. */
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <unistd.h>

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
    dprintf(log, "<5>ANDROID FIRST STAGE HANDOFF %s\n", ok ? "PASS" : "FAIL");
    reboot(RB_POWER_OFF);
    return 1;
}
