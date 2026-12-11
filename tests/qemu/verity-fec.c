/* QEMU-only test. Recover a corrupted block from the fixture's AVB-style FEC. */
#include <errno.h>
#include <fcntl.h>
#include <linux/dm-ioctl.h>
#include <linux/loop.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <unistd.h>

struct table {
	struct dm_ioctl header;
	struct dm_target_spec target;
	char params[512];
};

static void init_request(struct table *req)
{
	memset(req, 0, sizeof(*req));
	req->header.version[0] = DM_VERSION_MAJOR;
	req->header.version[1] = DM_VERSION_MINOR;
	req->header.version[2] = DM_VERSION_PATCHLEVEL;
	req->header.data_size = sizeof(*req);
	req->header.data_start = sizeof(req->header);
	snprintf(req->header.name, sizeof(req->header.name), "tulip-fec");
}

bool test_verity_fec(void)
{
	struct table req;
	char raw[4096], recovered[4096], expected[4096] = "Tulip-verity-FEC\n";
	const char *root_hash = "9669568045212d407abe493198b1711fb90d47572f605f4b33a070a70eadee0e";
	int image = -1, loop = -1, dm = -1, mapped = -1;
	bool attached = false, created = false, ok = false;
	dev_t dev;

	image = open("/verity.img", O_RDONLY);
	loop = open("/dev/loop0", O_RDONLY);
	dm = open("/dev/mapper/control", O_RDWR);
	if (image < 0 || loop < 0 || dm < 0 || ioctl(loop, LOOP_SET_FD, image) < 0)
		goto done;
	attached = true;
	if (pread(loop, raw, sizeof(raw), 0) != sizeof(raw) || raw[0] != 'X')
		goto done;
	init_request(&req);
	if (ioctl(dm, DM_DEV_CREATE, &req) < 0)
		goto done;
	created = true;
	dev = req.header.dev;
	init_request(&req);
	req.header.target_count = 1;
	req.header.flags = DM_READONLY_FLAG;
	req.target.length = 64 * 8;
	strcpy(req.target.target_type, "verity");
	/* 64 data blocks, one hash block, then two Reed-Solomon parity blocks. */
	snprintf(req.params, sizeof(req.params),
		 "1 7:0 7:0 4096 4096 64 64 sha256 %s 1234 8 "
		 "use_fec_from_device 7:0 fec_blocks 65 fec_start 65 fec_roots 2", root_hash);
	req.target.next = (sizeof(req.target) + strlen(req.params) + 1 + 7) & ~7U;
	if (ioctl(dm, DM_TABLE_LOAD, &req) < 0)
		goto done;
	init_request(&req);
	if (ioctl(dm, DM_DEV_SUSPEND, &req) < 0)
		goto done;
	if (mknod("/dev/tulip-fec-test", S_IFBLK | 0600, dev) < 0)
		goto done;
	mapped = open("/dev/tulip-fec-test", O_RDONLY);
	ok = mapped >= 0 && pread(mapped, recovered, sizeof(recovered), 0) == sizeof(recovered) &&
	     memcmp(recovered, expected, sizeof(expected)) == 0;
done:
	if (!ok)
		fprintf(stderr, "dm-verity FEC check failed (errno %d)\n", errno);
	if (mapped >= 0)
		close(mapped);
	unlink("/dev/tulip-fec-test");
	if (created) {
		init_request(&req);
		ioctl(dm, DM_DEV_REMOVE, &req);
	}
	if (attached)
		ioctl(loop, LOOP_CLR_FD, 0);
	if (dm >= 0)
		close(dm);
	if (loop >= 0)
		close(loop);
	if (image >= 0)
		close(image);
	return ok;
}
