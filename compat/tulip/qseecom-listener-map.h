/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef TULIP_LISTENER_MAP_H
#define TULIP_LISTENER_MAP_H

#include <linux/fs.h>
#include <linux/scatterlist.h>
#include <linux/sizes.h>
#include "qseecom-listener.h"

/* One transport worker owns these transitions. The worker holds a reference
 * to its device and registry until retirement. Other threads may cancel the
 * listener at any point. Cancellation alone never unmaps the transport.
 */
enum tulip_map_state {
	TULIP_MAP_EMPTY, TULIP_MAP_LOCAL, TULIP_MAP_REGISTERING,
	TULIP_MAP_ACTIVE, TULIP_MAP_DRAINING, TULIP_MAP_RETIRED,
};

struct tulip_listener_map {
	struct tulip_listener *owner;
	struct xarray *registry;
	struct dma_buf_attachment *attachment;
	struct sg_table *sgt;
	enum tulip_map_state state;
	bool in_flight;
	bool cpu_access;
};

/* Called before any handoff, on definitive rejection, or after confirmed
 * deregistration and drain. The worker owns the original reservation ref.
 */
static inline void tulip_map_release(struct tulip_listener_map *m)
{
	struct tulip_listener *l = m->owner;

	tulip_listener_cancel(l);
	if (m->sgt)
		dma_buf_unmap_attachment_unlocked(m->attachment, m->sgt, DMA_BIDIRECTIONAL);
	if (m->attachment)
		dma_buf_detach(l->slot.buf, m->attachment);
	tulip_listener_remove(m->registry, l);
	tulip_listener_put(l);
	*m = (struct tulip_listener_map){ .state = TULIP_MAP_RETIRED };
}

static inline int tulip_map_prepare(struct tulip_listener_map *m, struct xarray *registry,
		struct device *device, unsigned int cmd, const union tulip_qsee_request *in)
{
	struct dma_buf_attachment *attachment;
	struct tulip_listener *l;
	struct dma_buf *buf;
	struct sg_table *sgt;
	__u64 address;
	int ret;

	if (m->state != TULIP_MAP_EMPTY)
		return -EBUSY;
	l = tulip_listener_reserve(registry, cmd, in);
	if (IS_ERR(l))
		return PTR_ERR(l);
	m->owner = l;
	m->registry = registry;
	m->state = TULIP_MAP_LOCAL;
	buf = l->slot.buf;
	if (buf->size > SZ_4M) {
		ret = -E2BIG;
		goto fail;
	}
	if ((buf->file->f_mode & (FMODE_READ | FMODE_WRITE)) != (FMODE_READ | FMODE_WRITE)) {
		ret = -EACCES;
		goto fail;
	}
	attachment = dma_buf_attach(buf, device);
	if (IS_ERR(attachment)) {
		ret = PTR_ERR(attachment);
		goto fail;
	}
	m->attachment = attachment;
	sgt = dma_buf_map_attachment_unlocked(attachment, DMA_BIDIRECTIONAL);
	if (IS_ERR(sgt)) {
		ret = PTR_ERR(sgt);
		goto fail;
	}
	m->sgt = sgt;
	if (!sgt->sgl || !sgt->nents) {
		ret = -EINVAL;
		goto fail;
	}
	address = sg_dma_address(sgt->sgl);
	ret = tulip_qsee_check_dma_span(address, sg_dma_len(sgt->sgl), sgt->nents,
					l->slot.window.length, 32);
	if (ret)
		goto fail;
	/* Preserve the conservative exclusive-end limit until width is known. */
	if (address + l->slot.window.length > (__u32)-1) {
		ret = -EOVERFLOW;
		goto fail;
	}
	return 0;
fail:
	tulip_map_release(m);
	return ret;
}

/* The caller must separately establish secure visibility and cache policy.
 * Geometry and attachment alone never grant permission to hand off a buffer.
 */
static inline int tulip_map_begin_register(struct tulip_listener_map *m)
{
	if (m->state != TULIP_MAP_LOCAL)
		return -EINVAL;
	if (atomic_read(&m->owner->state) == TULIP_STOPPED)
		return -ENODEV;
	m->state = TULIP_MAP_REGISTERING;
	return 0;
}

/* Call only on a definitive response. A lost response leaves REGISTERING
 * pinned. A cancelled but accepted listener still needs deregistration.
 */
