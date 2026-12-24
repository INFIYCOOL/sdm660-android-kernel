/* SPDX-License-Identifier: GPL-2.0-only */
/*
 * Tulip 4.19 QSEECom request translation for native and compat processes.
 * All inputs are already copied into local storage. Addresses here are
 * userspace offsets into a registered mapping, never trusted DMA addresses.
 * No device registration or secure calls are performed by these helpers.
 */
#ifndef TULIP_QSEECOM_ABI_H
#define TULIP_QSEECOM_ABI_H

#include <linux/errno.h>
#include <linux/ioctl.h>
#include <linux/types.h>

#define TULIP_QSEE_MAGIC 0x97
/* Userspace API revision, distinct from SCM feature 10. */
#define TULIP_QSEOS_VERSION_14 0x14

struct tulip_qsee_listener32 {
	__u32 id;
	__s32 fd;
	__u32 base, length;
};

struct tulip_qsee_listener64 {
	__u32 id;
	__s32 fd;
	__aligned_u64 base;
	__u32 length, pad;
};

struct tulip_qsee_mem32 {
	__s32 fd;
	__u32 base, length;
};

struct tulip_qsee_mem64 {
	__s32 fd;
	__u32 pad;
	__aligned_u64 base;
	__u32 length, tail;
};

struct tulip_qsee_cmd32 {
	__u32 request, request_len, response, response_len;
};

struct tulip_qsee_cmd64 {
	__aligned_u64 request;
	__u32 request_len, pad;
	__aligned_u64 response;
	__u32 response_len, tail;
};

struct tulip_qsee_load {
	__u32 mdt_len, image_len;
	__s32 fd;
	char name[64];
	__u32 elf_class, id;
};

struct tulip_qsee_query {
	char name[64];
	__u32 id, elf_class;
};

/*
 * Translate qcom_scm_qseecom_app_get_id() into Xiaomi's APP_LOADED_QUERY
 * convention. Pass a private, already validated query and a zero-initialized
 * lookup ID. The class comes from the kernel's app record, or 0 if unknown.
 * Only -EEXIST authorizes copyout. The caller must first hold an app
 * reference and undo it on copy_to_user() failure (return -EFAULT).
 */
static inline int tulip_qsee_query_result(struct tulip_qsee_query *query,
		int status, __u32 id, __u32 registered_class)
{
	if (status == -ENOENT || (!status && !id))
		return 0;
	/* A transport error must never look like a resident app. */
	if (status == -EEXIST || status > 0)
		return -EIO;
	if (status)
		return status;
	if (!query || registered_class > 2)
		return -EINVAL;
	query->id = id;
	query->elf_class = registered_class;
	return -EEXIST;
}

#define TULIP_QSEE_RW(n, type) _IOWR(TULIP_QSEE_MAGIC, n, type)
#define TULIP_QSEE_LISTENER32 TULIP_QSEE_RW(1, struct tulip_qsee_listener32)
#define TULIP_QSEE_LISTENER64 TULIP_QSEE_RW(1, struct tulip_qsee_listener64)
#define TULIP_QSEE_UNREGISTER _IO(TULIP_QSEE_MAGIC, 2)
#define TULIP_QSEE_CMD32 TULIP_QSEE_RW(3, struct tulip_qsee_cmd32)
#define TULIP_QSEE_CMD64 TULIP_QSEE_RW(3, struct tulip_qsee_cmd64)
#define TULIP_QSEE_RECEIVE _IO(TULIP_QSEE_MAGIC, 5)
#define TULIP_QSEE_RESPOND _IO(TULIP_QSEE_MAGIC, 6)
#define TULIP_QSEE_LOAD TULIP_QSEE_RW(7, struct tulip_qsee_load)
#define TULIP_QSEE_MEM32 TULIP_QSEE_RW(8, struct tulip_qsee_mem32)
#define TULIP_QSEE_MEM64 TULIP_QSEE_RW(8, struct tulip_qsee_mem64)
#define TULIP_QSEE_UNLOAD _IO(TULIP_QSEE_MAGIC, 9)
#define TULIP_QSEE_VERSION TULIP_QSEE_RW(10, __u32)
#define TULIP_QSEE_QUERY TULIP_QSEE_RW(15, struct tulip_qsee_query)

/* Keep lookup names distinct. Never use these bytes as a filesystem path.
 * Only copy the defined input fields, ignoring caller-supplied output IDs. */
struct tulip_qsee_app {
	char name[64];
	__s32 fd;
	__u32 mdt_len, image_len, elf_class;
};

