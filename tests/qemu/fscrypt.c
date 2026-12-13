// SPDX-License-Identifier: GPL-2.0-only
/* Tulip recovery's v2+emmc_optimized policy on throwaway QEMU disks. */
#include <errno.h>
#include <fcntl.h>
#include <linux/fscrypt.h>
#ifdef TULIP_NEUTRON
#include <linux/fs.h>
#include <linux/loop.h>
#include "../tulip-early-log/storage.h"
#endif
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <unistd.h>

#ifndef TULIP_NEUTRON
/* Virtio MMIO enumeration order depends on the guest. */
static const char *find_disk(const char *type)
{
	const char *disks[] = { "/dev/vda", "/dev/vdb" };
	unsigned char sb[64];

	for (int i = 0; i < 2; i++) {
		int fd = open(disks[i], O_RDONLY);
		if (fd < 0)
			continue;
		ssize_t n = pread(fd, sb, sizeof(sb), 1024);
		close(fd);
		if (n != sizeof(sb))
			continue;
		if (!strcmp(type, "ext4") && !memcmp(sb + 56, "\x53\xef", 2))
			return disks[i];
		if (!strcmp(type, "f2fs") && !memcmp(sb, "\x10\x20\xf5\xf2", 4))
			return disks[i];
	}
	errno = ENODEV;
	return NULL;
}
#endif

static bool add_test_key(int fd, struct fscrypt_policy_v2 *policy)
{
	struct fscrypt_add_key_arg *arg = calloc(1, sizeof(*arg) + 64);
	if (!arg)
		return false;
	arg->key_spec.type = FSCRYPT_KEY_SPEC_TYPE_IDENTIFIER;
	arg->raw_size = 64;
	for (unsigned int i = 0; i < arg->raw_size; i++)
		arg->raw[i] = i;
	bool ok = ioctl(fd, FS_IOC_ADD_ENCRYPTION_KEY, arg) == 0;
	if (ok)
		memcpy(policy->master_key_identifier, arg->key_spec.u.identifier,
		       FSCRYPT_KEY_IDENTIFIER_SIZE);
	free(arg);
	return ok;
}

#ifdef TULIP_NEUTRON
static bool exercise_casefold(void)
{
	int flags, dir, file;
	struct stat a, b;
	bool ok = false;

	if (mkdir("/tmp/fold", 0700))
		return false;
	dir = open("/tmp/fold", O_DIRECTORY | O_RDONLY);
	if (dir < 0)
		return false;
	if (ioctl(dir, FS_IOC_GETFLAGS, &flags))
		goto out;
	flags |= FS_CASEFOLD_FL;
	if (ioctl(dir, FS_IOC_SETFLAGS, &flags))
		goto out;
	/* Capital A-ring versus lowercase a + combining ring. */
	file = openat(dir, "\xc3\x85.TXT", O_CREAT | O_EXCL | O_RDWR, 0600);
	if (file >= 0) {
		ok = !fstat(file, &a) && !fstatat(dir, "a\xcc\x8a.txt", &b, 0) &&
		     a.st_ino == b.st_ino && a.st_dev == b.st_dev;
		close(file);
	}
out:
	close(dir);
	return ok;
}
#endif

