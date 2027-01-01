// SPDX-License-Identifier: GPL-2.0-only
/* Xiaomi Tulip legacy Android QSEECom ABI. Only fixed, typed SCM calls. */
#include <linux/capability.h>
#include <linux/compat.h>
#include <linux/cred.h>
#include <linux/dma-mapping.h>
#include <linux/firmware/qcom/qcom_scm.h>
#include <linux/fs.h>
#include <linux/iosys-map.h>
#include <linux/kernel.h>
#include <linux/kref.h>
#include <linux/miscdevice.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/scatterlist.h>
#include <linux/sizes.h>
#include <linux/slab.h>
#include <linux/stddef.h>
#include <linux/string.h>
#include <linux/uaccess.h>
#include <linux/user_namespace.h>

#include "qseecom-buffer.h"
#include "qseecom-image.h"
#include "qseecom-listener-map.h"
#include "qseecom-modfd.h"

struct tulip_resident {
	u32 id;
	u32 clients;
};

struct tulip_qsee_device {
	struct miscdevice misc;
	struct kref refs;
	struct mutex lock;
	struct device *scm;
	struct qcom_scm_tulip_ops ops;
	/* Two allowed names. Aliases with the same SCM ID share a slot. */
	struct tulip_resident apps[2];
	/* One registered listener per file, keyed by its TZ listener ID. */
	struct xarray listeners;
	bool offline;
};

struct tulip_buffer {
	struct tulip_qsee_slot slot;
	struct dma_buf_attachment *attachment;
	struct sg_table *sgt;
};

struct tulip_qsee_file {
	struct tulip_qsee_device *dev;
	struct mutex lock;
	struct mutex listener_lock;
	/* The ID is stable while referenced. Recheck this file's exact name. */
	struct tulip_resident *resident;
	char name[sizeof_field(struct tulip_qsee_query, name)];
	struct tulip_buffer *shared;
	/* Set after a successful register; receive/respond/unregister use it. */
	struct tulip_listener_map map;
	bool responding;
	bool version_read;
};

static void tulip_device_free(struct kref *refs)
{
	struct tulip_qsee_device *dev = container_of(refs, struct tulip_qsee_device, refs);

	put_device(dev->scm);
	xa_destroy(&dev->listeners);
	kfree(dev);
}

/* In addition to VFS DAC and SELinux, restrict the Android identities and
 * recheck on every ioctl, including cloned and transferred descriptors.
 */
static bool tulip_authorized(const struct file *file)
{
	kuid_t uid = current_euid();

	if (current_user_ns() != &init_user_ns || !uid_eq(uid, file->f_cred->euid))
		return false;
	return uid_eq(uid, KUIDT_INIT(1000)) ||
	       (uid_eq(uid, GLOBAL_ROOT_UID) && capable(CAP_SYS_ADMIN));
}

static int tulip_open(struct inode *inode, struct file *file)
{
	struct miscdevice *misc = file->private_data;
	struct tulip_qsee_device *dev = container_of(misc, struct tulip_qsee_device, misc);
	struct tulip_qsee_file *ctx;

	if (!tulip_authorized(file) || (file->f_mode & (FMODE_READ | FMODE_WRITE)) !=
	    (FMODE_READ | FMODE_WRITE))
		return -EACCES;
	ctx = kzalloc(sizeof(*ctx), GFP_KERNEL);
	if (!ctx)
		return -ENOMEM;
	/* misc_open serializes this callback with misc_deregister. */
	mutex_lock(&dev->lock);
	if (dev->offline) {
		mutex_unlock(&dev->lock);
		kfree(ctx);
		return -ENODEV;
	}
	kref_get(&dev->refs);
	mutex_unlock(&dev->lock);
	ctx->dev = dev;
	mutex_init(&ctx->lock);
	mutex_init(&ctx->listener_lock);
	file->private_data = ctx;
	return nonseekable_open(inode, file);
}

static void tulip_buffer_put(struct tulip_buffer *b)
{
	if (!b)
		return;
	if (b->sgt)
		dma_buf_unmap_attachment_unlocked(b->attachment, b->sgt, DMA_BIDIRECTIONAL);
	if (b->attachment)
		dma_buf_detach(b->slot.buf, b->attachment);
	tulip_qsee_close(&b->slot);
	kfree(b);
}

