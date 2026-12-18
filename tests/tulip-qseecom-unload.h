/* SPDX-License-Identifier: GPL-2.0-only */
/* Userspace model for driver-5b. Only the file state and the four functions
 * in tulip-dispatch.h come from the driver. No kernel or firmware entry.
 */
#include <stdlib.h>

struct mutex { bool held; };
struct tulip_qsee_device { bool offline; };
struct tulip_buffer { unsigned int puts; };
struct file { void *private_data; bool allowed; };

static bool mutex_trylock(struct mutex *lock)
{
	if (lock->held)
		return false;
	lock->held = true;
	return true;
}

static void mutex_unlock(struct mutex *lock)
{
	assert(lock->held);
	lock->held = false;
}

static struct tulip_qsee_query *expected_free;

static void kfree(void *record)
{
	assert(record && record == expected_free);
	expected_free = NULL;
}

static void tulip_buffer_put(struct tulip_buffer *shared)
{
	if (shared)
		shared->puts++;
}

/* A no-argument release must never copy, look up, bind or send anything. */
#define __user
#define READ_ONCE(x) (x)
#define tulip_authorized(file) ((file)->allowed)
#define in_compat_syscall() (sizeof(void *) == 4)
#define put_user(value, arg) ((void)(arg), abort(), 0)
#define copy_from_user(dst, src, size) ((void)(dst), (void)(src), abort(), 0)
#define tulip_lookup(ctx, cmd, arg) ((void)(arg), abort(), 0)
#define tulip_set_mem(ctx, cmd, in) (abort(), 0)
#define tulip_send(ctx, cmd, in) (abort(), 0)
typedef uint32_t u32;
#include "tulip-dispatch.h"

static void test_unload(void)
{
	const unsigned int unload = QSEECOM_IOCTL_UNLOAD_APP_REQ;
	struct tulip_qsee_device dev = {};
	struct tulip_qsee_query app = { .name = "keymaster" };
	struct tulip_qsee_query other = { .name = "keymaster64", .id = 7 };
	struct tulip_buffer buffer = {}, second = {};
	struct tulip_qsee_file ctx = { .dev = &dev };
	struct tulip_qsee_file peer = {
		.dev = &dev, .resident = &other, .shared = &second, .version_read = true,
	};
	struct file file = { &ctx, true }, another = { &peer, true };

	assert(tulip_ioctl(&file, unload, 0) == -EINVAL);
	ctx.resident = &app;
	ctx.shared = &buffer;
	ctx.version_read = true;
	assert(tulip_ioctl(&file, unload, 0) == -EINVAL);
	app.id = 7;
	strcpy(app.name, "other");
	assert(tulip_ioctl(&file, unload, 0) == -EOPNOTSUPP);
	strcpy(app.name, "keymaster");
	assert(tulip_ioctl(&file, QSEECOM_IOCTL_UNLOAD_EXTERNAL_ELF_REQ, 0) == -ENOTTY);
	assert(tulip_ioctl(&file, _IOW(QSEECOM_IOC_MAGIC, 9, u32), 0) == -ENOTTY);
	file.allowed = false;
	assert(tulip_ioctl(&file, unload, 0) == -EACCES);
	file.allowed = true;
	dev.offline = true;
	assert(tulip_ioctl(&file, unload, 0) == -ENODEV);
	dev.offline = false;
	ctx.lock.held = true;
	assert(tulip_ioctl(&file, unload, 0) == -EBUSY && ctx.lock.held);
	ctx.lock.held = false;
	assert(ctx.resident == &app && ctx.shared == &buffer && ctx.version_read && !buffer.puts);

	expected_free = &app;
	assert(!tulip_ioctl(&file, unload, 0));
	assert(!ctx.resident && !ctx.shared && !ctx.version_read && !ctx.lock.held);
	assert(!expected_free && buffer.puts == 1);
	assert(tulip_ioctl(&file, unload, 0) == -EINVAL && buffer.puts == 1);
	assert(peer.resident == &other && peer.shared == &second && peer.version_read && !second.puts);
	expected_free = &other;
	assert(!tulip_ioctl(&another, unload, 0));
	assert(!expected_free && second.puts == 1 && !peer.resident && !peer.shared && !peer.version_read);
	printf("PASS Xiaomi 4.19 %zu-bit UNLOAD_APP local client release\n", sizeof(void *) * 8);
}
