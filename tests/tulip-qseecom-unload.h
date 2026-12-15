/* SPDX-License-Identifier: GPL-2.0-only */
/* Exercise the driver's client accounting and ioctl path with kernel stand-ins. */
#include <stdlib.h>

struct mutex { bool held; };
struct miscdevice { int minor; };
struct kref { int refs; };
struct qcom_scm_tulip_ops { int unused; };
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

static void mutex_lock(struct mutex *lock)
{
	assert(mutex_trylock(lock));
}

static void tulip_buffer_put(struct tulip_buffer *shared)
{
	if (shared)
		shared->puts++;
}

/* A no-argument release must never copy, look up, bind or send anything. */
#define __user
#define U32_MAX UINT32_MAX
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define sizeof_field(t, f) sizeof(((t *)0)->f)
#define ERR_PTR(x) ((void *)(intptr_t)(x))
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
	struct tulip_resident invalid = {}, *app, *other;
	struct tulip_buffer buffer = {}, second = {};
	struct tulip_qsee_file ctx = { .dev = &dev, .name = "keymaster" };
	struct tulip_qsee_file peer = {
		.dev = &dev, .name = "keymaster64", .shared = &second, .version_read = true,
	};
	struct file file = { &ctx, true }, another = { &peer, true };

	assert(tulip_ioctl(&file, unload, 0) == -EINVAL);
	ctx.resident = &invalid;
	ctx.shared = &buffer;
	ctx.version_read = true;
	assert(tulip_ioctl(&file, unload, 0) == -EINVAL);
	mutex_lock(&dev.lock);
	ctx.resident = app = tulip_resident_get(&dev, 7);
	peer.resident = tulip_resident_get(&dev, 7);
	assert(peer.resident == app && app->id == 7 && app->clients == 2);
	other = tulip_resident_get(&dev, 8);
	assert(other != app && other->clients == 1);
	assert(tulip_resident_get(&dev, 9) == ERR_PTR(-EBUSY));
	other->clients = U32_MAX;
	assert(tulip_resident_get(&dev, 8) == ERR_PTR(-EOVERFLOW));
	assert(other->clients == U32_MAX);
	other->clients = 1;
	mutex_unlock(&dev.lock);
	tulip_resident_put(&dev, other);
	strcpy(ctx.name, "other");
	assert(tulip_ioctl(&file, unload, 0) == -EOPNOTSUPP);
	strcpy(ctx.name, "keymaster");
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
	assert(ctx.resident == app && ctx.shared == &buffer && ctx.version_read && !buffer.puts);

	assert(app->clients == 2);
	assert(!tulip_ioctl(&file, unload, 0));
	assert(!ctx.resident && !ctx.shared && !ctx.version_read && !ctx.lock.held);
	assert(!ctx.name[0] && !dev.lock.held && buffer.puts == 1);
	assert(tulip_ioctl(&file, unload, 0) == -EINVAL && buffer.puts == 1);
	assert(peer.resident == app && peer.shared == &second && peer.version_read && !second.puts);
	assert(!strcmp(peer.name, "keymaster64") && app->id == 7 && app->clients == 1);
	assert(!tulip_ioctl(&another, unload, 0));
	assert(second.puts == 1 && !peer.resident && !peer.shared && !peer.version_read);
	assert(!peer.name[0] && !app->id && !app->clients && !dev.lock.held);
	printf("PASS Xiaomi 4.19 %zu-bit UNLOAD_APP local client release\n", sizeof(void *) * 8);
}