/* dev->lock covers the SCM lookup and this reservation. A full table can
 * contain stale IDs still held by clients. Never recycle a live slot.
 */
static struct tulip_resident *tulip_resident_get(struct tulip_qsee_device *dev, u32 id)
{
	struct tulip_resident *empty = NULL;
	unsigned int i;

	for (i = 0; i < ARRAY_SIZE(dev->apps); i++) {
		struct tulip_resident *app = &dev->apps[i];

		if (!app->clients) {
			empty = app;
			continue;
		}
		if (app->id == id) {
			if (app->clients == U32_MAX)
				return ERR_PTR(-EOVERFLOW);
			app->clients++;
			return app;
		}
	}
	if (!empty)
		return ERR_PTR(-EBUSY);
	empty->id = id;
	empty->clients = 1;
	return empty;
}

static void tulip_resident_put(struct tulip_qsee_device *dev, struct tulip_resident *app)
{
	mutex_lock(&dev->lock);
	if (WARN_ON_ONCE(!app->clients)) {
		mutex_unlock(&dev->lock);
		return;
	}
	if (!--app->clients)
		app->id = 0;
	mutex_unlock(&dev->lock);
}

/* Xiaomi leaves Keymaster resident. Drop only this client's resources.
 * Called under ctx->lock or at final file release, never from SCM.
 */
static void tulip_drop_client(struct tulip_qsee_file *ctx)
{
	tulip_buffer_put(ctx->shared);
	ctx->shared = NULL;
	if (ctx->resident)
		tulip_resident_put(ctx->dev, ctx->resident);
	ctx->resident = NULL;
	memzero_explicit(ctx->name, sizeof(ctx->name));
	ctx->version_read = false;
}

static bool tulip_listener_release(struct tulip_qsee_file *ctx);

static int tulip_release(struct inode *inode, struct file *file)
{
	struct tulip_qsee_file *ctx = file->private_data;

	tulip_drop_client(ctx);
	if (!tulip_listener_release(ctx)) {
		/* Deregistration unconfirmed. Keeping the context (and the
		 * device reference it holds) is the only safe choice: TZ may
		 * still write the buffer. Bounded by the number of wedged
		 * listeners, and reported loudly.
		 */
		pr_warn("tulip-qseecom: listener %u retained after close\n",
			ctx->map.owner ? ctx->map.owner->id : 0);
		return 0;
	}
	kref_put(&ctx->dev->refs, tulip_device_free);
	kfree(ctx);
	return 0;
}

static bool tulip_keymaster(const char *name)
{
	return !strcmp(name, "keymaster") || !strcmp(name, "keymaster64");
}

/* Blocking listener operations bypass ctx->lock. listener_lock serializes
 * short map transitions; the atomic state carries events across waiters.
 */
static int tulip_listener_ioctl(struct tulip_qsee_file *ctx, unsigned int cmd,
				void __user *arg);

static int tulip_listener_register(struct tulip_qsee_file *ctx, unsigned int cmd,
				   void __user *arg)
{
	union tulip_qsee_request in = {};
	struct tulip_listener_map *m = &ctx->map;
	struct tulip_qsee_device *dev = ctx->dev;
	phys_addr_t pa;
	int ret;

	if (copy_from_user(&in, arg, _IOC_SIZE(cmd)))
		return -EFAULT;
	mutex_lock(&ctx->listener_lock);
	if (m->state != TULIP_MAP_EMPTY) {
		mutex_unlock(&ctx->listener_lock);
		return -EBUSY;
	}
	ret = tulip_map_prepare(m, &dev->listeners, dev->scm, cmd, &in);
	if (ret) {
		mutex_unlock(&ctx->listener_lock);
		return ret;
	}
	ret = tulip_map_begin_register(m);
	if (ret)
		goto stop;
	pa = sg_dma_address(m->sgt->sgl);
	ret = dev->ops.listener_register(m->owner->id, pa,
					 m->owner->slot.window.length);
	if (ret) {
		/* A lost response keeps the registration pinned: TZ may have
		 * accepted it. Only a definitive rejection rolls it back.
		 */
		if (ret != -EREMOTEIO) {
			mutex_unlock(&ctx->listener_lock);
			return ret;
		}
		tulip_map_registered(m, false);
		mutex_unlock(&ctx->listener_lock);
		return ret;
	}
	ret = tulip_map_registered(m, true);
	mutex_unlock(&ctx->listener_lock);
	return ret;
stop:
	tulip_map_stop(m);
	mutex_unlock(&ctx->listener_lock);
	return ret;
}