static inline int tulip_qsee_app_request(struct tulip_qsee_app *out, unsigned int cmd,
		const struct tulip_qsee_load *load, const struct tulip_qsee_query *query,
		__u64 pinned_size)
{
	struct tulip_qsee_app app = { .fd = -1 };
	const char *name;
	unsigned int i;

	if (cmd == TULIP_QSEE_QUERY) {
		if (!query)
			return -EINVAL;
		name = query->name;
	} else if (cmd == TULIP_QSEE_LOAD) {
		/* The combined image already includes the MDT. The trusted
		 * app's ELF class is independent of the calling process. */
		if (!load || load->fd < 0 || !load->mdt_len ||
		    load->mdt_len > load->image_len || load->image_len > pinned_size ||
		    (load->elf_class != 1 && load->elf_class != 2))
			return -EINVAL;
		name = load->name;
		app.fd = load->fd;
		app.mdt_len = load->mdt_len;
		app.image_len = load->image_len;
		app.elf_class = load->elf_class;
	} else {
		return -ENOTTY;
	}
	for (i = 0; i < sizeof(app.name) && name[i]; i++)
		app.name[i] = name[i];
	if (!i || i == sizeof(app.name))
		return -EINVAL;
	*out = app;
	return 0;
}

struct tulip_qsee_window {
	__u64 base;
	__u32 length;
	__s32 fd;
	__u32 listener;
	unsigned int bits;
};

/*
 * Preflight a single-address transport after DMA mapping. Use the mapped
 * entry count and device-visible span, never the userspace virtual base.
 * Address width comes from the transport, independently of the caller ABI.
 * This checks geometry only. The transport must separately establish that
 * secure world can access this mapping for the lifetime of the operation.
 */
static inline int tulip_qsee_check_dma_span(__u64 address, __u64 mapped_len,
		unsigned int nents, __u32 logical_len, unsigned int address_bits)
{
	__u64 limit;

	if (!logical_len || !nents || (address_bits != 32 && address_bits != 64))
		return -EINVAL;
	if (nents != 1)
		return -EOPNOTSUPP;
	if (mapped_len < logical_len)
		return -EINVAL;
	limit = address_bits == 32 ? (__u32)-1 : (__u64)-1;
	/* Inclusive last byte. Subtraction avoids wrapping at either limit. */
	if (address > limit || logical_len - 1 > limit - address)
		return -EOVERFLOW;
	return 0;
}

struct tulip_qsee_offsets {
	__u32 request, request_len, response, response_len;
};

union tulip_qsee_request {
	struct tulip_qsee_mem32 mem32;
	struct tulip_qsee_mem64 mem64;
	struct tulip_qsee_listener32 listener32;
	struct tulip_qsee_listener64 listener64;
	struct tulip_qsee_cmd32 cmd32;
	struct tulip_qsee_cmd64 cmd64;
};

/* The caller supplies the actual size of the pinned DMA-BUF. */
static inline int tulip_qsee_window_init(struct tulip_qsee_window *out,
		unsigned int cmd, const union tulip_qsee_request *in, __u64 size)
{
	struct tulip_qsee_window w = { 0 };
	__u64 limit;

	switch (cmd) {
	case TULIP_QSEE_MEM32:
		w.bits = 32;
		w.fd = in->mem32.fd;
		w.base = in->mem32.base;
		w.length = in->mem32.length;
		break;
	case TULIP_QSEE_MEM64:
		w.bits = 64;
		w.fd = in->mem64.fd;
		w.base = in->mem64.base;
		w.length = in->mem64.length;
		break;
	case TULIP_QSEE_LISTENER32:
		w.bits = 32;
		w.listener = in->listener32.id;
		w.fd = in->listener32.fd;
		w.base = in->listener32.base;
		w.length = in->listener32.length;
		break;
	case TULIP_QSEE_LISTENER64:
		w.bits = 64;
		w.listener = in->listener64.id;
		w.fd = in->listener64.fd;
		w.base = in->listener64.base;
		w.length = in->listener64.length;
		break;
	default:
		return -ENOTTY;
	}
	limit = w.bits == 32 ? (__u32)-1 : (__u64)-1;
	if (w.fd < 0 || !w.base || !w.length || w.length > size || w.base > limit - w.length)
		return -EINVAL;
	if ((cmd == TULIP_QSEE_LISTENER32 || cmd == TULIP_QSEE_LISTENER64) && !w.listener)
		return -EINVAL;
	*out = w;
	return 0;
}

/* Validate before narrowing either offset. No pointer addition can wrap. */
static inline int tulip_qsee_command(struct tulip_qsee_offsets *out,
		const struct tulip_qsee_window *w, unsigned int cmd,
		const union tulip_qsee_request *in)
{
	__u64 req, rsp;
	__u32 n, m;

	if (!w->length || w->listener)
		return -EINVAL;
	if (cmd == TULIP_QSEE_CMD32 && w->bits == 32) {
		req = in->cmd32.request;
		rsp = in->cmd32.response;
		n = in->cmd32.request_len;
		m = in->cmd32.response_len;
	} else if (cmd == TULIP_QSEE_CMD64 && w->bits == 64) {
		req = in->cmd64.request;
		rsp = in->cmd64.response;
		n = in->cmd64.request_len;
		m = in->cmd64.response_len;
	} else {
		return -ENOTTY;
	}
	if (!n || n > w->length || m > w->length - n || req < w->base || rsp < w->base)
		return -EINVAL;
	req -= w->base;
	rsp -= w->base;
	if (req > w->length - n || rsp >= w->length || rsp > w->length - m)
		return -EINVAL;
	*out = (struct tulip_qsee_offsets){ req, n, rsp, m };
	return 0;
}
#endif
