// SPDX-License-Identifier: GPL-2.0-only
/* Local to the QEMU guest. Exercise the product daemon against its RAM fixture. */
#include <endian.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/qrtr.h>
#include <poll.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>
#include "qmi_rmtfs.h"

static ssize_t receive(int fd, void *buf, size_t size, struct sockaddr_qrtr *peer)
{
	struct pollfd p = { .fd = fd, .events = POLLIN };
	socklen_t len = sizeof(*peer);
	if (poll(&p, 1, 3000) != 1 || !(p.revents & POLLIN))
		return -1;
	ssize_t n = recvfrom(fd, buf, size, MSG_DONTWAIT, (void *)peer, &len);
	return len == sizeof(*peer) && peer->sq_node == 1 ? n : -1;
}

static bool download(int fd, struct sockaddr_qrtr service)
{
	const char request[] = "\0\1/readwrite/fixture\0octet";
	struct sockaddr_qrtr sender;
	unsigned char data[517];
	if (sendto(fd, request, sizeof(request), 0, (void *)&service, sizeof(service)) != sizeof(request))
		return false;
	for (unsigned block = 1; block <= 3; ++block) {
		unsigned char ack[] = { 0, 4, 0, block };
		ssize_t n = receive(fd, data, sizeof(data), &sender);
		if (n != (block == 3 ? 4 : 516) || data[0] || data[1] != 3 || data[2] || data[3] != block)
			return false;
		for (int i = 4; i < n; ++i)
			if (data[i] != (unsigned char)(i - 4))
				return false;
		if (sendto(fd, ack, sizeof(ack), 0, (void *)&sender, sizeof(sender)) != sizeof(ack))
			return false;
	}
	return true;
}

static bool upload_ack(int fd, const struct sockaddr_qrtr *target, unsigned char block,
		       size_t size, unsigned char expected)
{
	unsigned char packet[516] = { 0, 3, 0, block };
	unsigned char ack[5];
	struct sockaddr_qrtr from;
	memset(packet + 4, block, size);
	return sendto(fd, packet, size + 4, 0, (const void *)target, sizeof(*target)) ==
			(ssize_t)size + 4 &&
	       receive(fd, ack, sizeof(ack), &from) == 4 && from.sq_port == target->sq_port &&
	       !ack[0] && ack[1] == 4 && !ack[2] && ack[3] == expected;
}

static bool upload(int fd, struct sockaddr_qrtr service)
{
	const char request[] = "\0\2/readwrite/fixture\0octet";
	const char path[] = "/data/vendor/tmp/tqftpserv/fixture";
	struct sockaddr_qrtr writer;
	unsigned char buf[1025];
	int file;
	ssize_t n;

	if (sendto(fd, request, sizeof(request), 0, (void *)&service, sizeof(service)) != sizeof(request) ||
	    receive(fd, buf, sizeof(buf), &writer) != 4 || memcmp(buf, "\0\4\0\0", 4))
		return false;
	/* Duplicate block 1 and skip block 2. Neither should advance the file. */
	if (!upload_ack(fd, &writer, 1, 512, 1) || !upload_ack(fd, &writer, 1, 512, 1) ||
	    !upload_ack(fd, &writer, 3, 1, 1))
		return false;
	file = open(path, O_RDONLY);
	if (file < 0)
		return false;
	n = read(file, buf, sizeof(buf));
	close(file);
	if (n != 1024 || buf[0] != 0 || buf[1023] != 255 || !upload_ack(fd, &writer, 2, 7, 2))
		return false;
	file = open(path, O_RDONLY);
	if (file < 0)
		return false;
	n = read(file, buf, sizeof(buf));
	close(file);
	if (n != 519)
		return false;
	for (int i = 0; i < n; i++)
		if (buf[i] != (i < 512 ? 1 : 2))
			return false;
	return true;
}

static bool transact(int fd, struct sockaddr_qrtr service, unsigned id, unsigned txn,
		     void *request, struct qmi_elem_info *req_ei,
		     void *response, struct qmi_elem_info *resp_ei)
{
	DEFINE_QRTR_PACKET(pkt, 512);
	struct sockaddr_qrtr source;
	unsigned int reply_txn, reply_id;
	ssize_t n = qmi_encode_message(&pkt, QMI_REQUEST, id, txn, request, req_ei);
	if (n <= 0 || sendto(fd, pkt.data, n, 0, (void *)&service, sizeof(service)) != n)
		return false;
	n = receive(fd, pkt.data, sizeof(pkt_buf), &source);
	if (n < 7 || source.sq_port != service.sq_port)
		return false;
	pkt.data_len = n;
	return !qmi_decode_header(&pkt, &reply_id) && reply_id == id &&
	       qmi_decode_message(response, &reply_txn, &pkt, QMI_RESPONSE, id, resp_ei) > 0 &&
	       reply_txn == txn;
}

static bool sector(int fd, struct sockaddr_qrtr service, unsigned txn,
		   unsigned caller, uint32_t address, bool write)
{
	struct rmtfs_iovec_req req = {
		.caller_id = caller, .direction = write, .iovec_len = 1,
		.iovec = {{ .sector_addr = 0, .phys_offset = address, .num_sector = 1 }},
	};
	struct rmtfs_iovec_resp resp = { .result.result = QMI_RMTFS_RESULT_FAILURE };
	return transact(fd, service, QMI_RMTFS_RW_IOVEC, txn, &req, rmtfs_iovec_req_ei,
			&resp, rmtfs_iovec_resp_ei) && !resp.result.result;
}

