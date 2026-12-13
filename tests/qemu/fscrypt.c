// SPDX-License-Identifier: GPL-2.0-only
/* Tulip recovery's v2+emmc_optimized policy on throwaway QEMU disks. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/fscrypt.h>
#ifdef TULIP_NEUTRON
#include <grp.h>
#include <sys/wait.h>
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
static bool key_status(int fd, const struct fscrypt_key_specifier *key, unsigned expected)
{
	struct fscrypt_get_key_status_arg status = { .key_spec = *key };
	return !ioctl(fd, FS_IOC_GET_ENCRYPTION_KEY_STATUS, &status) && status.status == expected;
}

/* Use an unencrypted directory so the test itself does not pin the key. */
static bool lock_and_unlock(const struct fscrypt_policy_v2 *policy, const char *name)
{
	struct fscrypt_remove_key_arg remove = { .key_spec.type = FSCRYPT_KEY_SPEC_TYPE_IDENTIFIER };
	struct fscrypt_policy_v2 restored = *policy;
	bool ok = false;
	int root = open("/tmp", O_RDONLY | O_DIRECTORY);
	if (root < 0)
		return false;
	memcpy(remove.key_spec.u.identifier, policy->master_key_identifier, FSCRYPT_KEY_IDENTIFIER_SIZE);
	if (!key_status(root, &remove.key_spec, FSCRYPT_KEY_STATUS_PRESENT) ||
	    ioctl(root, FS_IOC_REMOVE_ENCRYPTION_KEY, &remove) || remove.removal_status_flags ||
	    !key_status(root, &remove.key_spec, FSCRYPT_KEY_STATUS_ABSENT))
		goto out;
	int dir = openat(root, "encrypted", O_RDONLY | O_DIRECTORY);
	if (dir < 0)
		goto out;
	int file = openat(dir, name, O_RDONLY);
	bool locked = file < 0 && (errno == ENOENT || errno == ENOKEY);
	if (file >= 0)
		close(file);
	close(dir);
	ok = locked && add_test_key(root, &restored) &&
	     !memcmp(restored.master_key_identifier, policy->master_key_identifier,
	             FSCRYPT_KEY_IDENTIFIER_SIZE) &&
	     key_status(root, &remove.key_spec, FSCRYPT_KEY_STATUS_PRESENT);
out:
	close(root);
	return ok;
}

