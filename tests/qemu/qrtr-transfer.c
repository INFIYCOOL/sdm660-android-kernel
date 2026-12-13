// SPDX-License-Identifier: GPL-2.0-only
/* Local to the QEMU guest. Exercise the product daemon against its RAM fixture. */
#include <endian.h>
#include <errno.h>
#include <linux/qrtr.h>
#include <poll.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>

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

bool test_qrtr_transfer(void)
{
	struct sockaddr_qrtr ns = { .sq_family = AF_QIPCRTR, .sq_node = 1, .sq_port = QRTR_PORT_CTRL };
	struct qrtr_ctrl_pkt lookup = { .cmd = htole32(QRTR_TYPE_NEW_LOOKUP) }, reply;
	struct sockaddr_qrtr peer;
	bool ok = false;
	pid_t child = fork();
	if (child < 0)
		return false;
	if (!child) {
		execl("/tqftpserv", "tqftpserv", (char *)NULL);
		_exit(127);
	}
	int fd = socket(AF_QIPCRTR, SOCK_DGRAM, 0);
	lookup.server.service = htole32(4096);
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
		ok = fd >= 0 && download(fd, peer);
		break;
	}
out:
	if (fd >= 0)
		close(fd);
	kill(child, SIGTERM);
	while (waitpid(child, NULL, 0) < 0 && errno == EINTR) {}
	return ok;
}
