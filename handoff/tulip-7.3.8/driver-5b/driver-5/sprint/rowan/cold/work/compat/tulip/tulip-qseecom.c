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
#include <linux/uaccess.h>
#include <linux/user_namespace.h>

#include "qseecom-buffer.h"
#include "qseecom-image.h"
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
	/* The ID is stable while referenced. Recheck this file's exact name. */
	struct tulip_resident *resident;
	char name[sizeof_field(struct tulip_qsee_query, name)];
	struct tulip_buffer *shared;
	bool version_read;
};

static void tulip_device_free(struct kref *refs)
{
	struct tulip_qsee_device *dev = container_of(refs, struct tulip_qsee_device, refs);

	put_device(dev->scm);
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
	ctx->name[0] = '\0';
	ctx->version_read = false;
}

static int tulip_release(struct inode *inode, struct file *file)
{
	struct tulip_qsee_file *ctx = file->private_data;

	tulip_drop_client(ctx);
	kref_put(&ctx->dev->refs, tulip_device_free);
	kfree(ctx);
	return 0;
}

static bool tulip_keymaster(const char *name)
{
	return !strcmp(name, "keymaster") || !strcmp(name, "keymaster64");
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
		if (!ret && id != ctx->resident->id)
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
		if (!ctx->resident || !ctx->resident->id)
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
	    cmd == (compat ? TULIP_QSEE_MODCMD32(4) : TULIP_QSEE_MODCMD64(4)) ||
	    cmd == (compat ? TULIP_QSEE_MODCMD32(35) : TULIP_QSEE_MODCMD64(35)) ||
	    cmd == (compat ? TULIP_QSEE_MODREPLY32(21) : TULIP_QSEE_MODREPLY64(21)) ||
	    cmd == (compat ? TULIP_QSEE_MODREPLY32(36) : TULIP_QSEE_MODREPLY64(36)) ||
	    cmd == TULIP_QSEE_RECEIVE || cmd == TULIP_QSEE_RESPOND ||
	    cmd == TULIP_QSEE_UNREGISTER)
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

	if (!ops || !ops->version || !pdev->dev.parent ||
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
