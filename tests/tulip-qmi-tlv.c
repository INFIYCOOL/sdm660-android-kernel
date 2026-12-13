/* The standalone TLV helper has no exported header or Android build target. */
#include <assert.h>
#include "qmi_tlv.c"

int main(void)
{
	uint8_t samples[600];
	for (size_t i = 0; i < sizeof(samples); ++i)
		samples[i] = i;
	for (unsigned width = 1; width <= 4; width *= 2) {
		struct qmi_tlv *tx = qmi_tlv_init(7, 3, 0);
		size_t count = width == 1 ? 128 : 300;
		size_t bytes, n, size;
		unsigned txn;
		assert(tx && !qmi_tlv_set_array(tx, 1, width, samples, count, 2));
		assert(!qmi_tlv_set_array(tx, 2, width, NULL, 0, 0));
		uint8_t *packet = qmi_tlv_encode(tx, &bytes);
		assert(packet && bytes == 7 + 2 * (3 + width) + 2 * count);
		assert(packet[10] == (uint8_t)count);
		if (width > 1)
			assert(packet[11] == 1);
		assert(!memcmp(packet + 10 + width, samples, 2 * count));
		struct qmi_tlv *rx = qmi_tlv_decode(packet, bytes, &txn, 0);
		assert(rx && txn == 7);
		void *data = qmi_tlv_get_array(rx, 1, width, &n, &size);
		assert(data && n == count && size == 2 && !memcmp(data, samples, 2 * count));
		assert(qmi_tlv_get_array(rx, 2, width, &n, &size) && !n && !size);
		assert(!qmi_tlv_get_array(rx, 3, width, &n, &size));
		assert(!qmi_tlv_decode(packet, bytes - 1, NULL, 0));
		assert(qmi_tlv_set_array(tx, 3, 1, samples, 300, 2) == -EMSGSIZE);
		assert(qmi_tlv_set_array(tx, 3, 3, samples, 1, 2) == -EINVAL);
		qmi_tlv_free(rx);
		qmi_tlv_free(tx);
	}
	return 0;
}
