// SPDX-License-Identifier: GPL-2.0-only
/* Built only into the disposable QEMU guest. No device or ioctl is exposed. */
#include <linux/fdtable.h>
#include <linux/file.h>
#include <linux/init.h>
#include <linux/kthread.h>
#include <linux/miscdevice.h>
#include <linux/reboot.h>
#include <linux/sched/signal.h>
#include <linux/task_work.h>
#include "qseecom-listener.h"
#include "tulip-accounting.h"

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

static struct tulip_qsee_device accounting;
static DECLARE_COMPLETION(release_start);
static DECLARE_COMPLETION(release_ready);
static DECLARE_COMPLETION(release_done);

static int release_client(void *arg)
{
	complete(&release_ready);
	wait_for_completion(&release_start);
	tulip_resident_put(&accounting, arg);
	kthread_complete_and_exit(&release_done, 0);
}

static int __init check_residents(void)
{
	struct tulip_resident *app, *peer, *other, *full, *reused;
	struct task_struct *first, *second;
	bool ready;

	mutex_init(&accounting.lock);
	mutex_lock(&accounting.lock);
	app = tulip_resident_get(&accounting, 17);
	peer = tulip_resident_get(&accounting, 17);
	other = tulip_resident_get(&accounting, 18);
	full = tulip_resident_get(&accounting, 19);
	mutex_unlock(&accounting.lock);
	CHECK(!IS_ERR(app) && app == peer && app->clients == 2);
	CHECK(!IS_ERR(other) && other != app && PTR_ERR_OR_ZERO(full) == -EBUSY);
	first = kthread_run(release_client, app, "tulip-client-a");
	CHECK(!IS_ERR(first));
	second = kthread_run(release_client, peer, "tulip-client-b");
	ready = !IS_ERR(second) && wait_for_completion_timeout(&release_ready, 2 * HZ) &&
		wait_for_completion_timeout(&release_ready, 2 * HZ);
	complete_all(&release_start);
	CHECK(wait_for_completion_timeout(&release_done, 2 * HZ));
	CHECK(ready && wait_for_completion_timeout(&release_done, 2 * HZ));
	CHECK(!app->clients && !app->id && other->id == 18 && other->clients == 1);
	mutex_lock(&accounting.lock);
	reused = tulip_resident_get(&accounting, 19);
	mutex_unlock(&accounting.lock);
	CHECK(reused == app && reused->id == 19 && reused->clients == 1);
	tulip_resident_put(&accounting, reused);
	tulip_resident_put(&accounting, other);
	CHECK(!other->clients && !other->id && !app->clients && !app->id);
	pr_info("TULIP-BUFFER: PASS concurrent resident release and reuse\n");
	return 0;
}

struct waiter {
	struct tulip_listener *listener;
	struct completion done;
	bool started;
	bool reply;
	int result;
};

static struct waiter rx, tx;

static int wait_thread(void *arg)
{
	struct waiter *w = arg;

	allow_signal(SIGUSR1);
	w->result = tulip_listener_wait(w->listener, w->reply);
	tulip_listener_put(w->listener);
	kthread_complete_and_exit(&w->done, 0);
}

static struct task_struct *start_waiter(struct waiter *w, struct tulip_listener *l, bool reply)
{
	struct task_struct *task;

	init_completion(&w->done);
	w->listener = l;
	w->reply = reply;
	refcount_inc(&l->refs);
	task = kthread_run(wait_thread, w, "tulip-wait");
	if (IS_ERR(task))
		tulip_listener_put(l);
	else
		w->started = true;
	return task;
}

static bool join_waiter(struct waiter *w, int expected)
{
	if (!wait_for_completion_timeout(&w->done, 2 * HZ))
		return false;
	w->started = false;
	return w->result == expected;
}

static void drain_waiter(struct waiter *w)
{
	if (w->started) {
		tulip_listener_cancel(w->listener);
		wait_for_completion(&w->done);
		w->started = false;
	}
}