static int tulip_listener_receive(struct tulip_qsee_file *ctx)
{
	struct tulip_listener_map *m = &ctx->map;
	struct tulip_listener *owner;
	int ret;

	for (;;) {
		mutex_lock(&ctx->listener_lock);
		owner = m->owner;
		if (!owner) {
			mutex_unlock(&ctx->listener_lock);
			return -ENODEV;
		}
		if (!m->in_flight) {
			ret = tulip_map_post(m);
			mutex_unlock(&ctx->listener_lock);
			if (ret)
				return ret;
			continue;
		}
		owner = tulip_listener_get(&ctx->dev->listeners, owner->id);
		if (!owner) {
			mutex_unlock(&ctx->listener_lock);
			return -ENODEV;
		}
		mutex_unlock(&ctx->listener_lock);
		ret = ctx->dev->ops.listener_wait(owner->id, &owner->state,
						  TULIP_READY, TULIP_CLAIMED,
						  TULIP_IDLE, TULIP_STOPPED);
		if (ret == -EBUSY) {
			tulip_listener_put(owner);
			continue;
		}
		if (ret != QCOM_SCM_TULIP_LISTENER_REPOST)
			break;
		mutex_lock(&ctx->listener_lock);
		if (m->owner != owner)
			ret = -ENODEV;
		else
			ret = tulip_map_post(m);
		mutex_unlock(&ctx->listener_lock);
		if (ret == -EBUSY) {
			tulip_listener_put(owner);
			continue;
		}
		if (!ret) {
			tulip_listener_put(owner);
			continue;
		}
		break;
	}
	if (ret) {
		tulip_listener_put(owner);
		return ret;
	}
	mutex_lock(&ctx->listener_lock);
	if (m->owner != owner)
		ret = -ENODEV;
	else
		ret = tulip_map_begin_cpu(m);
	if (ret)
		ctx->dev->ops.listener_cancel(owner->id);
	else
		ret = ctx->dev->ops.listener_deliver(owner->id,
						     &owner->state,
						     TULIP_CLAIMED,
						     TULIP_DELIVERED,
						     TULIP_STOPPED);
	if (ret)
		ctx->dev->ops.listener_cancel(owner->id);
	mutex_unlock(&ctx->listener_lock);
	tulip_listener_put(owner);
	return ret;
}

