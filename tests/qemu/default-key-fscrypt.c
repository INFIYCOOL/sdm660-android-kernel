// SPDX-License-Identifier: GPL-2.0-only
/* Disposable ARM64 initramfs only; all keys and data are synthetic. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/dm-ioctl.h>
#include <linux/fscrypt.h>
#include <linux/loop.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <unistd.h>

#ifdef TULIP_F2FS_TEST
#define IMAGE_SIZE (128 * 1024 * 1024)
#define FS_TYPE "f2fs"
#define SEED_PATH "/f2fs.img"
#define MOUNT_OPTIONS "inlinecrypt,background_gc=off,nodiscard,noinline_data"
#define SUPER_OFFSET 1024
#define SUPER_MAGIC "\x10\x20\xf5\xf2"
#define SUPER_SIZE 4
#define UUID_OFFSET (1024 + 108)
#define RAW_PREFIX "FSCRYPT-F2FS-RAW"
/* Create composed uppercase Å, then look it up as decomposed lowercase å. */
#define SAMPLE_NAME "\xc3\x85.TXT"
#define SAMPLE_LOOKUP "a\xcc\x8a.txt"
#define test_default_key_fscrypt test_default_key_f2fs
#else
#define IMAGE_SIZE (32 * 1024 * 1024)
#define FS_TYPE "ext4"
#define SEED_PATH "/ext4.img"
#define MOUNT_OPTIONS "inlinecrypt"
#define SUPER_OFFSET 1080
#define SUPER_MAGIC "\x53\xef"
#define SUPER_SIZE 2
#define UUID_OFFSET (1024 + 104)
#define RAW_PREFIX "FSCRYPT-RAW"
#define SAMPLE_NAME "sample"
#define SAMPLE_LOOKUP SAMPLE_NAME
#endif
#define MAPPER "/dev/tulip-fscrypt-key"
#define MOUNTPOINT "/tmp/default-key-mnt"

#include "default-key-raw.h"
#ifdef TULIP_F2FS_TEST
#include "default-key-project.h"
#include "default-key-verity.h"
#endif

struct fscrypt_mapping {
	struct dm_ioctl header;
	struct dm_target_spec target;
	char params[512];
};

static void mapping_reset(struct fscrypt_mapping *table)
{
	memset(table, 0, sizeof(*table));
	table->header.version[0] = DM_VERSION_MAJOR;
	table->header.version[1] = DM_VERSION_MINOR;
	table->header.version[2] = DM_VERSION_PATCHLEVEL;
	table->header.data_size = sizeof(*table);
	table->header.data_start = sizeof(table->header);
	strcpy(table->header.name, "tulip-fscrypt-key-test");
}

static bool mapping_create(int dm, bool *created, bool *node)
{
	struct fscrypt_mapping table;
	dev_t dev;

	mapping_reset(&table);
	if (ioctl(dm, DM_DEV_CREATE, &table))
		return false;
	*created = true;
	dev = table.header.dev;
	mapping_reset(&table);
	table.header.target_count = 1;
	table.target.length = IMAGE_SIZE / 512;
	strcpy(table.target.target_type, "default-key");
	/* Public fixture key, distinct from the fscrypt master key below. */
	strcpy(table.params, "aes-xts-plain64 "
	       "000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f"
	       "202122232425262728292a2b2c2d2e2f303132333435363738393a3b3c3d3e3f"
	       " 0 7:1 0 2 sector_size:4096 iv_large_sectors");
	table.target.next = (sizeof(table.target) + strlen(table.params) + 8) & ~7U;
	if (ioctl(dm, DM_TABLE_LOAD, &table))
		return false;
	mapping_reset(&table);
	if (ioctl(dm, DM_DEV_SUSPEND, &table) || mknod(MAPPER, S_IFBLK | 0600, dev))
		return false;
	*node = true;
	return true;
}

static bool mapping_remove(int dm, bool *created, bool *node)
{
	struct fscrypt_mapping table;

	if (*created) {
		mapping_reset(&table);
		if (ioctl(dm, DM_DEV_REMOVE, &table))
			return false;
		*created = false;
	}
	if (*node) {
		if (unlink(MAPPER))
			return false;
		*node = false;
	}
	return true;
}

