// SPDX-License-Identifier: GPL-2.0-only
/* Neutron guest only. The origin is the synthetic initramfs image, never eMMC. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/dm-ioctl.h>
#include <linux/fs.h>
#include <linux/loop.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

#define ORIGIN_BYTES (96 * 1024 * 1024)
#define VIEW "/dev/tulip-snapshot-test"

bool exercise_crash_storage(const char *disk);

struct snapshot_request {
	struct dm_ioctl header;
	struct dm_target_spec target;
	char params[128];
};

static void prepare(struct snapshot_request *rq)
{
	memset(rq, 0, sizeof(*rq));
	rq->header.version[0] = DM_VERSION_MAJOR;
	rq->header.version[1] = DM_VERSION_MINOR;
	rq->header.version[2] = DM_VERSION_PATCHLEVEL;
	rq->header.data_size = sizeof(*rq);
	rq->header.data_start = sizeof(rq->header);
	strcpy(rq->header.name, "tulip-crash-test");
}

bool test_crash_snapshot(void)
{
	struct snapshot_request rq;
	struct stat st;
	int image = -1, ram = -1, origin = -1, cow = -1, dm = -1, ro = 0;
	bool attached = false, writable = false, created = false, node = false, ok = false;
	const char *stage = "read fixture";
	void *before = NULL, *after = MAP_FAILED;
	dev_t dev;

	image = open("/userdata.img", O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
	if (image < 0 || fstat(image, &st) || !S_ISREG(st.st_mode) || st.st_size != ORIGIN_BYTES)
		goto out;
	before = malloc(ORIGIN_BYTES);
	if (!before || pread(image, before, ORIGIN_BYTES, 0) != ORIGIN_BYTES)
		goto out;
	stage = "protect origin";
	origin = open("/dev/loop4", O_RDONLY | O_CLOEXEC);
	if (origin < 0 || ioctl(origin, LOOP_SET_FD, image))
		goto out;
	attached = true;
	if (ioctl(origin, BLKROGET, &ro) || ro != 1)
		goto out;
	stage = "allocate volatile store";
	ram = memfd_create("tulip-cow", MFD_CLOEXEC);
	cow = open("/dev/loop5", O_RDWR | O_CLOEXEC);
	if (ram < 0 || cow < 0 || ftruncate(ram, 32 * 1024 * 1024) || ioctl(cow, LOOP_SET_FD, ram))
		goto out;
	writable = true;
	stage = "create mapping";
	dm = open("/dev/mapper/control", O_RDWR | O_CLOEXEC);
	prepare(&rq);
	if (dm < 0 || ioctl(dm, DM_DEV_CREATE, &rq))
		goto out;
	created = true;
	dev = rq.header.dev;
	prepare(&rq);
	rq.header.target_count = 1;
	rq.target.length = ORIGIN_BYTES / 512;
	strcpy(rq.target.target_type, "snapshot");
	/* Transient exception table, 4 KiB chunks. No merge target or writable origin. */
	strcpy(rq.params, "7:4 7:5 N 8");
	rq.target.next = (sizeof(rq.target) + strlen(rq.params) + 1 + 7) & ~7U;
	stage = "load snapshot";
	if (ioctl(dm, DM_TABLE_LOAD, &rq))
		goto out;
	prepare(&rq);
	stage = "activate snapshot";
	if (ioctl(dm, DM_DEV_SUSPEND, &rq) || mknod(VIEW, S_IFBLK | 0600, dev))
		goto out;
	node = true;
	stage = "encrypted crash directories";
	ok = exercise_crash_storage(VIEW);
out:
	if (!ok)
		fprintf(stderr, "snapshot %s failed (errno %d)\n", stage, errno);
	if (node && unlink(VIEW))
		ok = false;
	if (created) {
		prepare(&rq);
		if (ioctl(dm, DM_DEV_REMOVE, &rq))
			ok = false;
	}
	if (writable && ioctl(cow, LOOP_CLR_FD, 0))
		ok = false;
	if (attached && (ioctl(origin, BLKROGET, &ro) || ro != 1))
		ok = false;
	if (attached && ioctl(origin, LOOP_CLR_FD, 0))
		ok = false;
	if (dm >= 0)
		close(dm);
	if (cow >= 0)
		close(cow);
	if (origin >= 0)
		close(origin);
	if (ram >= 0)
		close(ram);
	if (ok) {
		after = mmap(NULL, ORIGIN_BYTES, PROT_READ, MAP_PRIVATE, image, 0);
		ok = after != MAP_FAILED && !memcmp(before, after, ORIGIN_BYTES);
	}
	if (after != MAP_FAILED)
		munmap(after, ORIGIN_BYTES);
	if (image >= 0)
		close(image);
	free(before);
	return ok;
}
