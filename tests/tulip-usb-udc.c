/* Host test for the actual configfs store and UDC match routines. */
#include <assert.h>
#include <errno.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>

#define IS_ENABLED(x) (x)
#define container_of(ptr, type, member) ((type *)((char *)(ptr) - offsetof(type, member)))
struct device { const char *name; };
struct device_driver { int dummy; };
struct usb_udc { struct device dev; };
struct usb_gadget { struct device dev; struct usb_udc *udc; };
struct usb_gadget_driver { struct device_driver driver; char *udc_name; int is_bound; };
struct gadget_info { int lock; struct { struct usb_gadget_driver gadget_driver; } composite; };
struct config_item { struct gadget_info gi; };
#define to_gadget_info(item) (&(item)->gi)
#define dev_to_usb_gadget(devptr) container_of(devptr, struct usb_gadget, dev)
#define dev_name(devptr) ((devptr)->name)
#define mutex_lock(p) assert((*p)++ == 0)
#define mutex_unlock(p) assert(--(*p) == 0)
#define kfree free
#define kstrdup(s, flags) (fail_alloc ? NULL : strdup(s))
static int fail_alloc, fail_unregister, registered, detached;
static struct usb_udc udc = { .dev.name = "a800000.usb" };
static struct usb_gadget gadget = { .udc = &udc };
#include "match.inc"

static int usb_gadget_register_driver(struct usb_gadget_driver *driver)
{
    if (!gadget_match_driver(&gadget.dev, &driver->driver)) return -EBUSY;
    driver->is_bound = 1;
    registered++;
    return 0;
}
static int usb_gadget_unregister_driver(struct usb_gadget_driver *driver)
{
    assert(driver->is_bound && driver->udc_name);
    if (fail_unregister) return -EIO;
    driver->is_bound = 0;
    detached++;
    return 0;
}
#include "store.inc"

static struct config_item item;
static void check(const char *input, ssize_t result, int bound)
{
    struct usb_gadget_driver *d = &item.gi.composite.gadget_driver;
    ssize_t actual = gadget_dev_desc_UDC_store(&item, input, strlen(input));
    assert(actual == result && !item.gi.lock);
    assert(d->is_bound == bound && !!d->udc_name == bound);
    if (bound) assert(strcmp(d->udc_name, udc.dev.name) == 0);
    assert(registered - detached == bound);
}
int main(void)
{
    const char *name = udc.dev.name;
    ssize_t n = strlen(name);
    check("a8f8800.usb", -EBUSY, 0);
    check("c200000.usb", -EBUSY, 0);
    check("none", EXPECT_ALIAS ? -ENODEV : -EBUSY, 0);
    fail_alloc = 1;
    check(name, -ENOMEM, 0);
    fail_alloc = 0;
    check(name, n, 1);
    check(name, -EBUSY, 1);
    check("None", -EBUSY, 1);
    check("none ", -EBUSY, 1);
    check("none\n\n", -EBUSY, 1);
    check("none0", -EBUSY, 1);
    assert(gadget_dev_desc_UDC_store(&item, "none\0x", 6) == -EOVERFLOW);
    fail_unregister = 1;
    check("none", EXPECT_ALIAS ? -EIO : -EBUSY, 1);
    check("\n", -EIO, 1);
    fail_unregister = 0;
    check("none", EXPECT_ALIAS ? 4 : -EBUSY, !EXPECT_ALIAS);
    if (!EXPECT_ALIAS) check("\n", 1, 0);
    check("a800000.usb\n", n+1, 1);
    check("none\n", EXPECT_ALIAS ? 5 : -EBUSY, !EXPECT_ALIAS);
    if (!EXPECT_ALIAS) check("\n", 1, 0);
    for (int i = 0; i < 100; i++) {
        check(name, n, 1);
        if (EXPECT_ALIAS && (i % 2)) check("none", 4, 0);
        else check("\n", 1, 0);
    }
    assert(detached == 102 && registered == 102);
    printf("PASS bound none=%s, native newline OK, 102 balanced cycles, failure/near-match checks OK\n",
           EXPECT_ALIAS ? "4 (detached)" : "-EBUSY (still bound)");
}