static bool add_key(int root, struct fscrypt_policy_v2 *policy, bool first)
{
	struct fscrypt_add_key_arg *arg = calloc(1, sizeof(*arg) + 64);
	bool ok;

	if (!arg)
		return false;
	arg->key_spec.type = FSCRYPT_KEY_SPEC_TYPE_IDENTIFIER;
	arg->raw_size = 64;
	for (unsigned int i = 0; i < arg->raw_size; i++)
		arg->raw[i] = 0x80 + i;
	ok = !ioctl(root, FS_IOC_ADD_ENCRYPTION_KEY, arg);
	if (ok && first)
		memcpy(policy->master_key_identifier, arg->key_spec.u.identifier,
		       FSCRYPT_KEY_IDENTIFIER_SIZE);
	if (ok && memcmp(policy->master_key_identifier, arg->key_spec.u.identifier,
			 FSCRYPT_KEY_IDENTIFIER_SIZE)) {
		errno = EILSEQ;
		ok = false;
	}
	explicit_bzero(arg, sizeof(*arg) + 64);
	free(arg);
	return ok;
}

static bool key_status(int root, const struct fscrypt_key_specifier *key, unsigned expected)
{
	struct fscrypt_get_key_status_arg arg = { .key_spec = *key };

	if (ioctl(root, FS_IOC_GET_ENCRYPTION_KEY_STATUS, &arg))
		return false;
	if (arg.status != expected) {
		errno = EILSEQ;
		return false;
	}
	return true;
}

static bool keyless_lookup(int root)
{
	int dir = openat(root, "encrypted", O_RDONLY | O_DIRECTORY);
	int file, saved;
	bool ok;

	if (dir < 0)
		return false;
	file = openat(dir, SAMPLE_NAME, O_RDONLY);
	saved = errno;
	ok = file < 0 && (saved == ENOKEY || saved == ENOENT);
	if (file >= 0)
		close(file);
	close(dir);
	errno = ok ? saved : EILSEQ;
	return ok;
}

static bool read_sample(int root, const unsigned char *plain, size_t size)
{
	unsigned char data[65536];
	struct stat st;
	int file = openat(root, "encrypted/" SAMPLE_LOOKUP, O_RDONLY);
	bool ok = false;

	if (file < 0)
		return false;
	if (fstat(file, &st) || pread(file, data, size, 0) != (ssize_t)size)
		goto out;
	ok = st.st_size == (off_t)size && !memcmp(data, plain, size);
	if (!ok)
		errno = EILSEQ;
out:
	close(file);
	return ok;
}

