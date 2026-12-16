// SPDX-License-Identifier: Apache-2.0
// Build with the vendor light ABI. TULIP_CLASS_ROOT is a temporary tree.
#include <assert.h>
#include "lights-tulip.c"

static int value(const char *path)
{
    FILE *stream = fopen(path, "r");
    int n;
    assert(stream && fscanf(stream, "%d", &n) == 1);
    fclose(stream);
    return n;
}

static void await_level(int expected)
{
    for (int i = 0; i < 500; i++) {
        if (value(TULIP_WHITE "/brightness") == expected)
            return;
        usleep(5000);
    }
    assert(!"LED timeout");
}

static void panel_max(const char *text)
{
    FILE *stream = fopen(TULIP_PANEL "/max_brightness", "w");
    assert(stream && fputs(text, stream) >= 0);
    assert(!fclose(stream));
}

int main(void)
{
    struct hw_module_t *module = &HAL_MODULE_INFO_SYM;
    struct hw_device_t *a = NULL, *b = NULL;
    assert(module->methods->open(module, LIGHT_ID_BATTERY, &a) == -EINVAL);
    assert(!module->methods->open(module, LIGHT_ID_BACKLIGHT, &a));
    assert(!module->methods->open(module, LIGHT_ID_NOTIFICATIONS, &b));
    struct light_device_t *panel = (struct light_device_t *)a;
    struct light_device_t *led = (struct light_device_t *)b;
    struct light_state_t s = { .color = 0xffffffff };
    assert(!panel->set_light(panel, &s));
    assert(value(TULIP_PANEL "/brightness") == 4095);
    assert(!led->set_light(led, &s));
    assert(value(TULIP_WHITE "/brightness") == 511);
    s.color = 1;
    assert(!panel->set_light(panel, &s));
    assert(value(TULIP_PANEL "/brightness") == 1);
    assert(value(TULIP_WHITE "/brightness") == 511);
    s.color = 0xffffffff;
    s.flashMode = LIGHT_FLASH_TIMED;
    s.flashOnMS = 50;
    s.flashOffMS = 70;
    assert(!led->set_light(led, &s));
    await_level(0);
    await_level(511);
    s.color = 0xff000000;
    assert(!led->set_light(led, &s));
    usleep(160000);
    assert(value(TULIP_WHITE "/brightness") == 0);
    assert(value(TULIP_PANEL "/brightness") == 1);
    const char *bad[] = { "", "0\n", "-1\n", "65536\n", "4294967297\n",
                          "99999999999999999999999", "511abc\n", "511\n1\n" };
    for (size_t i = 0; i < sizeof(bad) / sizeof(bad[0]); ++i) {
        panel_max(bad[i]);
        assert(panel->set_light(panel, &s) == -EINVAL);
        assert(value(TULIP_PANEL "/brightness") == 1);
    }
    panel_max("65535\n");
    s.color = 0xffffffff;
    assert(!panel->set_light(panel, &s));
    assert(value(TULIP_PANEL "/brightness") == 65535);
    puts("PASS invalid brightness limits rejected without writes and maximum 65535 accepted");
    assert(!unlink(TULIP_PANEL "/max_brightness"));
    assert(panel->set_light(panel, &s) == -ENOENT);
    assert(!a->close(a));
    s.color = 0xffff0000;
    s.flashOnMS = 30000;
    assert(!led->set_light(led, &s));
    assert(!b->close(b));
    assert(value(TULIP_WHITE "/brightness") == 0);
    puts("PASS panel scaling, notification isolation, flash, cancellation and shutdown");
}