static bool modem_storage(int fd, struct sockaddr_qrtr service)
{
	struct rmtfs_open_req req = { .path = "/boot/modem_fs1" };
	struct rmtfs_open_resp opened = {0};
	struct rmtfs_alloc_buf_req alloc = { .buff_size = 512 };
	struct rmtfs_alloc_buf_resp region = {0};
	struct rmtfs_close_req release;
	struct rmtfs_close_resp closed = { .result.result = QMI_RMTFS_RESULT_FAILURE };
	char original[512] = "Tulip test sector", change[512] = "RAM only", buf[512];
	int mem = open("/dev/qcom_rmtfs_mem1", O_RDWR);
	int backing = open("/partitions/modemst1", O_RDONLY);
	const char *stage = "open";
	bool ok = false;
	if (mem < 0 || backing < 0 ||
	    !transact(fd, service, QMI_RMTFS_OPEN, 1, &req, rmtfs_open_req_ei,
		      &opened, rmtfs_open_resp_ei) || opened.result.result || !opened.caller_id_valid)
		goto out;
	stage = "allocate";
	alloc.caller_id = release.caller_id = opened.caller_id;
	if (!transact(fd, service, QMI_RMTFS_ALLOC_BUFF, 2, &alloc, rmtfs_alloc_buf_req_ei,
		      &region, rmtfs_alloc_buf_resp_ei) || region.result.result ||
	    !region.buff_address_valid || !region.buff_address || region.buff_address > UINT32_MAX)
		goto out;
	stage = "read";
	if (!sector(fd, service, 3, opened.caller_id, region.buff_address, false) ||
	    pread(mem, buf, 512, 0) != 512 || memcmp(original, buf, 512))
		goto out;
	stage = "shadow write and readback";
	if (pwrite(mem, change, 512, 0) != 512 ||
	    !sector(fd, service, 4, opened.caller_id, region.buff_address, true) ||
	    pwrite(mem, original, 512, 0) != 512 ||
	    !sector(fd, service, 5, opened.caller_id, region.buff_address, false) ||
	    pread(mem, buf, 512, 0) != 512 || memcmp(change, buf, 512))
		goto out;
	stage = "close and compare backing file";
	ok = transact(fd, service, QMI_RMTFS_CLOSE, 6, &release, rmtfs_close_req_ei,
		      &closed, rmtfs_close_resp_ei) && !closed.result.result &&
	     pread(backing, buf, 512, 0) == 512 && !memcmp(original, buf, 512);
out:
	if (!ok)
		fprintf(stderr, "RMTFS fixture failed at %s (errno %d)\n", stage, errno);
	if (mem >= 0)
		close(mem);
	if (backing >= 0)
		close(backing);
	return ok;
}

static bool run_service(const char *const argv[], uint32_t service,
			bool (*exercise)(int, struct sockaddr_qrtr))
{
	struct sockaddr_qrtr ns = { .sq_family = AF_QIPCRTR, .sq_node = 1, .sq_port = QRTR_PORT_CTRL };
	struct qrtr_ctrl_pkt lookup = { .cmd = htole32(QRTR_TYPE_NEW_LOOKUP) }, reply;
	struct sockaddr_qrtr peer;
	bool ok = false;
	pid_t child = fork();
	if (child < 0)
		return false;
	if (!child) {
		execv(argv[0], (char *const *)argv);
		_exit(127);
	}
	int fd = socket(AF_QIPCRTR, SOCK_DGRAM, 0);
	lookup.server.service = htole32(service);
	if (fd < 0 || sendto(fd, &lookup, sizeof(lookup), 0, (void *)&ns, sizeof(ns)) != sizeof(lookup))
		goto out;
	/* Registration can race the initial empty list. The subscription remains active. */
	for (int i = 0; i < 2; ++i) {
		if (receive(fd, &reply, sizeof(reply), &peer) != sizeof(reply) ||
		    peer.sq_port != QRTR_PORT_CTRL || le32toh(reply.cmd) != QRTR_TYPE_NEW_SERVER)
			break;
		if (!reply.server.service)
			continue;
		if (reply.server.service != lookup.server.service || le32toh(reply.server.node) != 1 ||
		    le32toh(reply.server.instance) != 1 || !reply.server.port)
			break;
		peer.sq_port = le32toh(reply.server.port);
		/* Keep the name service's end-of-list message off the data socket. */
		close(fd);
		fd = socket(AF_QIPCRTR, SOCK_DGRAM, 0);
		ok = fd >= 0 && exercise(fd, peer);
		break;
	}
out:
	if (fd >= 0)
		close(fd);
	kill(child, SIGKILL);
	while (waitpid(child, NULL, 0) < 0 && errno == EINTR) {}
	return ok;
}

bool test_qrtr_transfer(void)
{
	const char *argv[] = { "/tqftpserv", NULL };
	return run_service(argv, 4096, download);
}

bool test_qrtr_upload(void)
{
	const char *argv[] = { "/tqftpserv", NULL };
	return run_service(argv, 4096, upload);
}

bool test_qrtr_storage(void)
{
	const char *argv[] = { "/rmtfs", "-o", "/partitions", "-P", "-r", NULL };
	return run_service(argv, 14, modem_storage);
}