bool test_default_key_fscrypt(void)
{
	struct fscrypt_policy_v2 policy = {
		.version = FSCRYPT_POLICY_V2,
		.contents_encryption_mode = FSCRYPT_MODE_AES_256_XTS,
		.filenames_encryption_mode = FSCRYPT_MODE_AES_256_CTS,
		.flags = FSCRYPT_POLICY_FLAG_IV_INO_LBLK_32 | FSCRYPT_POLICY_FLAGS_PAD_16,
	};
	struct fscrypt_remove_key_arg remove = {
		.key_spec.type = FSCRYPT_KEY_SPEC_TYPE_IDENTIFIER,
	};
	static unsigned char plain[65536];
	static unsigned char block[65536] __attribute__((aligned(4096)));
	unsigned char raw_super[SUPER_SIZE], mapped_super[SUPER_SIZE];
	struct stat st;
	int seed = -1, backing = -1, loop = -1, dm = -1, mapped = -1;
	int root = -1, dir = -1, file = -1;
	bool attached = false, created = false, node = false, mounted = false, ok = false;
	const char *stage = FS_TYPE " seed";
#ifdef TULIP_F2FS_TEST
	struct project_usage project = {0};
#endif

	seed = open(SEED_PATH, O_RDONLY | O_NOFOLLOW);
	if (seed < 0 || fstat(seed, &st) || !S_ISREG(st.st_mode) || st.st_size != IMAGE_SIZE)
		goto out;
	stage = "RAM backing";
	backing = open("/tmp/fscrypt-key.img", O_RDWR | O_CREAT | O_EXCL, 0600);
	if (backing < 0)
		goto out;
	if (unlink("/tmp/fscrypt-key.img") || ftruncate(backing, IMAGE_SIZE))
		goto out;
	stage = "loop setup";
	loop = open("/dev/loop1", O_RDWR);
	if (loop < 0 || ioctl(loop, LOOP_SET_FD, backing))
		goto out;
	attached = true;
	stage = "mapper setup";
	dm = open("/dev/mapper/control", O_RDWR);
	if (dm < 0 || !mapping_create(dm, &created, &node))
		goto out;
	stage = "encrypt " FS_TYPE " seed";
	mapped = open(MAPPER, O_RDWR | O_DIRECT);
	if (mapped < 0)
		goto out;
	/* Every image block, including zero blocks, passes through the metadata key. */
	for (off_t offset = 0; offset < IMAGE_SIZE; offset += sizeof(block)) {
		if (pread(seed, block, sizeof(block), offset) != sizeof(block) ||
		    pwrite(mapped, block, sizeof(block), offset) != sizeof(block))
			goto out;
	}
	if (fsync(mapped))
		goto out;
	close(mapped);
	mapped = open(MAPPER, O_RDONLY);
	stage = "encrypted superblock";
	if (mapped < 0 || pread(mapped, mapped_super, SUPER_SIZE, SUPER_OFFSET) != SUPER_SIZE ||
	    pread(backing, raw_super, SUPER_SIZE, SUPER_OFFSET) != SUPER_SIZE)
		goto out;
	if (memcmp(mapped_super, SUPER_MAGIC, SUPER_SIZE) ||
	    !memcmp(raw_super, mapped_super, SUPER_SIZE)) {
		errno = EILSEQ;
		goto out;
	}
#ifdef TULIP_F2FS_TEST
	stage = "F2FS userdata features";
	for (off_t base = 1024; base <= 5120; base += 4096) {
		unsigned char sb[3072];

		if (pread(mapped, sb, sizeof(sb), base) != sizeof(sb))
			goto out;
		/* Both copies must carry the recorded little-endian feature mask. */
		if (memcmp(sb, SUPER_MAGIC, SUPER_SIZE) ||
		    memcmp(sb + 2180, "\x99\x14\x00\x00", 4)) {
			errno = EILSEQ;
			goto out;
		}
	}
#endif
	close(mapped);
	mapped = -1;
	stage = FS_TYPE " mount";
	if (mkdir(MOUNTPOINT, 0700) ||
	    mount(MAPPER, MOUNTPOINT, FS_TYPE, MS_NODEV | MS_NOSUID, MOUNT_OPTIONS))
		goto out;
	mounted = true;
	root = open(MOUNTPOINT, O_RDONLY | O_DIRECTORY);
#ifdef TULIP_F2FS_TEST
	stage = "project quota support and baseline";
	if (root < 0 || !project_read_usage(&project.baseline))
		goto out;
#endif
	stage = "fscrypt policy";
	if (root < 0 || !add_key(root, &policy, true) || mkdirat(root, "encrypted", 0700))
		goto out;
	dir = openat(root, "encrypted", O_RDONLY | O_DIRECTORY);
	if (dir < 0 || ioctl(dir, FS_IOC_SET_ENCRYPTION_POLICY, &policy))
		goto out;
#ifdef TULIP_F2FS_TEST
	stage = "enable encrypted Unicode casefold";
	int flags;
	if (ioctl(dir, FS_IOC_GETFLAGS, &flags))
		goto out;
	flags |= FS_CASEFOLD_FL;
	if (ioctl(dir, FS_IOC_SETFLAGS, &flags))
		goto out;
#endif
	memcpy(remove.key_spec.u.identifier, policy.master_key_identifier,
	       FSCRYPT_KEY_IDENTIFIER_SIZE);
	stage = "encrypted file write";
	for (size_t i = 0; i < sizeof(plain); i++)
		plain[i] = (unsigned char)(i * 17 + (i >> 8) + (i >> 12));
	file = openat(dir, SAMPLE_NAME, O_CREAT | O_EXCL | O_WRONLY, 0600);
#ifdef TULIP_F2FS_TEST
	stage = "assign synthetic file project";
	if (file < 0 || !project_assign(file))
		goto out;
	stage = "encrypted project file write";
#endif
	if (file < 0 || write(file, plain, sizeof(plain)) != sizeof(plain) ||
	    fsync(file) || fsync(dir) || fsync(root))
		goto out;
#ifndef TULIP_F2FS_TEST
	stage = "capture raw file locations";
	if (!capture_raw_locations(file))
		goto out;
#endif
	close(file);
	close(dir);
	file = dir = -1;
#ifdef TULIP_F2FS_TEST
	stage = "project quota accounting after write";
	if (!project_record_write(root, &project))
		goto out;
	stage = "enable and measure encrypted fs-verity";
	if (!check_encrypted_verity(root, plain, true))
		goto out;
#endif
	stage = "fscrypt key eviction";
	/* No encrypted inode may remain open when requiring complete removal. */
	if (!key_status(root, &remove.key_spec, FSCRYPT_KEY_STATUS_PRESENT) ||
	    ioctl(root, FS_IOC_REMOVE_ENCRYPTION_KEY, &remove))
		goto out;
	if (remove.removal_status_flags) {
		errno = EBUSY;
		goto out;
	}
	if (!key_status(root, &remove.key_spec, FSCRYPT_KEY_STATUS_ABSENT) ||
	    !keyless_lookup(root))
		goto out;
	stage = "read after key restoration";
	if (!add_key(root, &policy, false) ||
	    !key_status(root, &remove.key_spec, FSCRYPT_KEY_STATUS_PRESENT) ||
	    !read_sample(root, plain, sizeof(plain)))
		goto out;
#ifdef TULIP_F2FS_TEST
	/* F2FS can relocate blocks during GC. Checkpoint and stop writes before
	 * taking FIEMAP, then keep this mount read-only through raw export. */
	stage = "F2FS read-only checkpoint and final locations";
	if (syncfs(root) || mount(NULL, MOUNTPOINT, FS_TYPE,
		MS_REMOUNT | MS_RDONLY | MS_NODEV | MS_NOSUID, MOUNT_OPTIONS))
		goto out;
	file = openat(root, "encrypted/" SAMPLE_LOOKUP, O_RDONLY);
	if (file < 0 || !capture_raw_locations(file))
		goto out;
	close(file);
	file = -1;
#endif
	close(root);
	root = -1;
	stage = "unmount and metadata key eviction";
	if (umount(MOUNTPOINT))
		goto out;
	mounted = false;
	stage = "raw contents after unmount";
	if (!emit_raw_contents(backing, seed))
		goto out;
	if (!mapping_remove(dm, &created, &node))
		goto out;
	stage = "mapper recreation and remount";
	if (!mapping_create(dm, &created, &node) ||
	    mount(MAPPER, MOUNTPOINT, FS_TYPE, MS_NODEV | MS_NOSUID, MOUNT_OPTIONS))
		goto out;
	mounted = true;
	root = open(MOUNTPOINT, O_RDONLY | O_DIRECTORY);
	stage = "keyless remount";
	if (root < 0 || !key_status(root, &remove.key_spec, FSCRYPT_KEY_STATUS_ABSENT) ||
	    !keyless_lookup(root))
		goto out;
	stage = "read after remount and key restoration";
	if (!add_key(root, &policy, false) ||
	    !key_status(root, &remove.key_spec, FSCRYPT_KEY_STATUS_PRESENT) ||
	    !read_sample(root, plain, sizeof(plain)))
		goto out;
#ifdef TULIP_F2FS_TEST
	stage = "project quota accounting after remount";
	if (!project_check_remount(root, &project))
		goto out;
	stage = "verify encrypted fs-verity after remount";
	if (!check_encrypted_verity(root, plain, false))
		goto out;
	puts("DEFAULT-KEY-F2FS: encrypted fs-verity SHA-256 and readback after remount");
	puts("DEFAULT-KEY-F2FS: 0x1499 encrypted Unicode lookup after remount");
#endif
	ok = true;
out:
	if (!ok)
		fprintf(stderr, "default-key fscrypt " FS_TYPE " %s failed (errno %d)\n", stage, errno);
	if (file >= 0)
		close(file);
	if (dir >= 0)
		close(dir);
	if (root >= 0)
		close(root);
	if (mapped >= 0)
		close(mapped);
	if (mounted && umount(MOUNTPOINT)) {
		perror("default-key fscrypt cleanup unmount");
		ok = false;
	}
	if (!mapping_remove(dm, &created, &node)) {
		perror("default-key fscrypt cleanup mapper");
		ok = false;
	}
	if (attached && ioctl(loop, LOOP_CLR_FD, 0)) {
		perror("default-key fscrypt cleanup loop");
		ok = false;
	}
	if (dm >= 0)
		close(dm);
	if (loop >= 0)
		close(loop);
	if (backing >= 0)
		close(backing);
	if (seed >= 0)
		close(seed);
	if (ok && rmdir(MOUNTPOINT))
		ok = false;
	return ok;
}
