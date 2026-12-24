// SPDX-License-Identifier: GPL-2.0-only
/* Tulip diagnostic ramdisk only. Set up a kernel console, then exec AOSP as PID 1. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <unistd.h>

#define G "/mnt/usb_gadget/tulip_log"
#define ACM G "/functions/acm.usb0"
#define LINK G "/configs/c.1/acm.usb0"
#define UDC "a800000.usb"
#ifndef TULIP_KERNEL_ID
#define TULIP_KERNEL_ID "unmarked"
#endif

static int put(const char *path, const char *value)
{
    int fd = open(path, O_WRONLY | O_CLOEXEC);
    if (fd < 0)
        return -1;
    ssize_t result = write(fd, value, strlen(value));
    close(fd);
    return result == (ssize_t)strlen(value) ? 0 : -1;
}

static int contains(const char *path, const char *token)
{
    char buf[256];
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0)
        return 0;
    ssize_t n = read(fd, buf, sizeof(buf) - 1);
    close(fd);
    if (n <= 0)
        return 0;
    buf[n] = 0;
    return strstr(buf, token) != NULL;
}

static int setup(void)
{
    if (mkdir(G, 0755) ||
        put(G "/idVendor", "0x1d6b") || put(G "/idProduct", "0x0104") ||
        mkdir(G "/strings/0x409", 0755) ||
        put(G "/strings/0x409/manufacturer", "sdm660-port") ||
        put(G "/strings/0x409/product", "Tulip Android early log") ||
        put(G "/strings/0x409/serialnumber", "tulip-initlog") ||
        mkdir(G "/configs/c.1", 0755) || mkdir(ACM, 0755) ||
        put(ACM "/console", "1") || symlink(ACM, LINK))
        return -1;

    /* The previous Tulip serial capture identified this controller. */
    for (int i = 0; i < 100; ++i) {
        if (!put(G "/UDC", UDC))
            return 0;
        usleep(100000);
    }
    return -1;
}

static void note(const char *msg)
{
    if (put("/dev/kmsg", msg))
        put("/dev/console", msg);
}

#ifdef TULIP_QCOM
#include "storage.h"
#include "firmware.h"

static void inspect_firmware(const char *dir)
{
    char path[96], line[192];
    int partition = 0;
    /* Only inspect eMMC partition labels before Android builds by-name links. */
    for (int p = 1; p <= 128; p++) {
        snprintf(path, sizeof(path), "/sys/block/mmcblk0/mmcblk0p%d/uevent", p);
        if (!contains(path, "\nPARTNAME=modem\n"))
            continue;
        if (partition) {
            note("<4>tulip-initlog: firmware-v1 duplicate modem labels, skipped\n");
            return;
        }
        partition = p;
    }
    if (!partition) {
        note("<4>tulip-initlog: firmware-v1 modem label unavailable\n");
        return;
    }
    struct tulip_firmware fw;
    snprintf(path, sizeof(path), "/dev/mmcblk0p%d", partition);
    int rc = tulip_probe_firmware(path, dir, &fw);
    snprintf(line, sizeof(line),
             "<5>tulip-initlog: firmware-v1 modem=p%d errno=%d keymaster=%d keymaster64=%d gatekeeper=%d cmnlib=%d cmnlib64=%d\n",
             partition, rc < 0 ? -rc : rc, fw.keymaster, fw.keymaster64,
             fw.gatekeeper, fw.cmnlib, fw.cmnlib64);
    note(line);
    if (rc < 0) {
        note("<3>tulip-initlog: firmware guard failed, halted before Android init\n");
        for (;;)
            pause();
    }
}

static void inspect_storage(void)
{
    static const struct {
        const char *path, *uevent, *label, *name;
        unsigned features;
    } disks[] = {
        { "/dev/mmcblk0p64", "/sys/block/mmcblk0/mmcblk0p64/uevent",
          "PARTNAME=userdata\n", "userdata", 0x1499 },
        { "/dev/mmcblk0p60", "/sys/block/mmcblk0/mmcblk0p60/uevent",
          "PARTNAME=cache\n", "cache", 0x0499 },
        { "/dev/mmcblk0p53", "/sys/block/mmcblk0/mmcblk0p53/uevent",
          "PARTNAME=persist\n", "persist", 0 },
    };
    const char *dir = "/tulip-probe";
    char line[192];
    if (mkdir(dir, 0700)) {
        note("<4>tulip-initlog: storage probes unavailable\n");
        return;
    }
    for (size_t i = 0; i < sizeof(disks) / sizeof(disks[0]); ++i) {
        struct tulip_probe r = {0};
        int error = ENODEV;
        if (contains(disks[i].uevent, disks[i].label))
            error = tulip_probe_ro(disks[i].path, dir, disks[i].features, &r);
        if (disks[i].features) {
            snprintf(line, sizeof(line),
                     "<5>tulip-initlog: %s F2FS features=0x%04x copies_equal=%d saved_errors=%d\n",
                     disks[i].name, r.features, r.matching, r.errors);
            note(line);
        }
        snprintf(line, sizeof(line), "<5>tulip-initlog: %s read-only probe=%s errno=%d\n",
                 disks[i].name, !r.attempted ? "skipped" : error ? "failed" : "mounted",
                 error < 0 ? -error : error);
        note(line);
        if (error < 0) {
            note("<3>tulip-initlog: storage probe guard failed, halted before Android init\n");
            for (;;)
                pause();
        }
    }
    inspect_firmware(dir);
    rmdir(dir);
}

/* Verify the actual kernel path that ueventd uses for block label lookup.
 * A /dev symlink can satisfy init.target.rc but cannot supply those labels. */
