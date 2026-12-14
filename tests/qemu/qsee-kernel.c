// SPDX-License-Identifier: GPL-2.0-only
/* Built only into the disposable QEMU guest. No device or ioctl is exposed. */
#include <linux/fdtable.h>
#include <linux/file.h>
#include <linux/init.h>
#include <linux/reboot.h>
#include "qseecom-buffer.h"

static struct sg_table *test_map(struct dma_buf_attachment *a, enum dma_data_direction dir)
{
	return ERR_PTR(-EOPNOTSUPP);
}

static void test_unmap(struct dma_buf_attachment *a, struct sg_table *sg,
		       enum dma_data_direction dir)
{
}

static void test_release(struct dma_buf *buf)
{
	atomic_inc((atomic_t *)buf->priv);
}

static const struct dma_buf_ops test_ops = {
	.map_dma_buf = test_map,
	.unmap_dma_buf = test_unmap,
	.release = test_release,
};
static atomic_t releases = ATOMIC_INIT(0);

static struct dma_buf *test_export(size_t size)
{
	DEFINE_DMA_BUF_EXPORT_INFO(info);

	info.size = size;
	info.flags = O_RDWR;
	info.ops = &test_ops;
	info.priv = &releases;
	return dma_buf_export(&info);
}

/* Keep an independent test reference to audit each file's exact refcount. */
static int export_fd(struct dma_buf *buf)
{
	int fd;

	get_dma_buf(buf);
	fd = dma_buf_fd(buf, O_CLOEXEC);
	if (fd < 0)
		dma_buf_put(buf);
	return fd;
}

#define CHECK(expr) do { if (!(expr)) { \
	pr_err("TULIP-BUFFER: FAIL line %d: %s\n", __LINE__, #expr); \
	return -EINVAL; \
} } while (0)

static int __init check_buffers(void)
{
	struct tulip_qsee_slot first, second, listener;
	struct tulip_qsee_window w;
	struct tulip_qsee_offsets offsets;
	struct tulip_qsee_load load = {
		.name = "keymaster64", .mdt_len = 256, .image_len = 4096, .elf_class = 2,
	};
	struct tulip_qsee_app app;
	union tulip_qsee_request r = {};
	struct dma_buf *a, *b, *pending, *image, *other;
	int fd, reused;

	tulip_qsee_slot_init(&first);
	tulip_qsee_slot_init(&second);
	tulip_qsee_slot_init(&listener);
	CHECK(PTR_ERR_OR_ZERO(tulip_qsee_acquire(&first, &w)) == -ENODATA);
	a = test_export(0xb000);
	CHECK(!IS_ERR(a));
	fd = export_fd(a);
	CHECK(fd >= 0);
	r.mem64 = (struct tulip_qsee_mem64){ .base = 0x100000000ULL, .length = 0xa080, .fd = fd };
	CHECK(!tulip_qsee_bind(&first, TULIP_QSEE_MEM64, &r));
	r.mem32 = (struct tulip_qsee_mem32){ .base = 0x10000, .length = 0xa080, .fd = fd };
	CHECK(!tulip_qsee_bind(&second, TULIP_QSEE_MEM32, &r));
	CHECK(file_count(a->file) == 4);
	pending = tulip_qsee_acquire(&first, &w);
	CHECK(pending == a && w.fd == -1 && w.bits == 64);
	r.cmd64 = (struct tulip_qsee_cmd64){
		.request = w.base, .request_len = 0x80,
		.response = w.base + 0x80, .response_len = 0xa000,
	};
	CHECK(!tulip_qsee_command(&offsets, &w, TULIP_QSEE_CMD64, &r));
	r.cmd64.response++;
	CHECK(tulip_qsee_command(&offsets, &w, TULIP_QSEE_CMD64, &r) == -EINVAL);
	CHECK(!close_fd(fd));
	CHECK(file_count(a->file) == 4);
	CHECK(PTR_ERR_OR_ZERO(tulip_qsee_import(fd, 1)) == -EBADF);
	pr_info("TULIP-BUFFER: PASS two clients and bounded window\n");

	b = test_export(4096);
	CHECK(!IS_ERR(b));
	reused = export_fd(b);
	CHECK(reused == fd);
	load.fd = reused;
	image = tulip_qsee_import_image(&app, &load);
	CHECK(image == b && app.fd == -1 && app.image_len == 4096);
	load.image_len++;
	CHECK(PTR_ERR_OR_ZERO(tulip_qsee_import_image(&app, &load)) == -EINVAL);
	CHECK(app.image_len == 4096 && file_count(b->file) == 3);
	r.mem64 = (struct tulip_qsee_mem64){ .base = 0x200000000ULL, .length = 4097, .fd = reused };
	CHECK(tulip_qsee_bind(&first, TULIP_QSEE_MEM64, &r) == -EINVAL);
	other = tulip_qsee_acquire(&first, &w);
	CHECK(other == a && w.length == 0xa080);
	dma_buf_put(other);
	r.mem64.length = 4096;
	CHECK(!tulip_qsee_bind(&first, TULIP_QSEE_MEM64, &r));
	CHECK(file_count(b->file) == 4 && file_count(a->file) == 3);
	dma_buf_put(image);
	pr_info("TULIP-BUFFER: PASS fd reuse, independent image and atomic replacement\n");

	r.listener32 = (struct tulip_qsee_listener32){
		.id = 7, .base = 0x30000, .length = 4096, .fd = reused,
	};
	CHECK(!tulip_qsee_bind(&listener, TULIP_QSEE_LISTENER32, &r));
	CHECK(tulip_qsee_bind(&listener, TULIP_QSEE_LISTENER32, &r) == -EBUSY);
	CHECK(tulip_qsee_bind(&first, TULIP_QSEE_LISTENER32, &r) == -EBUSY);
	tulip_qsee_close(&first);
	tulip_qsee_close(&first);
	CHECK(PTR_ERR_OR_ZERO(tulip_qsee_acquire(&first, &w)) == -ESHUTDOWN);
	CHECK(tulip_qsee_bind(&first, TULIP_QSEE_LISTENER32, &r) == -ESHUTDOWN);
	CHECK(!close_fd(reused));
	CHECK(file_count(b->file) == 2);
	other = tulip_qsee_acquire(&listener, &w);
	CHECK(other == b && w.listener == 7);
	CHECK(tulip_qsee_command(&offsets, &w, TULIP_QSEE_CMD32, &r) == -EINVAL);
	dma_buf_put(other);
	tulip_qsee_close(&listener);
	other = tulip_qsee_acquire(&second, &w);
	CHECK(other == a && w.bits == 32 && w.base == 0x10000);
	tulip_qsee_close(&second);
	dma_buf_put(other);
	CHECK(file_count(pending->file) == 2);
	dma_buf_put(pending);
	CHECK(file_count(a->file) == 1 && file_count(b->file) == 1);
	dma_buf_put(a);
	dma_buf_put(b);
	flush_delayed_fput();
	CHECK(atomic_read(&releases) == 2);
	pr_info("TULIP-BUFFER: PASS listener isolation and exact release counts\n");
	return 0;
}

static int __init run_buffer_checks(void)
{
	if (!check_buffers())
		pr_info("TULIP-BUFFER: OK\n");
	kernel_power_off();
	return 0;
}
late_initcall_sync(run_buffer_checks);