static bool exercise_policy(const char *type, const char *disk, unsigned features)
{
	struct fscrypt_policy_v2 policy = {
		.version = FSCRYPT_POLICY_V2,
		.contents_encryption_mode = FSCRYPT_MODE_AES_256_XTS,
		.filenames_encryption_mode = FSCRYPT_MODE_AES_256_CTS,
		.flags = FSCRYPT_POLICY_FLAG_IV_INO_LBLK_32 | FSCRYPT_POLICY_FLAGS_PAD_16,
	};
	char page[4096] = "Tulip fscrypt remount test", data[4096];
	const char *stage = "mount";
	bool mounted = false, ok = false;
	int dir = -1, file = -1;
	const char *options = "inlinecrypt";
	unsigned long flags = MS_NODEV | MS_NOSUID;

	if (features) {
		options = "discard,background_gc=off,inline_xattr,fsync_mode=nobarrier";
		flags |= MS_NOATIME;
	}

	if (!disk || mount(disk, "/tmp", type, flags, options))
		goto out;
	mounted = true;
#ifdef TULIP_NEUTRON
	if (features == 0x1499) {
		stage = "Unicode casefold";
		if (!exercise_casefold())
			goto out;
	}
#endif
	stage = "set policy";
	if (mkdir("/tmp/encrypted", 0700))
		goto out;
	dir = open("/tmp/encrypted", O_DIRECTORY | O_RDONLY);
	if (dir < 0 || !add_test_key(dir, &policy) ||
	    ioctl(dir, FS_IOC_SET_ENCRYPTION_POLICY, &policy))
		goto out;
	stage = "write";
	file = openat(dir, "sample", O_CREAT | O_EXCL | O_WRONLY, 0600);
	if (file < 0 || write(file, page, sizeof(page)) != sizeof(page) || fsync(file))
		goto out;
	close(file);
	close(dir);
	file = dir = -1;
	stage = "remount";
	if (umount("/tmp"))
		goto out;
	mounted = false;
	if (mount(disk, "/tmp", type, flags, options))
		goto out;
	mounted = true;
	stage = "keyless lookup";
	dir = open("/tmp/encrypted", O_DIRECTORY | O_RDONLY);
	if (dir < 0)
		goto out;
	file = openat(dir, "sample", O_RDONLY);
	if (file >= 0 || (errno != ENOENT && errno != ENOKEY))
		goto out;
	stage = "restore key";
	if (!add_test_key(dir, &policy))
		goto out;
	stage = "read";
	file = openat(dir, "sample", O_RDONLY);
	ok = file >= 0 && read(file, data, sizeof(data)) == sizeof(data) &&
	     !memcmp(page, data, sizeof(page));
out:
	if (!ok)
		fprintf(stderr, "fscrypt %s %s failed (errno %d)\n", type, stage, errno);
	if (file >= 0)
		close(file);
	if (dir >= 0)
		close(dir);
	if (mounted && umount("/tmp"))
		return false;
	return ok;
}

#ifdef TULIP_NEUTRON
static bool loop_policy(const char *type, const char *path, unsigned features)
{
	/* Keep the same mount and encryption checks on kernels without virtio. */
	const char *disk = "/dev/loop1";
	int image = open(path, O_RDWR);
	int loop = open(disk, O_RDWR);
	bool ok = false;

	if (image >= 0 && loop >= 0 && !ioctl(loop, LOOP_SET_FD, image)) {
		ok = exercise_policy(type, disk, features);
		if (ioctl(loop, LOOP_CLR_FD, 0))
			ok = false;
	} else {
		fprintf(stderr, "fscrypt %s loop setup failed (errno %d)\n", type, errno);
	}
	if (loop >= 0)
		close(loop);
	if (image >= 0)
		close(image);
	return ok;
}

bool test_tulip_storage(bool userdata)
{
	return loop_policy("f2fs", userdata ? "/userdata.img" : "/cache.img",
			   userdata ? 0x1499 : 0x0499);
}

bool test_tulip_probes(void)
{
	const char *images[] = { "/ext4.img", "/cache.img", "/userdata.img" };
	const unsigned features[] = { 0, 0x0499, 0x1499 };

	for (unsigned i = 0; i < 3; ++i) {
		struct tulip_probe report;
		int image = open(images[i], O_RDONLY);
		int loop = open("/dev/loop2", O_RDONLY);
		bool ok = false;

		if (image >= 0 && loop >= 0 && !ioctl(loop, LOOP_SET_FD, image)) {
			int rc = tulip_probe_ro("/dev/loop2", "/tmp", features[i], &report);
			ok = !rc && report.attempted && !report.errors;
			if (!ok)
				fprintf(stderr, "read-only %s probe rc=%d features=%#x matched=%d errors=%d\n",
					images[i], rc, report.features, report.matching, report.errors);
			if (ioctl(loop, LOOP_CLR_FD, 0))
				ok = false;
		}
		if (loop >= 0)
			close(loop);
		if (image >= 0)
			close(image);
		if (!ok)
			return false;
	}
	return true;
}
#endif

bool test_fscrypt(const char *type)
{
#ifdef TULIP_NEUTRON
	return loop_policy(type, !strcmp(type, "ext4") ? "/ext4.img" : "/f2fs.img", 0);
#else
	return exercise_policy(type, find_disk(type), 0);
#endif
}