static inline int tulip_map_registered(struct tulip_listener_map *m, bool accepted)
{
	int ret;

	if (m->state != TULIP_MAP_REGISTERING)
		return -EINVAL;
	if (!accepted) {
		tulip_map_release(m);
		return -EACCES;
	}
	ret = tulip_listener_activate(m->owner);
	m->state = ret ? TULIP_MAP_DRAINING : TULIP_MAP_ACTIVE;
	return ret;
}

/* Called once the worker has established device completion. Close the CPU
 * interval only after the listener has stopped using the shared bytes.
 */
static inline int tulip_map_end_cpu(struct tulip_listener_map *m)
{
	int ret;

	if (!m->cpu_access)
		return -EINVAL;
	ret = dma_buf_end_cpu_access(m->owner->slot.buf, DMA_BIDIRECTIONAL);
	m->cpu_access = false;
	if (ret) {
		tulip_listener_cancel(m->owner);
		m->state = TULIP_MAP_DRAINING;
	}
	return ret;
}

static inline int tulip_map_post(struct tulip_listener_map *m)
{
	int ret;

	if (m->state != TULIP_MAP_ACTIVE)
		return -ENODEV;
	if (m->in_flight)
		return -EBUSY;
	ret = tulip_listener_post(m->owner);
	if (ret)
		return ret;
	m->in_flight = true;
	return 0;
}

/* The app-send SCM return tells us TZ has filled the listener window. Begin
 * CPU access only after that event, before receive returns to userspace.
 */
static inline int tulip_map_begin_cpu(struct tulip_listener_map *m)
{
	int ret;

	if (m->state != TULIP_MAP_ACTIVE || !m->in_flight || m->cpu_access)
		return -EINVAL;
	ret = dma_buf_begin_cpu_access(m->owner->slot.buf, DMA_BIDIRECTIONAL);
	if (ret) {
		tulip_listener_cancel(m->owner);
		m->state = TULIP_MAP_DRAINING;
		return ret;
	}
	m->cpu_access = true;
	if (atomic_read(&m->owner->state) == TULIP_STOPPED) {
		ret = tulip_map_end_cpu(m);
		m->state = TULIP_MAP_DRAINING;
		return ret ?: -ENODEV;
	}
	return 0;
}

/* Worker consumes the reply, then flushes before any transport resume.
 * Interrupted waits keep the same interval open. The worker must abort a
 * cancelled transfer and drain CPU users before completing it.
 */
static inline int tulip_map_take_reply(struct tulip_listener_map *m)
{
	int ret;

	if (m->state != TULIP_MAP_ACTIVE || !m->in_flight || !m->cpu_access)
		return -EINVAL;
	ret = tulip_listener_wait(m->owner, true);
	if (ret)
		return ret;
	ret = tulip_map_end_cpu(m);
	if (!ret && atomic_read(&m->owner->state) == TULIP_STOPPED)
		return -ENODEV;
	return ret;
}

/* Only after transport completion, including any cancelled operation. */
static inline int tulip_map_complete(struct tulip_listener_map *m)
{
	int ret;

	if (!m->in_flight)
		return -EINVAL;
	if (m->cpu_access) {
		if (m->state != TULIP_MAP_DRAINING)
			return -EBUSY;
		ret = tulip_map_end_cpu(m);
		if (ret)
			return ret;
	}
	ret = tulip_listener_finish(m->owner);
	if (!ret || ret == -ENODEV)
		m->in_flight = false;
	return ret;
}

static inline int tulip_map_stop(struct tulip_listener_map *m)
{
	if (!m->owner)
		return -EINVAL;
	tulip_listener_cancel(m->owner);
	if (m->state == TULIP_MAP_LOCAL) {
		tulip_map_release(m);
		return 0;
	}
	if (m->state == TULIP_MAP_REGISTERING)
		return -EINPROGRESS;
	m->state = TULIP_MAP_DRAINING;
	return m->in_flight ? -EBUSY : 0;
}

static inline int tulip_map_deregistered(struct tulip_listener_map *m, int result)
{
	if (m->state != TULIP_MAP_DRAINING)
		return -EINVAL;
	if (m->in_flight || m->cpu_access)
		return -EBUSY;
	if (result)
		return result < 0 ? result : -EIO;
	tulip_map_release(m);
	return 0;
}
#endif
