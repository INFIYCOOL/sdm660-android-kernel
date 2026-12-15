// SPDX-License-Identifier: GPL-2.0-only
/* Disposable ARM64 guest only. Two 4096-byte units on a private loop device. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/dm-ioctl.h>
#include <linux/loop.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <unistd.h>

struct key_table {
	struct dm_ioctl header;
	struct dm_target_spec target;
	char params[512];
};

static void reset_table(struct key_table *table)
{
	memset(table, 0, sizeof(*table));
	table->header.version[0] = DM_VERSION_MAJOR;
	table->header.version[1] = DM_VERSION_MINOR;
	table->header.version[2] = DM_VERSION_PATCHLEVEL;
	table->header.data_size = sizeof(*table);
	table->header.data_start = sizeof(table->header);
	strcpy(table->header.name, "tulip-default-key-test");
}

bool test_default_key(void)
{
	/* OpenSSL EVP_aes_256_xts, key bytes 0..63, little-endian data unit
	 * numbers 0 and 1. Compare the first and last AES block of each unit.
	 */
	static const char *const vectors[] = {
		"\xdc\x8c\x66\x5b\x97\xcb\xc0\x24\x6d\x4f\x16\x39\xa9\x67\x8a\x3e",
		"\x7d\xb3\x97\x95\xa5\x8e\x3f\xfe\xe7\xa5\x87\x12\x5e\x38\xe5\x84",
		"\x09\x76\xf1\x39\xb2\x89\xf2\xdd\x57\x0e\x3b\x8c\xaa\x59\x6f\x98",
		"\xee\x9b\x3e\xeb\x08\x03\x41\xdb\x9d\x19\x89\x70\x5b\x89\xfb\x9a",
	};
	static const size_t offsets[] = { 0, 4080, 4096, 8176 };
	static unsigned char plain[8192] __attribute__((aligned(4096)));
	static unsigned char data[8192] __attribute__((aligned(4096)));
	struct key_table table;
	int fd = -1, loop = -1, dm = -1, mapped = -1;
	bool attached = false, created = false, node = false, ok = false;
	const char *stage = "backing file";
	dev_t dev;

	fd = open("/tmp/default-key.img", O_RDWR | O_CREAT | O_EXCL, 0600);
	if (fd < 0)
		goto done;
	unlink("/tmp/default-key.img");
	if (ftruncate(fd, 1024 * 1024))
		goto done;
	stage = "loop setup";
	loop = open("/dev/loop1", O_RDWR);
	if (loop < 0 || ioctl(loop, LOOP_SET_FD, fd))
		goto done;
	attached = true;
	stage = "mapper create";
	dm = open("/dev/mapper/control", O_RDWR);
	reset_table(&table);
	if (dm < 0 || ioctl(dm, DM_DEV_CREATE, &table))
		goto done;
	created = true;
	dev = table.header.dev;
	reset_table(&table);
	table.header.target_count = 1;
	table.target.length = 2048;
	strcpy(table.target.target_type, "default-key");
	strcpy(table.params, "aes-xts-plain64 "
	       "000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f"
	       "202122232425262728292a2b2c2d2e2f303132333435363738393a3b3c3d3e3f"
	       " 0 7:1 0 2 sector_size:4096 iv_large_sectors");
	table.target.next = (sizeof(table.target) + strlen(table.params) + 8) & ~7U;
	stage = "table load";
	if (ioctl(dm, DM_TABLE_LOAD, &table))
		goto done;
	reset_table(&table);
	stage = "resume";
	if (ioctl(dm, DM_DEV_SUSPEND, &table) ||
	    mknod("/dev/tulip-default-key", S_IFBLK | 0600, dev))
		goto done;
	node = true;
	stage = "write";
	mapped = open("/dev/tulip-default-key", O_RDWR | O_DIRECT);
	for (size_t i = 0; i < sizeof(plain); i++)
		plain[i] = (unsigned char)i;
	if (mapped < 0 || pwrite(mapped, plain, sizeof(plain), 0) != sizeof(plain) || fsync(mapped))
		goto done;
	stage = "raw ciphertext";
	if (pread(fd, data, sizeof(data), 0) != sizeof(data))
		goto done;
	for (size_t i = 0; i < 4; i++) {
		if (memcmp(data + offsets[i], vectors[i], 16)) {
			errno = EILSEQ;
			goto done;
		}
	}
	stage = "direct readback";
	ok = pread(mapped, data, sizeof(data), 0) == sizeof(data) &&
	     !memcmp(data, plain, sizeof(data));
done:
	if (!ok)
		fprintf(stderr, "default-key %s failed (errno %d)\n", stage, errno);
	if (mapped >= 0)
		close(mapped);
	if (node)
		unlink("/dev/tulip-default-key");
	if (created) {
		reset_table(&table);
		if (ioctl(dm, DM_DEV_REMOVE, &table))
			ok = false;
	}
	if (attached && ioctl(loop, LOOP_CLR_FD, 0))
		ok = false;
	if (dm >= 0)
		close(dm);
	if (loop >= 0)
		close(loop);
	if (fd >= 0)
		close(fd);
	return ok;
}

#ifdef TULIP_DEFAULT_KEY_INIT
#include <sys/mount.h>
#include <sys/reboot.h>

bool test_default_key_fscrypt(void);
bool test_default_key_f2fs(void);

int main(void)
{
	if (getpid() != 1)
		return 1;
	mkdir("/dev", 0755);
	mkdir("/tmp", 0700);
	if (mount("devtmpfs", "/dev", "devtmpfs", 0, NULL))
		return 1;
	int fd = open("/dev/console", O_RDWR);
	if (fd < 0)
		return 1;
	dup2(fd, 1);
	dup2(fd, 2);
	bool ok = !mount("tmpfs", "/tmp", "tmpfs", 0, NULL) && test_default_key();
	dprintf(1, "DEFAULT-KEY: %s\n", ok ? "PASS" : "FAIL");
	bool fscrypt_ok = ok && test_default_key_fscrypt();
	dprintf(1, "DEFAULT-KEY-FSCRYPT: %s\n", fscrypt_ok ? "PASS" : "FAIL");
	bool f2fs_ok = fscrypt_ok && test_default_key_f2fs();
	dprintf(1, "DEFAULT-KEY-F2FS: %s\n", f2fs_ok ? "PASS" : "FAIL");
	reboot(RB_POWER_OFF);
	return 1;
}
#endif