static int __init check_listeners(void)
{
	DEFINE_XARRAY(registry);
	struct tulip_listener *first, *other, *current_owner, *pending;
	struct task_struct *receiver;
	union tulip_qsee_request r = {};
	struct dma_buf *buf = test_export(4096);
	int fd;

	CHECK(!IS_ERR(buf));
	fd = export_fd(buf);
	CHECK(fd >= 0);
	r.listener64 = (struct tulip_qsee_listener64){
		.id = 42, .base = 0x100000000ULL, .length = 4096, .fd = fd,
	};
	first = tulip_listener_reserve(&registry, TULIP_QSEE_LISTENER64, &r);
	CHECK(!IS_ERR(first));
	CHECK(!tulip_listener_get(&registry, 42));
	CHECK(tulip_listener_post(first) == -EBUSY);
	CHECK(tulip_listener_wait(first, false) == -EAGAIN);
	CHECK(PTR_ERR_OR_ZERO(tulip_listener_reserve(&registry, TULIP_QSEE_LISTENER64, &r)) == -EBUSY);
	tulip_listener_cancel(first);
	CHECK(tulip_listener_activate(first) == -ENODEV);
	tulip_listener_remove(&registry, first);
	tulip_listener_put(first);
	CHECK(file_count(buf->file) == 2);
	first = tulip_listener_reserve(&registry, TULIP_QSEE_LISTENER64, &r);
	CHECK(!IS_ERR(first) && !tulip_listener_activate(first));
	CHECK(tulip_listener_activate(first) == -EBUSY);
	CHECK(PTR_ERR_OR_ZERO(tulip_listener_reserve(&registry, TULIP_QSEE_LISTENER64, &r)) == -EBUSY);
	CHECK(file_count(buf->file) == 3);
	pr_info("TULIP-BUFFER: PASS registration reservation, rollback and activation\n");
	r.listener32 = (struct tulip_qsee_listener32){
		.id = 43, .base = 0x20000, .length = 4096, .fd = fd,
	};
	other = tulip_listener_reserve(&registry, TULIP_QSEE_LISTENER32, &r);
	CHECK(!IS_ERR(other) && !tulip_listener_activate(other));
	pending = tulip_listener_get(&registry, 42);
	CHECK(pending == first);
	CHECK(!tulip_listener_post(pending));
	CHECK(tulip_listener_post(pending) == -EBUSY);
	CHECK(tulip_listener_reply(first) == -EBUSY);
	CHECK(!tulip_listener_wait(first, false));
	CHECK(tulip_listener_reply(other) == -EBUSY);
	CHECK(!tulip_listener_reply(first));
	CHECK(tulip_listener_reply(first) == -EBUSY);
	CHECK(!tulip_listener_wait(pending, true));
	CHECK(tulip_listener_post(pending) == -EBUSY);
	CHECK(!tulip_listener_finish(pending));
	pr_info("TULIP-BUFFER: PASS exclusive listener IDs and routed replies\n");

	receiver = start_waiter(&rx, other, false);
	CHECK(!IS_ERR(receiver));
	for (int i = 0; i < 100 && !waitqueue_active(&other->wait); i++)
		schedule_timeout_uninterruptible(1);
	CHECK(waitqueue_active(&other->wait));
	CHECK(!send_sig(SIGUSR1, receiver, 1));
	CHECK(join_waiter(&rx, -ERESTARTSYS));
	CHECK(!tulip_listener_post(other));
	CHECK(!tulip_listener_wait(other, false));
	CHECK(!tulip_listener_reply(other));
	CHECK(!tulip_listener_wait(other, true));
	CHECK(!tulip_listener_finish(other));
	pr_info("TULIP-BUFFER: PASS interrupted receive and retry\n");

	CHECK(!IS_ERR(start_waiter(&rx, first, false)));
	CHECK(!IS_ERR(start_waiter(&tx, first, false)));
	for (int i = 0; i < 2; i++) {
		CHECK(!tulip_listener_post(first));
		for (int j = 0; j < 100 && atomic_read(&first->state) != TULIP_DELIVERED; j++)
			schedule_timeout_uninterruptible(1);
		CHECK(!tulip_listener_reply(first));
		CHECK(!tulip_listener_wait(first, true));
		CHECK(!tulip_listener_finish(first));
	}
	CHECK(join_waiter(&rx, 0) && join_waiter(&tx, 0));
	pr_info("TULIP-BUFFER: PASS competing receivers consume two separate requests\n");

	CHECK(!tulip_listener_post(first));
	CHECK(!tulip_listener_wait(first, false));
	CHECK(!IS_ERR(start_waiter(&tx, first, true)));
	CHECK(!IS_ERR(start_waiter(&rx, other, false)));
	for (int i = 0; i < 100 && (!waitqueue_active(&first->wait) ||
	     !waitqueue_active(&other->wait)); i++)
		schedule_timeout_uninterruptible(1);
	CHECK(waitqueue_active(&first->wait) && waitqueue_active(&other->wait));
	tulip_listener_cancel(first);
	CHECK(!tulip_listener_get(&registry, 42));
	r.listener32.id = 42;
	CHECK(PTR_ERR_OR_ZERO(tulip_listener_reserve(&registry, TULIP_QSEE_LISTENER32, &r)) == -EBUSY);
	CHECK(join_waiter(&tx, -ENODEV));
	CHECK(!completion_done(&rx.done));
	tulip_listener_remove(&registry, other);
	CHECK(join_waiter(&rx, -ENODEV));
	tulip_listener_put(other);
	tulip_listener_remove(&registry, first);
	CHECK(!tulip_listener_get(&registry, 42));
	current_owner = tulip_listener_reserve(&registry, TULIP_QSEE_LISTENER32, &r);
	CHECK(!IS_ERR(current_owner) && !tulip_listener_activate(current_owner));
	tulip_listener_remove(&registry, first);
	tulip_listener_put(first);
	CHECK(tulip_listener_reply(pending) == -ENODEV);
	tulip_listener_put(pending);
	pending = tulip_listener_get(&registry, 42);
	CHECK(pending == current_owner);
	CHECK(!tulip_listener_post(pending));
	CHECK(!tulip_listener_wait(current_owner, false));
	CHECK(!tulip_listener_reply(current_owner));
	CHECK(!tulip_listener_wait(pending, true));
	tulip_listener_cancel(current_owner);
	CHECK(tulip_listener_finish(pending) == -ENODEV);
	CHECK(tulip_listener_post(pending) == -ENODEV);
	pr_info("TULIP-BUFFER: PASS window held through resume and cancellation\n");
	tulip_listener_put(pending);
	tulip_listener_remove(&registry, current_owner);
	tulip_listener_put(current_owner);
	CHECK(xa_empty(&registry));
	xa_destroy(&registry);
	CHECK(!close_fd(fd));
	CHECK(file_count(buf->file) == 1);
	dma_buf_put(buf);
	task_work_run();
	flush_delayed_fput();
	CHECK(atomic_read(&releases) == 3);
	pr_info("TULIP-BUFFER: PASS cancellation of blocked receive and reply, safe ID reuse\n");
	return 0;
}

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
	/* PID 1 has no return to userspace before this test powers off. */
	task_work_run();
	flush_delayed_fput();
	CHECK(atomic_read(&releases) == 2);
	pr_info("TULIP-BUFFER: PASS listener isolation and exact release counts\n");
	return 0;
}

static int __init run_buffer_checks(void)
{
	if (!check_residents() && !check_buffers() && !check_listeners())
		pr_info("TULIP-BUFFER: OK\n");
	drain_waiter(&tx);
	drain_waiter(&rx);
	kernel_power_off();
	return 0;
}
late_initcall_sync(run_buffer_checks);
