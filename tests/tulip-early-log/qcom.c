// SPDX-License-Identifier: GPL-2.0-only
/* Compatibility for Tulip's Qualcomm Android vendor in the serial diagnostic. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

/* Android moves /dev during switch_root. Hold its tmpfs by fd across the move. */
int link_controller(int dev)
{
    const char *legacy = "block/platform/soc/c0c4000.sdhci";
    const char *mainline = "block/platform/soc@0/c0c4000.mmc/by-name/system";
    struct stat before, after;
    if (fstatat(dev, mainline, &before, AT_SYMLINK_NOFOLLOW))
        return errno == ENOENT ? 1 : -1;
    if (mkdirat(dev, "block/platform/soc", 0755) && errno != EEXIST)
        return -1;
    if (symlinkat("../soc@0/c0c4000.mmc", dev, legacy) && errno != EEXIST)
        return -1;
    if (fstatat(dev, "block/platform/soc/c0c4000.sdhci/by-name/system",
                &after, AT_SYMLINK_NOFOLLOW))
        return -1;
    return before.st_dev == after.st_dev && before.st_ino == after.st_ino ? 0 : -1;
}
