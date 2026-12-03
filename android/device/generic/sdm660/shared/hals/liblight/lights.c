/*
 * Copyright (C) 2014, 2017-2018 The  Linux Foundation. All rights reserved.
 * Not a contribution
 * Copyright (C) 2008 The Android Open Source Project
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *      http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

#include <log/log.h>
#include <cutils/properties.h>

#include <dirent.h>
#include <fcntl.h>
#include <linux/limits.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>

#include <sys/ioctl.h>
#include <sys/types.h>

#include <hardware/lights.h>

#define BACKLIGHT_CLASS "/sys/class/backlight"
#define BACKLIGHT_CLASS_FSTRING "/sys/class/backlight/%s/brightness"

/**
 * device methods
 */

static bool findFirstBacklightDevice(char *filename) {
    struct dirent *de;
    DIR *dir = opendir(BACKLIGHT_CLASS);
    if (dir == NULL)
        return false;
    while((de = readdir(dir))) {
        if(de->d_name[0] == '.' &&
           (de->d_name[1] == '\0' ||
            (de->d_name[1] == '.' && de->d_name[2] == '\0')))
            continue;
        strcpy(filename, de->d_name);
        closedir(dir);
        return true;
    }
    closedir(dir);
    return false;
}

static int
write_brightness(int value)
{
    int fd;
    char brightness_path[PATH_MAX];
    char filename[NAME_MAX + 1];
    if (!findFirstBacklightDevice(filename)) {
        ALOGE("Couldn't find backlight brightness path");
        return -EINVAL;
    }

    snprintf(brightness_path, sizeof(brightness_path), BACKLIGHT_CLASS "/%s/max_brightness", filename);
    FILE *max_file = fopen(brightness_path, "r");
    if (!max_file)
        return -errno;
    int maximum;
    int parsed = fscanf(max_file, "%d", &maximum);
    fclose(max_file);
    if (parsed != 1 || maximum <= 0)
        return -EINVAL;

    snprintf(brightness_path, sizeof(brightness_path), BACKLIGHT_CLASS_FSTRING, filename);
    fd = open(brightness_path, O_WRONLY);
    if (fd < 0)
        return -errno;
    char buffer[32];
    int scaled = (int)((int64_t)value * maximum / 255);
    if (value > 0 && scaled == 0)
        scaled = 1; /* a non-zero request must never switch the panel off */
    int length = snprintf(buffer, sizeof(buffer), "%d\n", scaled);
    ssize_t written = write(fd, buffer, length);
    int result = written < 0 ? -errno : (written == length ? 0 : -EIO);
    close(fd);
    return result;
}

static int
rgb_to_brightness(struct light_state_t const* state)
{
    int color = state->color & 0x00ffffff;
    return ((77*((color>>16)&0x00ff))
            + (150*((color>>8)&0x00ff)) + (29*(color&0x00ff))) >> 8;
}

static int
set_light_backlight(struct light_device_t* dev,
        struct light_state_t const* state)
{
    if (!dev || !state)
        return -EINVAL;
    return write_brightness(rgb_to_brightness(state));
}

/** Close the lights device */
static int
close_lights(struct light_device_t *dev)
{
    if (dev) {
        free(dev);
    }
    return 0;
}

/**
 * module methods
 */

/** Open a new instance of a lights device using name */
static int open_lights(const struct hw_module_t* module, char const* name,
        struct hw_device_t** device)
{
    if (!name || strcmp(name, LIGHT_ID_BACKLIGHT) != 0)
        return -EINVAL;

    struct light_device_t *dev = malloc(sizeof(struct light_device_t));

    if(!dev)
        return -ENOMEM;

    memset(dev, 0, sizeof(*dev));

    dev->common.tag = HARDWARE_DEVICE_TAG;
    dev->common.version = LIGHTS_DEVICE_API_VERSION_2_0;
    dev->common.module = (struct hw_module_t*)module;
    dev->common.close = (int (*)(struct hw_device_t*))close_lights;
    dev->set_light = set_light_backlight;

    *device = (struct hw_device_t*)dev;
    return 0;
}

static struct hw_module_methods_t lights_module_methods = {
    .open =  open_lights,
};

/*
 * The lights Module
 */
struct hw_module_t HAL_MODULE_INFO_SYM = {
    .tag = HARDWARE_MODULE_TAG,
    .version_major = 1,
    .version_minor = 0,
    .id = LIGHTS_HARDWARE_MODULE_ID,
    .name = "lights Module",
    .author = "Google, Inc.",
    .methods = &lights_module_methods,
};
