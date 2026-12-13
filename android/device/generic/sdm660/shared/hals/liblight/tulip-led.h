/* SPDX-License-Identifier: Apache-2.0 */
/* Mainline PM660L WLED backlight and the single white LPG notification LED. */
#pragma once
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>

#ifndef TULIP_CLASS_ROOT
#define TULIP_CLASS_ROOT "/sys/class"
#endif
#define TULIP_PANEL TULIP_CLASS_ROOT "/backlight/backlight"
#define TULIP_WHITE TULIP_CLASS_ROOT "/leds/white:status"

static int tulip_level(uint32_t color, int maximum)
{
    unsigned red = (color >> 16) & 255;
    unsigned green = (color >> 8) & 255;
    unsigned blue = color & 255;
    unsigned weighted = 77 * red + 150 * green + 29 * blue;
    int level = (int)((uint64_t)weighted * maximum / (255 * 256));
    return weighted && !level ? 1 : level;
}

static int tulip_set_level(const char *dir, uint32_t color)
{
    char path[256], value[32];
    int maximum;
    if (snprintf(path, sizeof(path), "%s/max_brightness", dir) >= (int)sizeof(path))
        return -ENAMETOOLONG;
    FILE *max = fopen(path, "re");
    if (!max)
        return -errno;
    int parsed = fscanf(max, "%d", &maximum);
    fclose(max);
    if (parsed != 1 || maximum <= 0 || maximum > 65535)
        return -EINVAL;
    snprintf(path, sizeof(path), "%s/brightness", dir);
    int fd = open(path, O_WRONLY | O_CLOEXEC);
    if (fd < 0)
        return -errno;
    int len = snprintf(value, sizeof(value), "%d\n", tulip_level(color, maximum));
    ssize_t n;
    do {
        n = write(fd, value, len);
    } while (n < 0 && errno == EINTR);
    int rc = n < 0 ? -errno : n == len ? 0 : -EIO;
    close(fd);
    return rc;
}
