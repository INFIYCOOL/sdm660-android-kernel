/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef TULIP_QSEECOM_MODFD_H
#define TULIP_QSEECOM_MODFD_H

#include "qseecom-abi.h"

#define TULIP_QSEE_MAX_FDS 4
struct tulip_qsee_fd {
	__s32 fd;
	__u32 offset;
};

/* The fd array starts immediately after the last length, before any
 * trailing struct padding. Do not embed the padded native command here.
 */
struct tulip_qsee_modcmd32 {
	__u32 request, request_len, response, response_len;
	struct tulip_qsee_fd fds[TULIP_QSEE_MAX_FDS];
};

struct tulip_qsee_modcmd64 {
	__aligned_u64 request;
	__u32 request_len, pad;
	__aligned_u64 response;
	__u32 response_len;
	struct tulip_qsee_fd fds[TULIP_QSEE_MAX_FDS];
};

struct tulip_qsee_modreply32 {
	__u32 response, response_len;
	struct tulip_qsee_fd fds[TULIP_QSEE_MAX_FDS];
};

struct tulip_qsee_modreply64 {
	__aligned_u64 response;
	__u32 response_len;
	struct tulip_qsee_fd fds[TULIP_QSEE_MAX_FDS];
};

/* The ioctl number selects the size of the embedded address. The layout
 * suffix selects the userspace pointer size, independently.
 */
#define TULIP_QSEE_MODCMD32(n) TULIP_QSEE_RW(n, struct tulip_qsee_modcmd32)
#define TULIP_QSEE_MODCMD64(n) TULIP_QSEE_RW(n, struct tulip_qsee_modcmd64)
#define TULIP_QSEE_MODREPLY32(n) TULIP_QSEE_RW(n, struct tulip_qsee_modreply32)
#define TULIP_QSEE_MODREPLY64(n) TULIP_QSEE_RW(n, struct tulip_qsee_modreply64)

/* Only for a single address per active fd. Validate the entire copied
 * table before modifying any bytes. Never apply this to scatter lists.
 * The dispatcher must validate caller ABI and command vs reply first.
 */
static inline int tulip_qsee_modfd_offsets(unsigned int cmd, __u32 len,
		const struct tulip_qsee_fd fds[TULIP_QSEE_MAX_FDS])
{
	__u32 width;
	unsigned int i, j;

	switch (cmd) {
	case TULIP_QSEE_MODCMD32(4):
	case TULIP_QSEE_MODCMD64(4):
	case TULIP_QSEE_MODREPLY32(21):
	case TULIP_QSEE_MODREPLY64(21):
		width = 4;
		break;
	case TULIP_QSEE_MODCMD32(35):
	case TULIP_QSEE_MODCMD64(35):
	case TULIP_QSEE_MODREPLY32(36):
	case TULIP_QSEE_MODREPLY64(36):
		width = 8;
		break;
	default:
		return -ENOTTY;
	}
	if (!fds || !len)
		return -EINVAL;
	for (i = 0; i < TULIP_QSEE_MAX_FDS; i++) {
		__u32 off = fds[i].offset;

		if (off >= len)
			return -EINVAL;
		if (fds[i].fd <= 0)
			continue;
		if (width > len - off)
			return -EINVAL;
		for (j = 0; j < i; j++) {
			__u32 prev = fds[j].offset;

			if (fds[j].fd > 0 && (off < prev ? prev - off : off - prev) < width)
				return -EINVAL;
		}
	}
	return 0;
}
#endif