static int tulip_listener_respond(struct tulip_qsee_file *ctx)
{
	struct tulip_listener_map *m = &ctx->map;
	struct qcom_scm_tulip_listener_result result = { .result = U64_MAX };
	struct tulip_listener *owner, *target;
	u32 id;
	int ret;

	mutex_lock(&ctx->listener_lock);
	if (ctx->responding) {
		mutex_unlock(&ctx->listener_lock);
		return -EBUSY;
	}
	if (!m->owner || !m->in_flight) {
		mutex_unlock(&ctx->listener_lock);
		return -EINVAL;
	}
	id = m->owner->id;
	owner = tulip_listener_get(&ctx->dev->listeners, id);
	if (!owner) {
		mutex_unlock(&ctx->listener_lock);
		return -ENODEV;
	}
	if (atomic_read(&owner->state) == TULIP_DELIVERED) {
		ret = tulip_listener_reply(owner);
		if (ret) {
			mutex_unlock(&ctx->listener_lock);
			tulip_listener_put(owner);
			return ret;
		}
	} else if (atomic_read(&owner->state) != TULIP_REPLIED) {
		mutex_unlock(&ctx->listener_lock);
		tulip_listener_put(owner);
		return -EBUSY;
	}
	ctx->responding = true;
	mutex_unlock(&ctx->listener_lock);
	ret = tulip_map_take_reply(m);
	if (ret) {
		mutex_lock(&ctx->listener_lock);
		ctx->responding = false;
		mutex_unlock(&ctx->listener_lock);
		if (ret != -ERESTARTSYS)
			ctx->dev->ops.listener_cancel(id);
		tulip_listener_put(owner);
		return ret;
	}
	ret = ctx->dev->ops.listener_response(id, 0, &result);
	mutex_lock(&ctx->listener_lock);
	if (ret) {
		/* TZ did not record the reply: suppress resume and drain. */
		m->state = TULIP_MAP_DRAINING;
		ctx->responding = false;
		if (result.result == QCOM_SCM_TULIP_RESULT_SUCCESS ||
		    result.result == QCOM_SCM_TULIP_RESULT_FAILURE) {
			tulip_map_complete(m);
			mutex_unlock(&ctx->listener_lock);
			ctx->dev->ops.listener_wake();
		} else {
			mutex_unlock(&ctx->listener_lock);
		}
		tulip_listener_put(owner);
		return ret;
	}
	if (result.result == QCOM_SCM_TULIP_RESULT_INCOMPLETE && result.data) {
		ret = tulip_map_complete(m);
		ctx->responding = false;
		mutex_unlock(&ctx->listener_lock);
		ctx->dev->ops.listener_wake();
		tulip_listener_put(owner);
		if (ret && ret != -ENODEV)
			return ret;
		target = tulip_listener_get(&ctx->dev->listeners, result.data);
		if (!target) {
			ctx->dev->ops.listener_cancel(result.data);
			return ret ?: -ENODEV;
		}
		tulip_listener_put(target);
		{
			int rearm = ctx->dev->ops.listener_rearm(result.data);

			if (rearm)
				ctx->dev->ops.listener_cancel(result.data);
			return ret ?: rearm;
		}
	}
	ret = tulip_map_complete(m);
	ctx->responding = false;
	mutex_unlock(&ctx->listener_lock);
	ctx->dev->ops.listener_wake();
	tulip_listener_put(owner);
	if (ret)
		return ret;
	if (result.result == QCOM_SCM_TULIP_RESULT_SUCCESS)
		return 0;
	return result.result == QCOM_SCM_TULIP_RESULT_FAILURE ? -EIO : -EPROTO;
}

static int tulip_listener_unregister(struct tulip_qsee_file *ctx)
{
	struct tulip_listener_map *m = &ctx->map;
	u32 id;
	int ret;

	mutex_lock(&ctx->listener_lock);
	if (!m->owner) {
		mutex_unlock(&ctx->listener_lock);
		return -EINVAL;
	}
	id = m->owner->id;
	ctx->dev->ops.listener_cancel(id);
	ret = tulip_map_stop(m);
	if (ret) {
		mutex_unlock(&ctx->listener_lock);
		return ret;
	}
	if (m->state == TULIP_MAP_EMPTY) {
		mutex_unlock(&ctx->listener_lock);
		return 0;
	}
	ret = ctx->dev->ops.listener_deregister(id);
	if (!ret || ret == -EREMOTEIO)
		ret = tulip_map_deregistered(m, ret);
	mutex_unlock(&ctx->listener_lock);
	return ret;
}

static int tulip_listener_ioctl(struct tulip_qsee_file *ctx, unsigned int cmd,
				void __user *arg)
{
	bool compat = in_compat_syscall();

	if (cmd == (compat ? TULIP_QSEE_LISTENER32 : TULIP_QSEE_LISTENER64))
		return tulip_listener_register(ctx, cmd, arg);
	if (cmd == TULIP_QSEE_RECEIVE)
		return tulip_listener_receive(ctx);
	if (cmd == TULIP_QSEE_RESPOND)
		return tulip_listener_respond(ctx);
	if (cmd == TULIP_QSEE_UNREGISTER)
		return tulip_listener_unregister(ctx);
	return -EOPNOTSUPP;
}

/* Called at final close only: no ioctl on this file can run concurrently.
 * If TZ might still own the buffer, retain the whole context rather than
 * free memory the secure world can still write (REMAINING.md: retain while
 * secure ownership is uncertain). The retained context holds its device
 * reference, so the leak is bounded by wedged listeners and is logged.
 */
