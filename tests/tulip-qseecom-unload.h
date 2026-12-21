/* SPDX-License-Identifier: GPL-2.0-only */
/* Userspace model for driver-5b. Only the file state and the four functions
 * in tulip-dispatch.h come from the driver. No kernel or firmware entry.
 */
#include <stdlib.h>

typedef uint32_t u32;

struct mutex { bool held; };
struct tulip_qsee_device { bool offline; struct mutex lock; };
struct tulip_buffer { unsigned int puts; };
struct tulip_resident { u32 id; u32 clients; };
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

static struct tulip_resident *expected_put;

static void tulip_resident_put(struct tulip_qsee_device *dev, struct tulip_resident *app)
{
	(void)dev;
	assert(app && app == expected_put);
	assert(app->clients);
	if (!--app->clients)
		app->id = 0;
	expected_put = NULL;
}

static void tulip_buffer_put(struct tulip_buffer *shared)
{
	if (shared)
		shared->puts++;
}

/* A no-argument release must never copy, look up, bind or send anything. */
#define __user
#define READ_ONCE(x) (x)
#define memzero_explicit(p, n) memset((p), 0, (n))
#define tulip_authorized(file) ((file)->allowed)
#define in_compat_syscall() (sizeof(void *) == 4)
#define sizeof_field(type, member) sizeof(((type *)0)->member)
#define put_user(value, arg) ((void)(arg), abort(), 0)
#define copy_from_user(dst, src, size) ((void)(dst), (void)(src), abort(), 0)
#define tulip_lookup(ctx, cmd, arg) ((void)(arg), abort(), 0)
#define tulip_set_mem(ctx, cmd, in) (abort(), 0)
#define tulip_send(ctx, cmd, in) (abort(), 0)
/* The listener transport has its own host and QEMU guest tests. The ABI
 * model only needs the map type and a dispatch stub that must not be hit.
 */
enum { TULIP_MAP_EMPTY, TULIP_MAP_LOCAL, TULIP_MAP_REGISTERING, TULIP_MAP_ACTIVE,
       TULIP_MAP_DRAINING, TULIP_MAP_RETIRED };
struct tulip_listener { u32 id; };
struct tulip_listener_map {
	struct tulip_listener *owner;
	int state;
	bool in_flight;
	bool cpu_access;
};
struct tulip_qsee_file;
static int tulip_listener_ioctl(struct tulip_qsee_file *ctx, unsigned int cmd,
			       void __user *arg);
#include "tulip-dispatch.h"

static int tulip_listener_ioctl(struct tulip_qsee_file *ctx, unsigned int cmd,
			       void __user *arg)
{
	(void)ctx;
	(void)cmd;
	(void)arg;
	abort();
}

static void test_unload(void)
{
	const unsigned int unload = QSEECOM_IOCTL_UNLOAD_APP_REQ;
	struct tulip_qsee_device dev = {};
	struct tulip_resident app = { .id = 7, .clients = 1 };
	struct tulip_resident other = { .id = 9, .clients = 1 };
	struct tulip_buffer buffer = {}, second = {};
	struct tulip_qsee_file ctx = { .dev = &dev };
	struct tulip_qsee_file peer = {
		.dev = &dev, .resident = &other, .shared = &second, .version_read = true,
	};

	memcpy(peer.name, "keymaster64", sizeof("keymaster64"));
	struct file file = { &ctx, true }, another = { &peer, true };

	assert(tulip_ioctl(&file, unload, 0) == -EINVAL);
	ctx.resident = &app;
	ctx.shared = &buffer;
	ctx.version_read = true;
	app.id = 0;
	assert(tulip_ioctl(&file, unload, 0) == -EINVAL);
	memcpy(ctx.name, "other", sizeof("other"));
	app.id = 7;
	assert(tulip_ioctl(&file, unload, 0) == -EOPNOTSUPP);
	memcpy(ctx.name, "keymaster", sizeof("keymaster"));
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
	app.id = 7;
	assert(ctx.resident == &app && ctx.shared == &buffer && ctx.version_read && !buffer.puts);

	expected_put = &app;
	assert(!tulip_ioctl(&file, unload, 0));
	assert(!ctx.resident && !ctx.shared && !ctx.version_read && !ctx.lock.held);
	assert(!ctx.name[0] && !expected_put && buffer.puts == 1);
	assert(tulip_ioctl(&file, unload, 0) == -EINVAL && buffer.puts == 1);
	assert(peer.resident == &other && peer.shared == &second && peer.version_read && !second.puts);
	expected_put = &other;
	assert(!tulip_ioctl(&another, unload, 0));
	assert(!expected_put && second.puts == 1 && !peer.resident && !peer.shared && !peer.version_read);

	/* Two files share one resident slot: the first unload keeps the slot. */
	struct tulip_resident shared = { .id = 7, .clients = 2 };
	struct tulip_qsee_file first = { .dev = &dev, .resident = &shared };
	struct tulip_qsee_file second_file = { .dev = &dev, .resident = &shared };
	struct file a = { &first, true }, b = { &second_file, true };

	memcpy(first.name, "keymaster", sizeof("keymaster"));
	memcpy(second_file.name, "keymaster64", sizeof("keymaster64"));
	expected_put = &shared;
	assert(!tulip_ioctl(&a, unload, 0));
	assert(shared.id == 7 && shared.clients == 1 && !first.resident);
	expected_put = &shared;
	assert(tulip_ioctl(&b, unload, 0) == 0);
	assert(!shared.id && !shared.clients && !second_file.resident);
	printf("PASS Xiaomi 4.19 %zu-bit UNLOAD_APP local client release\n", sizeof(void *) * 8);
}
