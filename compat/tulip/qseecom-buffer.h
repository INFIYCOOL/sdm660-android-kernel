/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef TULIP_QSEECOM_BUFFER_H
#define TULIP_QSEECOM_BUFFER_H

#include <linux/dma-buf.h>
#include <linux/err.h>
#include <linux/mutex.h>
#include "qseecom-abi.h"

/*
 * One slot per open client or listener. The enclosing file keeps this
 * object alive. The lock protects the association, never a secure call.
 * Holding a DMA-BUF reference does not establish a device DMA mapping,
 * cache coherency, contiguous storage, or permission for secure access.
 */
struct tulip_qsee_slot {
	struct mutex lock;
	struct dma_buf *buf;
	struct tulip_qsee_window window;
	bool closed;
};

static inline void tulip_qsee_slot_init(struct tulip_qsee_slot *slot)
{
	*slot = (struct tulip_qsee_slot){};
	mutex_init(&slot->lock);
}

/* Resolve the descriptor only at import. Caller owns the returned reference. */
static inline struct dma_buf *tulip_qsee_import(int fd, __u32 length)
{
	struct dma_buf *buf = dma_buf_get(fd);

	if (IS_ERR(buf))
		return buf;
	if (!length || length > buf->size) {
		dma_buf_put(buf);
		return ERR_PTR(-EINVAL);
	}
	return buf;
}

/* An image has its own short-lived reference, independent of the client. */
static inline struct dma_buf *tulip_qsee_import_image(struct tulip_qsee_app *out,
						     const struct tulip_qsee_load *load)
{
	struct tulip_qsee_app app;
	struct dma_buf *buf;
	int ret;

	ret = tulip_qsee_app_request(&app, TULIP_QSEE_LOAD, load, NULL, ~0ULL);
	if (ret)
		return ERR_PTR(ret);
	buf = tulip_qsee_import(app.fd, app.image_len);
	if (!IS_ERR(buf)) {
		app.fd = -1;
		*out = app;
	}
	return buf;
}

/* Input has already been copied from userspace into private storage. */
static inline int tulip_qsee_bind(struct tulip_qsee_slot *slot, unsigned int cmd,
				  const union tulip_qsee_request *in)
{
	struct tulip_qsee_window window;
	struct dma_buf *buf, *old;
	int ret;

	ret = tulip_qsee_window_init(&window, cmd, in, ~0ULL);
	if (ret)
		return ret;
	buf = tulip_qsee_import(window.fd, window.length);
	if (IS_ERR(buf))
		return PTR_ERR(buf);
	window.fd = -1;

	mutex_lock(&slot->lock);
	old = slot->buf;
	if (slot->closed)
		ret = -ESHUTDOWN;
	else if (old && (window.listener || slot->window.listener))
		ret = -EBUSY;
	else {
		slot->window = window;
		slot->buf = buf;
	}
	mutex_unlock(&slot->lock);

	if (ret)
		dma_buf_put(buf);
	else if (old)
		dma_buf_put(old);
	return ret;
}

/* Every successful acquire must be paired with dma_buf_put() after use.
 * An in-flight request survives replacement or close of its owner's slot. */
static inline struct dma_buf *tulip_qsee_acquire(struct tulip_qsee_slot *slot,
						struct tulip_qsee_window *window)
{
	struct dma_buf *buf;

	mutex_lock(&slot->lock);
	buf = slot->buf;
	if (buf) {
		get_dma_buf(buf);
		*window = slot->window;
	} else {
		buf = ERR_PTR(slot->closed ? -ESHUTDOWN : -ENODATA);
	}
	mutex_unlock(&slot->lock);
	return buf;
}

static inline void tulip_qsee_close(struct tulip_qsee_slot *slot)
{
	struct dma_buf *buf;

	mutex_lock(&slot->lock);
	slot->closed = true;
	buf = slot->buf;
	slot->buf = NULL;
	slot->window = (struct tulip_qsee_window){};
	mutex_unlock(&slot->lock);
	if (buf)
		dma_buf_put(buf);
}
#endif