static bool tulip_listener_release(struct tulip_qsee_file *ctx)
{
	struct tulip_listener_map *m = &ctx->map;
	int ret;

	if (!m->owner)
		return true;
	if (m->state == TULIP_MAP_LOCAL) {
		tulip_map_stop(m);
		return true;
	}
	ctx->dev->ops.listener_cancel(m->owner->id);
	tulip_listener_cancel(m->owner);
	/* Outstanding DMA, an unanswered request or an unconfirmed
	 * registration all mean TZ may still use the dropped window.
	 */
	if (m->in_flight || m->cpu_access || m->state == TULIP_MAP_REGISTERING)
		return false;
	m->state = TULIP_MAP_DRAINING;
	ret = ctx->dev->ops.listener_deregister(m->owner->id);
	if (ret)
		return false;
	tulip_map_deregistered(m, 0);
	return true;
}

/* Provisional staging budget. A valid frame alone cannot authorize a load.
 * Copy once, drop the exporter and parse only the private snapshot. Never
 * hold the SCM device lock while waiting for an exporter or its fences.
 */
static int tulip_stage_image(const struct tulip_qsee_load *load)
{
	struct tulip_qsee_app app;
	struct iosys_map map = {};
	struct dma_buf *buf;
	unsigned char *image;
	const char *library;
	int ret;

	if (load->image_len > SZ_4M)
		return -E2BIG;
	buf = tulip_qsee_import_image(&app, load);
	if (IS_ERR(buf))
		return PTR_ERR(buf);
	/* Exporters can vmap the entire backing store for a small image. */
	if (buf->size > SZ_4M) {
		dma_buf_put(buf);
		return -E2BIG;
	}
	if (!(buf->file->f_mode & FMODE_READ)) {
		dma_buf_put(buf);
		return -EACCES;
	}
	image = kvmalloc(app.image_len, GFP_KERNEL_ACCOUNT);
	if (!image) {
		dma_buf_put(buf);
		return -ENOMEM;
	}
	/* Keep the vmap live for both exporter cache maintenance hooks. */
	ret = dma_buf_vmap_unlocked(buf, &map);
	if (!ret) {
		ret = dma_buf_begin_cpu_access(buf, DMA_FROM_DEVICE);
		if (!ret) {
			iosys_map_memcpy_from(image, &map, 0, app.image_len);
			ret = dma_buf_end_cpu_access(buf, DMA_FROM_DEVICE);
		}
		dma_buf_vunmap_unlocked(buf, &map);
	}
	dma_buf_put(buf);
	if (!ret)
		ret = tulip_image_library(image, app.image_len, app.mdt_len,
					  app.image_len, app.elf_class, &library);
	/* No authenticated library or application transport yet. */
	kvfree_sensitive(image, app.image_len);
	return ret ?: -EOPNOTSUPP;
}

static int tulip_lookup(struct tulip_qsee_file *ctx, unsigned int cmd, void __user *arg)
{
	struct tulip_qsee_query query = {};
	struct tulip_resident *record = NULL;
	struct tulip_qsee_load load = {};
	struct tulip_qsee_app app;
	const void *output;
	size_t size;
	u32 id = 0;
	int ret;

	if (cmd == TULIP_QSEE_LOAD) {
		if (copy_from_user(&load, arg, sizeof(load)))
			return -EFAULT;
	} else if (copy_from_user(&query, arg, sizeof(query))) {
		return -EFAULT;
	}
	ret = tulip_qsee_app_request(&app, cmd, &load, &query, ~0ULL);
	if (ret)
		return ret;
	if (!tulip_keymaster(app.name))
		return -EACCES;

	if (ctx->resident)
		return -EBUSY;
	mutex_lock(&ctx->dev->lock);
	if (ctx->dev->offline)
		ret = -ENODEV;
	else
		ret = qcom_scm_qseecom_app_get_id(app.name, &id);
	/* Boot-loaded apps have unknown ELF class, independent of caller ABI. */
	ret = tulip_qsee_query_result(&query, ret, id, 0);
	if (ret == -EEXIST)
		record = tulip_resident_get(ctx->dev, id);
	mutex_unlock(&ctx->dev->lock);
	/* Like Xiaomi, recheck for a competing loader before touching the fd.
	 * A miss needs an authenticated image and common library transport.
	 */
	if (!ret && cmd == TULIP_QSEE_LOAD)
		return tulip_stage_image(&load);
	if (!record)
		return ret;
	if (IS_ERR(record))
		return PTR_ERR(record);
	memcpy(query.name, app.name, sizeof(query.name));
	if (cmd == TULIP_QSEE_LOAD) {
		load.id = id;
		output = &load;
		size = sizeof(load);
		ret = 0;
	} else {
		output = &query;
		size = sizeof(query);
	}
	if (copy_to_user(arg, output, size)) {
		tulip_resident_put(ctx->dev, record);
		return -EFAULT;
	}
	memcpy(ctx->name, app.name, sizeof(ctx->name));
	ctx->resident = record;
	return ret;
}

