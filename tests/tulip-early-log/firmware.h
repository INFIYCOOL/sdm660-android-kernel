/* SPDX-License-Identifier: GPL-2.0-only */
/* Metadata only. Neither execute nor read the contents of any firmware. */
#include <errno.h>
#include <fcntl.h>
#include <linux/fs.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <unistd.h>

#define TULIP_VFAT_OPTIONS "shortname=lower,uid=1000,gid=1000,dmask=227,fmask=337"

struct tulip_firmware {
    int keymaster, keymaster64, gatekeeper, cmnlib, cmnlib64;
};

/* Return 1 for a nonempty regular file, 0 for absence, -1 for an error. */
static int tulip_present(int dir, const char *name)
{
    struct stat st;
    if (fstatat(dir, name, &st, AT_SYMLINK_NOFOLLOW))
        return errno == ENOENT ? 0 : -1;
    return S_ISREG(st.st_mode) && st.st_size > 0 ? 1 : -1;
}

/* The caller checks the partition label. An unsafe block device or failed
 * cleanup returns a negative error and must stop the handoff to Android. */
static int tulip_probe_firmware(const char *device, const char *target,
                                struct tulip_firmware *result)
{
    const unsigned long flags = MS_RDONLY | MS_NOATIME | MS_NODEV | MS_NOSUID | MS_NOEXEC;
    int ro = 0, error = 0;
    int fd = open(device, O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
    *result = (struct tulip_firmware){-1, -1, -1, -1, -1};
    if (fd < 0)
        return errno;
    if (ioctl(fd, BLKROGET, &ro) || ro != 1)
        error = -EROFS;
    close(fd);
    if (error)
        return error;
    if (mount(device, target, "vfat", flags, TULIP_VFAT_OPTIONS))
        return errno;
    int root = open(target, O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
    if (root < 0) {
        error = errno;
    } else {
        int image = openat(root, "image", O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
        if (image < 0) {
            error = errno;
        } else {
            result->keymaster = tulip_present(image, "keymaster.mdt");
            result->keymaster64 = tulip_present(image, "keymaster64.mdt");
            result->gatekeeper = tulip_present(image, "gatekeeper.mdt");
            result->cmnlib = tulip_present(image, "cmnlib.mdt");
            result->cmnlib64 = tulip_present(image, "cmnlib64.mdt");
            close(image);
        }
        close(root);
    }
    return umount2(target, 0) ? -errno : error;
}
