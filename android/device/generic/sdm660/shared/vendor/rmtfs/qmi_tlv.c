#include <errno.h>
#include <string.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdbool.h>

#include "qmi_rmtfs.h"

struct qmi_packet {
	uint8_t flags;
	uint16_t txn_id;
	uint16_t msg_id;
	uint16_t msg_len;
	uint8_t data[];
} __attribute__((__packed__));

struct qmi_tlv {
	void *allocated;
	void *buf;
	size_t size;
	int error;
};

struct qmi_tlv_item {
	uint8_t key;
	uint16_t len;
	uint8_t data[];
} __attribute__((__packed__));

struct qmi_tlv *qmi_tlv_init(unsigned txn, unsigned msg_id, unsigned msg_type)
{
	struct qmi_packet *pkt;
	struct qmi_tlv *tlv;

	tlv = calloc(1, sizeof(*tlv));
	if (!tlv)
		return NULL;

	tlv->size = sizeof(struct qmi_packet);
	tlv->allocated = malloc(tlv->size);
	if (!tlv->allocated) {
		free(tlv);
		return NULL;
	}
	tlv->buf = tlv->allocated;

	pkt = tlv->buf;
	pkt->flags = msg_type;
	pkt->txn_id = txn;
	pkt->msg_id = msg_id;
	pkt->msg_len = 0;

	return tlv;
}

struct qmi_tlv *qmi_tlv_decode(void *buf, size_t len, unsigned *txn, unsigned msg_type)
{
	struct qmi_packet *pkt = buf;
	struct qmi_tlv *tlv;

	if (!pkt || len < sizeof(*pkt) || pkt->flags != msg_type ||
	    pkt->msg_len != len - sizeof(*pkt))
		return NULL;

	tlv = calloc(1, sizeof(*tlv));
	if (!tlv)
		return NULL;

	tlv->buf = buf;
	tlv->size = len;

	if (txn)
		*txn = pkt->txn_id;

	return tlv;
}

void *qmi_tlv_encode(struct qmi_tlv *tlv, size_t *len)
{

	struct qmi_packet *pkt;

	if (!tlv || tlv->error)
		return NULL;

	pkt = tlv->buf;
	pkt->msg_len = tlv->size - sizeof(struct qmi_packet);

	*len = tlv->size;
	return tlv->buf;
}

void qmi_tlv_free(struct qmi_tlv *tlv)
{
	free(tlv->allocated);
	free(tlv);
}

static struct qmi_tlv_item *qmi_tlv_get_item(struct qmi_tlv *tlv, unsigned id)
{
	struct qmi_tlv_item *item;
	size_t offset = sizeof(struct qmi_packet);

	while (tlv && offset <= tlv->size && tlv->size - offset >= sizeof(*item)) {
		item = (struct qmi_tlv_item *)((uint8_t *)tlv->buf + offset);
		offset += sizeof(*item);
		if (item->len > tlv->size - offset)
			return NULL;
		if (item->key == id)
			return item;
		offset += item->len;
	}
	return NULL;
}

void *qmi_tlv_get(struct qmi_tlv *tlv, unsigned id, size_t *len)
{
	struct qmi_tlv_item *item;

	item = qmi_tlv_get_item(tlv, id);
	if (!item)
		return NULL;

	*len = item->len;
	return item->data;
}

void *qmi_tlv_get_array(struct qmi_tlv *tlv, unsigned id, unsigned len_size, size_t *len, size_t *size)
{
	struct qmi_tlv_item *item;
	uint32_t count = 0;
	size_t payload;

	item = qmi_tlv_get_item(tlv, id);
	if (!item || (len_size != 1 && len_size != 2 && len_size != 4) || item->len < len_size)
		return NULL;

	/* The little-endian count follows a packed three-byte TLV header. */
	for (unsigned i = 0; i < len_size; i++)
		count |= (uint32_t)item->data[i] << (8 * i);
	payload = item->len - len_size;
	if (count ? count > payload || payload % count : payload != 0)
		return NULL;
	*len = count;
	*size = count ? payload / count : 0;
	return item->data + len_size;
}

static struct qmi_tlv_item *qmi_tlv_alloc_item(struct qmi_tlv *tlv, unsigned id, size_t len)
{
	struct qmi_tlv_item *item;
	size_t new_size;
	bool migrate;
	void *newp;

	if (len > UINT16_MAX || tlv->size + sizeof(*item) + len >
	    sizeof(struct qmi_packet) + UINT16_MAX || id > UINT8_MAX) {
		tlv->error = EMSGSIZE;
		return NULL;
	}
	/* If using user provided buffer, migrate data */
	migrate = !tlv->allocated;

	new_size = tlv->size + sizeof(struct qmi_tlv_item) + len;
	newp = realloc(tlv->allocated, new_size);
	if (!newp) {
		tlv->error = ENOMEM;
		return NULL;
	}

	if (migrate)
		memcpy(newp, tlv->buf, tlv->size);

	item = newp + tlv->size;
	item->key = id;
	item->len = len;

	tlv->buf = tlv->allocated = newp;
	tlv->size = new_size;

	return item;
}

int qmi_tlv_set(struct qmi_tlv *tlv, unsigned id, void *buf, size_t len)
{
	struct qmi_tlv_item *item;

	if (!tlv || (len && !buf))
		return -EINVAL;

	item = qmi_tlv_alloc_item(tlv, id, len);
	if (!item)
		return -tlv->error;
	if (len)
		memcpy(item->data, buf, len);

	return 0;
}

int qmi_tlv_set_array(struct qmi_tlv *tlv, unsigned id, unsigned len_size, void *buf, size_t len, size_t size)
{
	struct qmi_tlv_item *item;
	size_t array_size;

	if (!tlv || (len_size != 1 && len_size != 2 && len_size != 4) ||
	    (len && (!size || !buf)))
		return -EINVAL;
	if ((len_size == 1 && len > UINT8_MAX) || (len && size > (UINT16_MAX - len_size) / len))
		return -EMSGSIZE;

	array_size = len * size;
	item = qmi_tlv_alloc_item(tlv, id, len_size + array_size);
	if (!item)
		return -tlv->error;
	for (unsigned i = 0; i < len_size; i++)
		item->data[i] = len >> (8 * i);
	if (array_size)
		memcpy(item->data + len_size, buf, array_size);

	return 0;
}