/* Build a candidate before replacing the file's current slot. DMA addresses
 * are only checked here. The secure call uses its own private TZ allocation.
 */
static int tulip_set_mem(struct tulip_qsee_file *ctx, unsigned int cmd,
			 const union tulip_qsee_request *in)
{
	struct dma_buf_attachment *attachment;
	struct tulip_qsee_window window;
	struct tulip_buffer *b;
	struct sg_table *sgt;
	struct dma_buf *buf;
	int ret;

	if (!ctx->resident)
		return -EINVAL;
	ret = tulip_qsee_window_init(&window, cmd, in, SZ_64K);
	if (ret)
		return ret;
	if (window.fd < 0 || !access_ok(u64_to_user_ptr(window.base), window.length))
		return -EFAULT;
	b = kzalloc(sizeof(*b), GFP_KERNEL);
	if (!b)
		return -ENOMEM;
	tulip_qsee_slot_init(&b->slot);
	ret = tulip_qsee_bind(&b->slot, cmd, in);
	if (ret)
		goto out;
	buf = b->slot.buf;
	if (buf->size > SZ_64K) {
		ret = -E2BIG;
		goto out;
	}
	if ((buf->file->f_mode & (FMODE_READ | FMODE_WRITE)) != (FMODE_READ | FMODE_WRITE)) {
		ret = -EACCES;
		goto out;
	}
	attachment = dma_buf_attach(buf, ctx->dev->scm);
	if (IS_ERR(attachment)) {
		ret = PTR_ERR(attachment);
		goto out;
	}
	b->attachment = attachment;
	sgt = dma_buf_map_attachment_unlocked(attachment, DMA_BIDIRECTIONAL);
	if (IS_ERR(sgt)) {
		ret = PTR_ERR(sgt);
		goto out;
	}
	b->sgt = sgt;
	if (!sgt->sgl || !sgt->nents) {
		ret = -EINVAL;
		goto out;
	}
	/* Protocol 0x1001000 uses 64-bit descriptors regardless of caller ABI. */
	ret = tulip_qsee_check_dma_span(sg_dma_address(sgt->sgl), sg_dma_len(sgt->sgl),
					sgt->nents, window.length, 64);
	if (ret)
		goto out;
	mutex_lock(&ctx->dev->lock);
	if (ctx->dev->offline)
		ret = -ENODEV;
	else {
		swap(ctx->shared, b);
		ctx->version_read = false;
	}
	mutex_unlock(&ctx->dev->lock);
out:
	tulip_buffer_put(b);
	return ret;
}

