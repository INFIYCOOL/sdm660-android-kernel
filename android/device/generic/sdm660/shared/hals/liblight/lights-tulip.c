/* SPDX-License-Identifier: Apache-2.0 */
#include <hardware/lights.h>
#include <pthread.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "tulip-led.h"

struct tulip_light {
    struct light_device_t device;
    const char *dir;
    pthread_mutex_t lock;
    pthread_cond_t changed;
    pthread_t worker;
    bool running, stop;
    uint32_t color;
    int on_ms, off_ms;
    unsigned generation;
};

/* The timer trigger's delay files appear only after activation and can be
 * restricted to root. Keep the HAL limited to the brightness attributes. */
static void *flash(void *opaque)
{
    struct tulip_light *light = opaque;
    pthread_mutex_lock(&light->lock);
    while (!light->stop) {
        if (!light->on_ms) {
            pthread_cond_wait(&light->changed, &light->lock);
            continue;
        }
        unsigned generation = light->generation;
        bool on = true;
        while (!light->stop && generation == light->generation) {
            struct timespec at;
            clock_gettime(CLOCK_MONOTONIC, &at);
            int ms = on ? light->on_ms : light->off_ms;
            at.tv_sec += ms / 1000;
            at.tv_nsec += (ms % 1000) * 1000000L;
            at.tv_sec += at.tv_nsec / 1000000000L;
            at.tv_nsec %= 1000000000L;
            int rc;
            do {
                rc = pthread_cond_timedwait(&light->changed, &light->lock, &at);
            } while (!rc && !light->stop && generation == light->generation);
            if (light->stop || generation != light->generation)
                break;
            on = !on;
            if (rc != ETIMEDOUT || tulip_set_level(light->dir, on ? light->color : 0)) {
                light->on_ms = 0;
                break;
            }
        }
    }
    pthread_mutex_unlock(&light->lock);
    return NULL;
}

static int set_light(struct light_device_t *device, const struct light_state_t *state)
{
    if (!device || !state)
        return -EINVAL;
    struct tulip_light *light = (struct tulip_light *)device;
    bool blink = light->running && (state->color & 0xffffff) &&
                 state->flashMode != LIGHT_FLASH_NONE &&
                 state->flashOnMS > 0 && state->flashOffMS > 0;
    pthread_mutex_lock(&light->lock);
    ++light->generation;
    light->on_ms = 0;
    int rc = tulip_set_level(light->dir, state->color);
    if (!rc && blink) {
        light->color = state->color;
        light->on_ms = state->flashOnMS;
        light->off_ms = state->flashOffMS;
    }
    pthread_cond_signal(&light->changed);
    pthread_mutex_unlock(&light->lock);
    return rc;
}

static int close_light(struct hw_device_t *device)
{
    struct tulip_light *light = (struct tulip_light *)device;
    if (light->running) {
        pthread_mutex_lock(&light->lock);
        light->stop = true;
        pthread_cond_signal(&light->changed);
        pthread_mutex_unlock(&light->lock);
        pthread_join(light->worker, NULL);
        tulip_set_level(light->dir, 0);
    }
    pthread_cond_destroy(&light->changed);
    pthread_mutex_destroy(&light->lock);
    free(light);
    return 0;
}

static int open_light(const struct hw_module_t *module, const char *name,
                      struct hw_device_t **result)
{
    if (!name || !result)
        return -EINVAL;
    bool notify = !strcmp(name, LIGHT_ID_NOTIFICATIONS);
    if (!notify && strcmp(name, LIGHT_ID_BACKLIGHT))
        return -EINVAL;
    struct tulip_light *light = calloc(1, sizeof(*light));
    if (!light)
        return -ENOMEM;
    light->dir = notify ? TULIP_WHITE : TULIP_PANEL;
    light->device.common.tag = HARDWARE_DEVICE_TAG;
    light->device.common.version = LIGHTS_DEVICE_API_VERSION_2_0;
    light->device.common.module = (struct hw_module_t *)module;
    light->device.common.close = close_light;
    light->device.set_light = set_light;
    int rc = pthread_mutex_init(&light->lock, NULL);
    if (rc)
        goto fail;
    pthread_condattr_t attr;
    rc = pthread_condattr_init(&attr);
    if (rc)
        goto destroy;
    rc = pthread_condattr_setclock(&attr, CLOCK_MONOTONIC);
    if (!rc)
        rc = pthread_cond_init(&light->changed, &attr);
    pthread_condattr_destroy(&attr);
    if (rc)
        goto destroy;
    if (notify) {
        rc = pthread_create(&light->worker, NULL, flash, light);
        if (rc) {
            pthread_cond_destroy(&light->changed);
            goto destroy;
        }
        light->running = true;
    }
    *result = &light->device.common;
    return 0;
destroy:
    pthread_mutex_destroy(&light->lock);
fail:
    free(light);
    return -rc;
}

static struct hw_module_methods_t methods = { .open = open_light };
struct hw_module_t HAL_MODULE_INFO_SYM = {
    .tag = HARDWARE_MODULE_TAG,
    .module_api_version = HARDWARE_MODULE_API_VERSION(1, 0),
    .hal_api_version = HARDWARE_HAL_API_VERSION,
    .id = LIGHTS_HARDWARE_MODULE_ID,
    .name = "Tulip PM660L lights",
    .author = "SDM660 port contributors",
    .methods = &methods,
};
