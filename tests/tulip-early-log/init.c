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
    } else {
        note("<3>tulip-initlog: USB setup failed, continuing boot\n");
    }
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
