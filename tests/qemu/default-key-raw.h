/* SPDX-License-Identifier: GPL-2.0-only */
/* Public fixture only. Capture addresses while mounted, read raw after unmount. */
#include <inttypes.h>
#include <linux/fiemap.h>
#include <linux/fs.h>

static uint64_t raw_offsets[16];
static uint64_t raw_inode;

static bool capture_raw_locations(int file)
{
	struct fiemap *map = calloc(1, sizeof(*map) + 16 * sizeof(struct fiemap_extent));
	struct stat st;
	uint64_t covered = 0;
	bool ok = false;

	if (!map)
		return false;
	map->fm_length = 65536;
	map->fm_flags = FIEMAP_FLAG_SYNC;
	map->fm_extent_count = 16;
	if (fstat(file, &st) || st.st_size != 65536 || !st.st_ino ||
	    (uint64_t)st.st_ino > UINT32_MAX || ioctl(file, FS_IOC_FIEMAP, map))
		goto out;
	if (!map->fm_mapped_extents || map->fm_mapped_extents > 16)
		goto invalid;
	for (unsigned i = 0; i < map->fm_mapped_extents; i++) {
		const struct fiemap_extent *e = &map->fm_extents[i];
		/* Some filesystems label encrypted extents; neither flag hides location. */
		unsigned allowed = FIEMAP_EXTENT_LAST | FIEMAP_EXTENT_DATA_ENCRYPTED;
#ifdef TULIP_F2FS_TEST
		/* F2FS reports adjacent block mappings with MERGED, including
		 * encrypted regular files; the physical addresses remain valid. */
		allowed |= FIEMAP_EXTENT_MERGED;
		/* fiemap_fill_next_extent adds ENCODED for DATA_ENCRYPTED.
		 * This fixture has no compression feature; bare ENCODED fails. */
		if (e->fe_flags & FIEMAP_EXTENT_DATA_ENCRYPTED)
			allowed |= FIEMAP_EXTENT_ENCODED;
#endif
		if ((e->fe_flags & ~allowed) || e->fe_logical != covered ||
		    !e->fe_length || e->fe_length % 4096 || e->fe_physical % 4096 ||
		    e->fe_physical < 4096 || e->fe_physical >= IMAGE_SIZE ||
		    e->fe_length > IMAGE_SIZE - e->fe_physical ||
		    e->fe_length > 65536 - covered ||
		    (!!(e->fe_flags & FIEMAP_EXTENT_LAST) != (i + 1 == map->fm_mapped_extents)))
			goto invalid;
		for (uint64_t j = 0; j < e->fe_length; j += 4096) {
			uint64_t physical = e->fe_physical + j;
			for (unsigned k = 0; k < covered / 4096; k++)
				if (raw_offsets[k] == physical)
					goto invalid;
			raw_offsets[covered / 4096] = physical;
			covered += 4096;
		}
	}
	if (covered != 65536)
		goto invalid;
	raw_inode = st.st_ino;
	ok = true;
	goto out;
invalid:
	errno = EINVAL;
out:
	free(map);
	return ok;
}

static bool emit_raw_contents(int backing, int seed)
{
	static const unsigned char uuid[16] = {
		0x00, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77,
		0x88, 0x99, 0xaa, 0xbb, 0xcc, 0xdd, 0xee, 0xff,
	};
	unsigned char saved_uuid[16], data[4096];
	char hex[8193];
	const char digits[] = "0123456789abcdef";

	if (pread(seed, saved_uuid, sizeof(saved_uuid), UUID_OFFSET) != sizeof(saved_uuid))
		return false;
	if (memcmp(saved_uuid, uuid, sizeof(uuid))) {
		errno = EILSEQ;
		return false;
	}
	printf(RAW_PREFIX "-V1 uuid=00112233-4455-6677-8899-aabbccddeeff ino=%" PRIu64 "\n", raw_inode);
	for (unsigned i = 0; i < 16; i++) {
		if (pread(backing, data, sizeof(data), raw_offsets[i]) != sizeof(data))
			return false;
		for (unsigned j = 0; j < sizeof(data); j++) {
			hex[j * 2] = digits[data[j] >> 4];
			hex[j * 2 + 1] = digits[data[j] & 15];
		}
		hex[8192] = '\0';
		printf(RAW_PREFIX "-BLOCK logical=%u physical=%" PRIu64 " data=%s\n",
		       i, raw_offsets[i], hex);
	}
	puts(RAW_PREFIX "-END");
	return !fflush(stdout) && !ferror(stdout);
}
