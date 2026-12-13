/* SPDX-License-Identifier: GPL-2.0-only */
/* Used by PID 1 before Android and by the Neutron QEMU guest. Never run
 * fsck, replay a journal, or traverse the mounted filesystems here. */
#include <errno.h>
#include <fcntl.h>
#include <linux/fs.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <unistd.h>

struct tulip_probe {
    unsigned features;
    int matching, errors, attempted;
};

/* Read the two fixed-size f2fs_super_block copies (linux/f2fs_fs.h).
 * Report only the feature mask, agreement, and presence of saved flags. */
static int tulip_superblocks(int fd, unsigned expected, struct tulip_probe *result)
{
    unsigned char a[3072], b[3072];
    if (pread(fd, a, sizeof(a), 1024) != sizeof(a) ||
        pread(fd, b, sizeof(b), 5120) != sizeof(b))
        return EIO;
    if (memcmp(a, "\x10\x20\xf5\xf2", 4) || memcmp(b, a, 4))
        return EINVAL;
    result->features = a[2180] | (unsigned)a[2181] << 8 |
                       (unsigned)a[2182] << 16 | (unsigned)a[2183] << 24;
    result->matching = !memcmp(a, b, sizeof(a));
    for (int i = 2794; i < 2794 + 16; i++)
        result->errors |= !!(a[i] | b[i]);
    if (!result->matching || result->features != expected)
        return EINVAL;
    return 0;
}

/* A negative result means the read-only guard or unmount failed. */
static int tulip_probe_ro(const char *path, const char *target, unsigned expected,
                          struct tulip_probe *result)
{
    const unsigned long flags = MS_RDONLY | MS_NOATIME | MS_NOEXEC | MS_NOSUID | MS_NODEV;
    int ro = 0, error = 0;
    *result = (struct tulip_probe){0};
    int fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0)
        return errno;
    if (ioctl(fd, BLKROGET, &ro) || ro != 1)
        error = -EROFS;
    else if (expected)
        error = tulip_superblocks(fd, expected, result);
    close(fd);
    if (error)
        return error;
    result->attempted = 1;
    if (mount(path, target, expected ? "f2fs" : "ext4", flags,
              expected ? "norecovery" : "noload"))
        return errno;
    if (umount2(target, 0))
        return -errno;
    return 0;
}
