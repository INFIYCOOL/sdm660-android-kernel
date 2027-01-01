/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef TULIP_QSEECOM_LISTENER_H
#define TULIP_QSEECOM_LISTENER_H

#include <linux/refcount.h>
#include <linux/sched.h>
#include <linux/slab.h>
#include <linux/wait.h>
#include <linux/xarray.h>
#include "qseecom-buffer.h"

/*
 * Host-side routing of one outstanding transaction per listener. No SCM
 * calls here. The transport must serialize registration and deregistration
 * with secure world, and finish DMA before retiring the corresponding slot.
 */
enum tulip_listener_state {
	TULIP_REGISTERING, TULIP_IDLE, TULIP_READY, TULIP_DELIVERED,
	TULIP_REPLIED, TULIP_RESUMING, TULIP_STOPPED,
	TULIP_CLAIMED,
};

struct tulip_listener {
	struct tulip_qsee_slot slot;
	refcount_t refs;
	wait_queue_head_t wait;
	atomic_t state;
	u32 id;
};

static inline void tulip_listener_put(struct tulip_listener *l)
{
	if (refcount_dec_and_test(&l->refs)) {
		tulip_qsee_close(&l->slot);
		kfree(l);
	}
}

/* Reserve the ID but keep the listener unreachable until registration is
 * accepted. Registry and registering file each hold one reference.
 */
static inline struct tulip_listener *
tulip_listener_reserve(struct xarray *registry, unsigned int cmd,
		   const union tulip_qsee_request *in)
{
	struct tulip_listener *l;
	int ret;

	if (cmd != TULIP_QSEE_LISTENER32 && cmd != TULIP_QSEE_LISTENER64)
		return ERR_PTR(-ENOTTY);
	l = kzalloc(sizeof(*l), GFP_KERNEL);
	if (!l)
		return ERR_PTR(-ENOMEM);
	tulip_qsee_slot_init(&l->slot);
	init_waitqueue_head(&l->wait);
	atomic_set(&l->state, TULIP_REGISTERING);
	ret = tulip_qsee_bind(&l->slot, cmd, in);
	if (ret)
		goto fail;
	l->id = l->slot.window.listener;
	refcount_set(&l->refs, 2);
	ret = xa_insert(registry, l->id, l, GFP_KERNEL);
	if (!ret)
		return l;
fail:
	tulip_qsee_close(&l->slot);
	kfree(l);
	return ERR_PTR(ret);
}

/* Pin the object under the same lock as removal, then drop the lock before
 * sleeping. An outstanding reply must use this object, never a fresh ID lookup.
 */
static inline struct tulip_listener *tulip_listener_get(struct xarray *registry, u32 id)
{
	struct tulip_listener *l;

	xa_lock(registry);
	l = xa_load(registry, id);
	if (l && atomic_read(&l->state) != TULIP_REGISTERING &&
	    atomic_read(&l->state) != TULIP_STOPPED)
		refcount_inc(&l->refs);
	else
		l = NULL;
	xa_unlock(registry);
	return l;
}

static inline void tulip_listener_cancel(struct tulip_listener *l)
{
	atomic_xchg(&l->state, TULIP_STOPPED);
	wake_up_all(&l->wait);
}

/* Call after transport teardown. A stale close must not remove a new owner. */
static inline void tulip_listener_remove(struct xarray *registry, struct tulip_listener *l)
{
	tulip_listener_cancel(l);
	if (xa_cmpxchg(registry, l->id, l, NULL, GFP_KERNEL) == l)
		tulip_listener_put(l);
}

static inline int tulip_listener_step(struct tulip_listener *l, int from, int to)
{
	int state = atomic_cmpxchg(&l->state, from, to);

	if (state == TULIP_STOPPED)
		return -ENODEV;
	if (state != from)
		return -EBUSY;
	wake_up_all(&l->wait);
	return 0;
}

/* Only after transport acceptance. If cancellation wins, the transport
 * must finish deregistration before removing the reserved ID.
 */
static inline int tulip_listener_activate(struct tulip_listener *l)
{
	return tulip_listener_step(l, TULIP_REGISTERING, TULIP_IDLE);
}

static inline int tulip_listener_post(struct tulip_listener *l)
{
	return tulip_listener_step(l, TULIP_IDLE, TULIP_READY);
}

static inline int tulip_listener_reply(struct tulip_listener *l)
{
	return tulip_listener_step(l, TULIP_DELIVERED, TULIP_REPLIED);
}

/* Release the window only after cache synchronization and transport use.
 * Cancellation is terminal even if an outstanding operation completes.
 */
static inline int tulip_listener_finish(struct tulip_listener *l)
{
	return tulip_listener_step(l, TULIP_RESUMING, TULIP_IDLE);
}

/* Signals leave the transaction pending. The caller must retry with the
 * same reference or cancel before teardown. Never hold the registry lock.
 */
static inline int tulip_listener_wait(struct tulip_listener *l, bool for_reply)
{
	int from = for_reply ? TULIP_REPLIED : TULIP_READY;
	int to = for_reply ? TULIP_RESUMING : TULIP_DELIVERED;
	int ret;

	if (atomic_read(&l->state) == TULIP_REGISTERING)
		return -EAGAIN;
	do {
		ret = wait_event_interruptible(l->wait,
			atomic_read(&l->state) == from || atomic_read(&l->state) == TULIP_STOPPED);
		if (ret)
			return ret;
		ret = tulip_listener_step(l, from, to);
		/* A competing receiver can win the same READY wakeup. */
	} while (!for_reply && ret == -EBUSY);
	return ret;
}
#endif