static int tulip_send(struct tulip_qsee_file *ctx, unsigned int cmd,
		      const union tulip_qsee_request *in)
{
	struct tulip_qsee_device *dev = ctx->dev;
	struct tulip_qsee_offsets offsets;
	struct tulip_qsee_window window;
	struct iosys_map map = {};
	struct dma_buf *buf;
	__le32 request[6];
	__le32 *reply;
	u32 id = 0;
	int ret, end;

	if (!ctx->resident || !ctx->shared)
		return -EINVAL;
	buf = tulip_qsee_acquire(&ctx->shared->slot, &window);
	if (IS_ERR(buf))
		return PTR_ERR(buf);
	ret = tulip_qsee_command(&offsets, &window, cmd, in);
	if (ret)
		goto put;
	if (offsets.request || offsets.response != offsets.request_len ||
	    (offsets.request_len != sizeof(*request) && offsets.request_len != sizeof(request)) ||
	    offsets.response_len != TULIP_KM_WINDOW - offsets.request_len) {
		ret = -EOPNOTSUPP;
		goto put;
	}
	if (offsets.request_len == sizeof(request) && !ctx->version_read) {
		ret = -EPERM;
		goto put;
	}
	ctx->version_read = false;
	reply = kvmalloc(offsets.response_len, GFP_KERNEL);
	if (!reply) {
		ret = -ENOMEM;
		goto put;
	}
	ret = dma_buf_begin_cpu_access(buf, DMA_BIDIRECTIONAL);
	if (ret)
		goto free;
	ret = dma_buf_vmap_unlocked(buf, &map);
	if (ret)
		goto finish;
	iosys_map_memcpy_from(request, &map, 0, offsets.request_len);
	/* SCM constructs the command itself. Userspace can't change a checked
	 * command or supply a target ID or a secure address during the call.
	 */
	mutex_lock(&dev->lock);
	if (dev->offline) {
		ret = -ENODEV;
	} else {
		ret = qcom_scm_qseecom_app_get_id(ctx->name, &id);
		if (!ret && id != READ_ONCE(ctx->resident->id))
			ret = -ESTALE;
		if (!ret) {
			ret = dev->ops.version(id, request, offsets.request_len, reply);
			if (ret == -EPROTO || ret == -ESHUTDOWN)
				WRITE_ONCE(dev->offline, true);
		}
	}
	mutex_unlock(&dev->lock);
	if (!ret)
		iosys_map_memcpy_to(&map, offsets.response, reply, offsets.response_len);
	dma_buf_vunmap_unlocked(buf, &map);
finish:
	end = dma_buf_end_cpu_access(buf, DMA_BIDIRECTIONAL);
	if (!ret)
		ret = end;
	if (!ret && offsets.request_len == sizeof(*request) && !reply[0])
		ctx->version_read = true;
free:
	kvfree_sensitive(reply, offsets.response_len);
put:
	dma_buf_put(buf);
	return ret;
}

static int tulip_dispatch(struct tulip_qsee_file *ctx, unsigned int cmd, void __user *arg)
{
	union tulip_qsee_request in = {};
	bool compat = in_compat_syscall();

	if (cmd == TULIP_QSEE_QUERY || cmd == TULIP_QSEE_LOAD)
		return tulip_lookup(ctx, cmd, arg);
	if (cmd == TULIP_QSEE_UNLOAD) {
		if (!ctx->resident || !READ_ONCE(ctx->resident->id))
			return -EINVAL;
		if (!tulip_keymaster(ctx->name))
			return -EOPNOTSUPP;
		tulip_drop_client(ctx);
		return 0;
	}
	if (cmd == (compat ? TULIP_QSEE_MEM32 : TULIP_QSEE_MEM64) ||
	    cmd == (compat ? TULIP_QSEE_CMD32 : TULIP_QSEE_CMD64)) {
		if (copy_from_user(&in, arg, _IOC_SIZE(cmd)))
			return -EFAULT;
		if (cmd == TULIP_QSEE_MEM32 || cmd == TULIP_QSEE_MEM64)
			return tulip_set_mem(ctx, cmd, &in);
		return tulip_send(ctx, cmd, &in);
	}
	if (cmd == (compat ? TULIP_QSEE_LISTENER32 : TULIP_QSEE_LISTENER64) ||
	    cmd == TULIP_QSEE_RECEIVE || cmd == TULIP_QSEE_RESPOND ||
	    cmd == TULIP_QSEE_UNREGISTER)
		return tulip_listener_ioctl(ctx, cmd, arg);
	if (cmd == (compat ? TULIP_QSEE_MODCMD32(4) : TULIP_QSEE_MODCMD64(4)) ||
	    cmd == (compat ? TULIP_QSEE_MODCMD32(35) : TULIP_QSEE_MODCMD64(35)) ||
	    cmd == (compat ? TULIP_QSEE_MODREPLY32(21) : TULIP_QSEE_MODREPLY64(21)) ||
	    cmd == (compat ? TULIP_QSEE_MODREPLY32(36) : TULIP_QSEE_MODREPLY64(36)))
		return -EOPNOTSUPP;
	return -ENOTTY;
}

