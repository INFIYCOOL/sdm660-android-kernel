/* SPDX-License-Identifier: GPL-2.0-only */
/* Separate encrypted inode so the original FIEMAP and quota sample stays intact. */
#include <linux/fsverity.h>

static bool check_encrypted_verity(int root, const unsigned char *plain, bool create)
{
	/* SHA-256 of the v1 descriptor for the 16 public 4 KiB blocks, no salt. */
	static const unsigned char expected[32] = {
		0x39, 0x3f, 0x2b, 0x5b, 0x97, 0xcf, 0x91, 0xbc,
		0x40, 0x69, 0xdc, 0x02, 0x7e, 0x7a, 0x75, 0x81,
		0x18, 0x05, 0x7e, 0x26, 0x00, 0xae, 0xe6, 0x53,
		0xac, 0x0c, 0xd7, 0xc8, 0xd9, 0x51, 0x48, 0x5d,
	};
	static const char path[] = "encrypted/verity.bin";
	struct fsverity_enable_arg arg = {
		.version = 1, .hash_algorithm = FS_VERITY_HASH_ALG_SHA256, .block_size = 4096,
	};
	struct fsverity_digest *digest = calloc(1, sizeof(*digest) + sizeof(expected));
	unsigned char block[4096];
	struct stat st;
	int fd = -1, flags;
	bool ok = false;

	if (!digest)
		return false;
	if (create) {
		fd = openat(root, path, O_CREAT | O_EXCL | O_WRONLY, 0600);
		if (fd < 0 || write(fd, plain, 65536) != 65536 || fsync(fd))
			goto out;
		close(fd);
	}
	fd = openat(root, path, O_RDONLY);
	if (fd < 0 || fstat(fd, &st) || st.st_size != 65536)
		goto out;
	if (create && (ioctl(fd, FS_IOC_ENABLE_VERITY, &arg) || syncfs(root)))
		goto out;
	digest->digest_size = sizeof(expected);
	if (ioctl(fd, FS_IOC_GETFLAGS, &flags) || ioctl(fd, FS_IOC_MEASURE_VERITY, digest))
		goto out;
	if (!(flags & FS_ENCRYPT_FL) || !(flags & FS_VERITY_FL) ||
	    digest->digest_algorithm != FS_VERITY_HASH_ALG_SHA256 ||
	    digest->digest_size != sizeof(expected) || memcmp(digest->digest, expected, sizeof(expected))) {
		errno = EILSEQ;
		goto out;
	}
	for (size_t i = 0; i < 65536; i += sizeof(block)) {
		if (pread(fd, block, sizeof(block), i) != sizeof(block))
			goto out;
		if (memcmp(block, plain + i, sizeof(block))) {
			errno = EILSEQ;
			goto out;
		}
	}
	close(fd);
	/* Both checks run on writable mounts, so EROFS is insufficient. */
	fd = openat(root, path, O_WRONLY);
	ok = fd < 0 && errno == EPERM;
	if (fd >= 0)
		errno = EILSEQ;
out:
	if (fd >= 0)
		close(fd);
	free(digest);
	return ok;
}