static bool exercise_casefold(int dir)
{
	int flags;
	if (ioctl(dir, FS_IOC_GETFLAGS, &flags))
		return false;
	flags |= FS_CASEFOLD_FL;
	return !ioctl(dir, FS_IOC_SETFLAGS, &flags);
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
	/* Resolve a different Unicode spelling after restoring the encryption key. */
	const char *name = features == 0x1499 ? "\xc3\x85.TXT" : "sample";
	const char *lookup = features == 0x1499 ? "a\xcc\x8a.txt" : name;
	unsigned long flags = MS_NODEV | MS_NOSUID;

	if (features) {
		options = "discard,background_gc=off,inline_xattr,fsync_mode=nobarrier";
		flags |= MS_NOATIME;
	}

	if (!disk || mount(disk, "/tmp", type, flags, options))
		goto out;
	mounted = true;
	stage = "set policy";
	if (mkdir("/tmp/encrypted", 0700))
		goto out;
	dir = open("/tmp/encrypted", O_DIRECTORY | O_RDONLY);
	if (dir < 0 || !add_test_key(dir, &policy) ||
	    ioctl(dir, FS_IOC_SET_ENCRYPTION_POLICY, &policy))
		goto out;
#ifdef TULIP_NEUTRON
	stage = "encrypted Unicode casefold";
	if (features == 0x1499 && !exercise_casefold(dir))
		goto out;
#endif
	stage = "write";
	file = openat(dir, name, O_CREAT | O_EXCL | O_WRONLY, 0600);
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
	file = openat(dir, name, O_RDONLY);
	if (file >= 0 || (errno != ENOENT && errno != ENOKEY))
		goto out;
	stage = "restore key";
	if (!add_test_key(dir, &policy))
		goto out;
#ifdef TULIP_NEUTRON
	close(dir);
	dir = -1;
	stage = "key removal and reinstallation";
	if (!lock_and_unlock(&policy, name))
		goto out;
	dir = open("/tmp/encrypted", O_DIRECTORY | O_RDONLY);
	if (dir < 0)
		goto out;
#endif
	stage = "read";
	file = openat(dir, lookup, O_RDONLY);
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
/* Exercise the filesystem operations used by Android 16 tombstoned as
 * AID_TOMBSTONED, group system. This guest does not run Android policy. */
static bool crash_file(const char *path)
{
	char name[64], data[16];
	const char marker[] = "Tulip fixture";
	int dir = open(path, O_DIRECTORY | O_RDONLY);
	if (dir < 0)
		return false;
	int fd = openat(dir, ".", O_WRONLY | O_APPEND | O_TMPFILE | O_CLOEXEC, 0660);
	if (fd < 0 || write(fd, marker, sizeof(marker)) != sizeof(marker) || fsync(fd))
		return false;
	snprintf(name, sizeof(name), "/proc/self/fd/%d", fd);
	if (linkat(AT_FDCWD, name, dir, "fixture", AT_SYMLINK_FOLLOW))
		return false;
	close(fd);
	fd = openat(dir, "fixture", O_RDONLY | O_NOFOLLOW);
	bool ok = fd >= 0 && read(fd, data, sizeof(data)) == sizeof(marker) &&
		  !memcmp(data, marker, sizeof(marker));
	if (fd >= 0)
		close(fd);
	close(dir);
	return ok;
}

bool exercise_crash_storage(const char *disk)
{
	struct fscrypt_policy_v2 policy = {
		.version = FSCRYPT_POLICY_V2,
		.contents_encryption_mode = FSCRYPT_MODE_AES_256_XTS,
		.filenames_encryption_mode = FSCRYPT_MODE_AES_256_CTS,
		.flags = FSCRYPT_POLICY_FLAG_IV_INO_LBLK_32 | FSCRYPT_POLICY_FLAGS_PAD_16,
	};
	const char *dirs[] = { "/tmp/anr", "/tmp/tombstones" };
	bool ok = false;
	int status;
	if (mount(disk, "/tmp", "f2fs", MS_NODEV | MS_NOSUID | MS_NOATIME,
		  "background_gc=off,inline_xattr,fsync_mode=nobarrier"))
		return false;
	int root = open("/tmp", O_RDONLY | O_DIRECTORY);
	if (root < 0 || !add_test_key(root, &policy))
		goto out;
	for (unsigned int i = 0; i < 2; i++) {
		if (mkdir(dirs[i], 0775))
			goto out;
		int dir = open(dirs[i], O_RDONLY | O_DIRECTORY);
		if (dir < 0)
			goto out;
		bool ready = !ioctl(dir, FS_IOC_SET_ENCRYPTION_POLICY, &policy) &&
			     !fchown(dir, 1000, 1000) && !fchmod(dir, 0775);
		close(dir);
		if (!ready)
			goto out;
	}
	pid_t child = fork();
	if (!child) {
		if (setgroups(0, NULL) || setgid(1000) || setuid(1058) ||
		    !crash_file(dirs[0]) || !crash_file(dirs[1])) {
			perror("tombstoned filesystem operations");
			_exit(1);
		}
		_exit(0);
	}
	ok = child > 0 && waitpid(child, &status, 0) == child &&
	     WIFEXITED(status) && WEXITSTATUS(status) == 0;
out:
	if (root >= 0)
		close(root);
	return !umount("/tmp") && ok;
}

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

static bool probe_image(const char *path, unsigned features, int errors)
{
	struct tulip_probe report;
	int image = open(path, O_RDONLY);
	int loop = open("/dev/loop2", O_RDONLY);
	bool ok = false;

	if (image >= 0 && loop >= 0 && !ioctl(loop, LOOP_SET_FD, image)) {
		int rc = tulip_probe_ro("/dev/loop2", "/tmp", features, &report);
		ok = !rc && report.attempted && report.errors == errors;
		if (!ok)
			fprintf(stderr, "read-only %s probe rc=%d features=%#x matched=%d errors=%d\n",
				path, rc, report.features, report.matching, report.errors);
		if (ioctl(loop, LOOP_CLR_FD, 0))
			ok = false;
	}
	if (loop >= 0)
		close(loop);
	if (image >= 0)
		close(image);
	return ok;
}

bool test_tulip_probes(void)
{
	return probe_image("/ext4.img", 0, 0) && probe_image("/cache.img", 0x0499, 0) &&
	       probe_image("/userdata.img", 0x1499, 0);
}

/* Only the disposable QEMU tmpfs files. Set ERROR_INVALID_BLKADDR in both
 * copies of s_errors after all writable tests. Leave all block addresses valid. */
static bool probe_saved_flag(const char *path, unsigned features)
{
	struct tulip_probe report = {0};
	struct stat st;
	unsigned char flag = 1 << 2;
	int fd = open(path, O_RDWR | O_NOFOLLOW);
	if (fd < 0)
		return false;
	bool ok = !fstat(fd, &st) && S_ISREG(st.st_mode) && st.st_size == 96 * 1024 * 1024 &&
		  !tulip_superblocks(fd, features, &report) && !report.errors &&
		  pwrite(fd, &flag, 1, 1024 + 2794) == 1 && pwrite(fd, &flag, 1, 5120 + 2794) == 1;
	close(fd);
	if (!ok || !probe_image(path, features, 1))
		return false;
	fd = open(path, O_RDONLY | O_NOFOLLOW);
	if (fd < 0)
		return false;
	for (int i = 0; i < 2; ++i) {
		unsigned char saved;
		if (pread(fd, &saved, 1, 1024 + i * 4096 + 2794) != 1 || saved != flag)
			ok = false;
	}
	close(fd);
	return ok;
}

bool test_saved_flags(void)
{
	return probe_saved_flag("/cache.img", 0x0499) && probe_saved_flag("/userdata.img", 0x1499);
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