static int vendor_controller(void)
{
    char path[256];
    const char prefix[] = "../devices/platform/soc/c0c4000.sdhci/mmc_host/mmc0/";
    ssize_t n = readlink("/sys/block/mmcblk0", path, sizeof(path));
    return n >= (ssize_t)sizeof(prefix) && n < (ssize_t)sizeof(path) &&
           !memcmp(path, prefix, sizeof(prefix) - 1);
}

/* Report only the GPT name of the partition requested by qseecomd. */
static void report_partition(void)
{
    char buf[512], line[128];
    int fd = open("/sys/block/mmcblk0/mmcblk0p5/uevent", O_RDONLY | O_CLOEXEC);
    if (fd < 0)
        return;
    ssize_t n = read(fd, buf, sizeof(buf) - 1);
    close(fd);
    if (n <= 0)
        return;
    buf[n] = 0;
    for (char *field = strtok(buf, "\n"); field; field = strtok(NULL, "\n")) {
        if (strncmp(field, "PARTNAME=", 9))
            continue;
        const char *name = field + 9;
        size_t len = strspn(name, "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.");
        if (len && len <= 36 && !name[len]) {
            snprintf(line, sizeof(line), "<5>tulip-initlog: mmcblk0p5 partition %.*s\n",
                     (int)len, name);
            note(line);
        }
        return;
    }
}

/* The vendor fstab may request repairs. Set the MMC driver's in-memory
 * disk flag before exposing the partitions to Android's mount_all. */
static void protect_storage(void)
{
    if (!vendor_controller()) {
        note("<3>tulip-initlog: wrong eMMC controller path, halted before Android init\n");
        for (;;)
            pause();
    }
    note("<5>tulip-initlog: native eMMC path verified soc/c0c4000.sdhci\n");
    if (!contains("/sys/block/mmcblk0/device/type", "MMC\n") ||
        !contains("/sys/block/mmcblk0/mmcblk0p61/uevent", "PARTNAME=system\n") ||
        !contains("/sys/block/mmcblk0/mmcblk0p64/uevent", "PARTNAME=userdata\n") ||
        put("/sys/block/mmcblk0/force_ro", "1") ||
        !contains("/sys/block/mmcblk0/ro", "1\n") ||
        !contains("/sys/block/mmcblk0/mmcblk0p5/ro", "1\n") ||
        !contains("/sys/block/mmcblk0/mmcblk0p53/ro", "1\n") ||
        !contains("/sys/block/mmcblk0/mmcblk0p60/ro", "1\n") ||
        !contains("/sys/block/mmcblk0/mmcblk0p64/ro", "1\n") ||
        !contains("/sys/block/mmcblk0/mmcblk0p61/ro", "1\n")) {
        note("<3>tulip-initlog: cannot verify read-only eMMC, halted before Android init\n");
        for (;;)
            pause();
    }
    note("<5>tulip-initlog: eMMC read-only verified, selecting Qualcomm vendor init\n");
    report_partition();
    inspect_storage();
    if (access("/dev/qseecom", F_OK))
        note("<4>tulip-initlog: /dev/qseecom absent before Android init\n");
    char line[160];
    snprintf(line, sizeof(line),
             "<5>tulip-initlog: pre-init devices qseecom=%d ion=%d dma_heap_system=%d tee0=%d\n",
             !access("/dev/qseecom", F_OK), !access("/dev/ion", F_OK),
             !access("/dev/dma_heap/system", F_OK), !access("/dev/tee0", F_OK));
    note(line);
}

#endif

#ifdef TULIP_TEST
#define main launcher
#endif
int main(int argc, char **argv)
{
    (void)argc;
    if (getpid() != 1)
        return 2;
    /* Restore the canonical executable before AOSP mounts or switches roots. */
    if (rename("/init.aosp", "/init")) {
        perror("restore /init");
        return 1;
    }
    int dev = !mount("devtmpfs", "/dev", "devtmpfs", MS_NOSUID, NULL);
    int sys = !mount("sysfs", "/sys", "sysfs", MS_NOSUID, NULL);
    int cfg = !mount("configfs", "/mnt", "configfs", MS_NOSUID, NULL);
    if (cfg && setup() == 0) {
        for (int i = 0; sys && i < 120; ++i) {
            if (contains("/sys/class/udc/" UDC "/state", "configured"))
                break;
            usleep(100000);
        }
        /* Make the handoff recognizable even if the host opens ACM late. */
        for (int i = 0; i < 8; ++i) {
            note("<5>tulip-initlog: USB serial ready, waiting for host\n");
            sleep(1);
        }
        if (sys && !contains("/sys/class/tty/console/active", "ttyGS0"))
            note("<3>tulip-initlog: ttyGS0 not in active consoles\n");
        if (sys && contains("/sys/class/android_usb/android0/state", "CONFIGURED\n"))
            note("<5>tulip-initlog: android_usb reports CONFIGURED\n");
        else
            note("<4>tulip-initlog: android_usb state missing or not configured\n");
    } else {
        note("<3>tulip-initlog: USB setup failed, continuing boot\n");
    }
    note("<5>tulip-initlog: kernel+dtb sha256 prefix " TULIP_KERNEL_ID "\n");
#ifdef TULIP_QCOM
    protect_storage();
#endif
    /* Configfs gadget objects persist until removed or the machine reboots. */
    if (cfg)
        umount2("/mnt", MNT_DETACH);
    if (sys)
        umount2("/sys", MNT_DETACH);
    note("<5>tulip-initlog: handing PID 1 to Android /init\n");
    if (dev)
        umount2("/dev", MNT_DETACH);
    argv[0] = "/init";
    execv(argv[0], argv);
    perror("exec Android /init");
    return 1;
}
