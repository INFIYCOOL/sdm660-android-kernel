/* Verify the product libqrtr codec against the RMTFS wire layout. */
#include <assert.h>
#include <string.h>
#include "qmi_rmtfs.h"

int main(void)
{
	DEFINE_QRTR_PACKET(packet, 512);
	struct rmtfs_open_req open_req = { .path = "/boot/modem_fs1" }, opened = {0};
	const unsigned char expected[] = {
		0, 0x34, 0x12, 1, 0, 18, 0, /* request, transaction, OPEN, body length */
		1, 15, 0, '/', 'b', 'o', 'o', 't', '/', 'm', 'o', 'd', 'e', 'm', '_', 'f', 's', '1'
	};
	unsigned txn;
	assert(qmi_encode_message(&packet, QMI_REQUEST, QMI_RMTFS_OPEN, 0x1234,
				  &open_req, rmtfs_open_req_ei) == sizeof(expected));
	assert(!memcmp(packet.data, expected, sizeof(expected)));
	assert(qmi_decode_message(&opened, &txn, &packet, QMI_REQUEST, QMI_RMTFS_OPEN,
				  rmtfs_open_req_ei) == 18);
	assert(txn == 0x1234 && !strcmp(opened.path, open_req.path));
	struct rmtfs_iovec_req req = {
		.caller_id = 7, .direction = 1, .iovec_len = 2,
		.iovec = {{1, 0x85e00000, 2}, {12, 0x85e00400, 1}}, .is_force_sync = 1,
	}, decoded = {0};
	packet.data_len = sizeof(packet_buf);
	assert(qmi_encode_message(&packet, QMI_REQUEST, QMI_RMTFS_RW_IOVEC, 2,
				  &req, rmtfs_iovec_req_ei) == 50);
	assert(qmi_decode_message(&decoded, &txn, &packet, QMI_REQUEST, QMI_RMTFS_RW_IOVEC,
				  rmtfs_iovec_req_ei) == 43);
	assert(txn == 2 && decoded.caller_id == 7 && decoded.direction == 1);
	assert(decoded.iovec_len == 2 && decoded.is_force_sync == 1);
	assert(!memcmp(decoded.iovec, req.iovec, 2 * sizeof(req.iovec[0])));
	return 0;
}