static long tulip_ioctl(struct file *file, unsigned int cmd, unsigned long value)
{
	struct tulip_qsee_file *ctx = file->private_data;
	void __user *arg = (void __user *)value;
	int ret;

	if (!tulip_authorized(file))
		return -EACCES;
	if (READ_ONCE(ctx->dev->offline))
		return -ENODEV;
	if (cmd == TULIP_QSEE_VERSION)
		return put_user(TULIP_QSEOS_VERSION_14, (u32 __user *)arg);
	/* Blocking listener commands are serialized by the listener state
	 * machine, not ctx->lock, so receive and respond can overlap.
	 */
	if (cmd == TULIP_QSEE_RECEIVE || cmd == TULIP_QSEE_RESPOND ||
	    cmd == TULIP_QSEE_UNREGISTER) {
		ret = tulip_dispatch(ctx, cmd, arg);
		return ret > 0 ? -EIO : ret;
	}
	if (!mutex_trylock(&ctx->lock))
		return -EBUSY;
	ret = tulip_dispatch(ctx, cmd, arg);
	mutex_unlock(&ctx->lock);
	return ret > 0 ? -EIO : ret;
}

static const struct file_operations tulip_fops = {
	.owner = THIS_MODULE,
	.open = tulip_open,
	.release = tulip_release,
	.unlocked_ioctl = tulip_ioctl,
#ifdef CONFIG_COMPAT
	/* Dispatch checks the exact compat encoding before any variable copy. */
	.compat_ioctl = compat_ptr_ioctl,
#endif
};

static int tulip_probe(struct platform_device *pdev)
{
	const struct qcom_scm_tulip_ops *ops = dev_get_platdata(&pdev->dev);
	struct tulip_qsee_device *dev;
	int ret;

	if (!ops || !ops->version || !ops->listener_register ||
	    !ops->listener_deregister || !ops->listener_response ||
	    !ops->listener_wait || !ops->listener_deliver ||
	    !ops->listener_rearm || !ops->listener_cancel ||
	    !ops->listener_wake ||
	    !pdev->dev.parent ||
	    !of_machine_is_compatible("xiaomi,tulip") ||
	    !of_machine_is_compatible("qcom,sdm636") || !qcom_scm_is_available())
		return -ENODEV;
	dev = kzalloc(sizeof(*dev), GFP_KERNEL);
	if (!dev)
		return -ENOMEM;
	kref_init(&dev->refs);
	dev->scm = get_device(pdev->dev.parent);
	dev->ops = *ops;
	mutex_init(&dev->lock);
	xa_init(&dev->listeners);
	dev->misc.minor = MISC_DYNAMIC_MINOR;
	dev->misc.name = "qseecom";
	dev->misc.fops = &tulip_fops;
	dev->misc.parent = &pdev->dev;
	/* Android ueventd assigns system:drmrpc and the vendor policy label. */
	dev->misc.mode = 0600;
	ret = misc_register(&dev->misc);
	if (ret) {
		kref_put(&dev->refs, tulip_device_free);
		return ret;
	}
	platform_set_drvdata(pdev, dev);
	return 0;
}

static void tulip_shutdown(struct platform_device *pdev)
{
	struct tulip_qsee_device *dev = platform_get_drvdata(pdev);

	mutex_lock(&dev->lock);
	WRITE_ONCE(dev->offline, true);
	mutex_unlock(&dev->lock);
}

static void tulip_remove(struct platform_device *pdev)
{
	struct tulip_qsee_device *dev = platform_get_drvdata(pdev);

	tulip_shutdown(pdev);
	misc_deregister(&dev->misc);
	kref_put(&dev->refs, tulip_device_free);
}

static struct platform_driver tulip_driver = {
	.driver = {
		.name = "tulip-qseecom",
		.suppress_bind_attrs = true,
	},
	.probe = tulip_probe,
	.remove = tulip_remove,
	.shutdown = tulip_shutdown,
};
builtin_platform_driver(tulip_driver);

MODULE_DESCRIPTION("Xiaomi Tulip Android QSEECom interface");
MODULE_IMPORT_NS("DMA_BUF");
MODULE_LICENSE("GPL");
