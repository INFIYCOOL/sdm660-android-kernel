/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef TULIP_QSEECOM_IMAGE_H
#define TULIP_QSEECOM_IMAGE_H

#include <linux/elf.h>
#include <linux/errno.h>
#include <linux/types.h>
#ifdef __KERNEL__
#include <linux/string.h>
#else
#include <stddef.h>
#include <string.h>
#endif

/* Tulip is little endian. Mirror scripts/tulip-firmware-sets.py, including
 * the metadata and hash pieces. This checks framing only, never signatures.
 * Parse only an immutable, privately owned snapshot of the supplied bytes.
 */
#define TULIP_IMAGE_PARTS 100

struct tulip_image_layout {
	__u32 elf_class, mdt_len, image_len, count;
	__u32 part[TULIP_IMAGE_PARTS];
};

static inline int tulip_image_layout_read(struct tulip_image_layout *out,
		const unsigned char *mdt, size_t len)
{
	struct tulip_image_layout plan = {};
	__u64 start, size;
	__u32 i, stride;

	if (!out || !mdt || len < EI_NIDENT || len > (__u32)-1)
		return -EINVAL;
	if (memcmp(mdt, ELFMAG, SELFMAG) || mdt[EI_DATA] != ELFDATA2LSB ||
	    mdt[EI_VERSION] != EV_CURRENT)
		return -ENOEXEC;
	plan.elf_class = mdt[EI_CLASS];
	plan.mdt_len = plan.image_len = len;
	if (plan.elf_class == ELFCLASS32) {
		Elf32_Ehdr h;

		if (len < sizeof(h))
			return -ENOEXEC;
		memcpy(&h, mdt, sizeof(h));
		stride = sizeof(Elf32_Phdr);
		if (h.e_phentsize != stride || h.e_phoff < sizeof(h))
			return -ENOEXEC;
		start = h.e_phoff;
		plan.count = h.e_phnum;
	} else if (plan.elf_class == ELFCLASS64) {
		Elf64_Ehdr h;

		if (len < sizeof(h))
			return -ENOEXEC;
		memcpy(&h, mdt, sizeof(h));
		stride = sizeof(Elf64_Phdr);
		if (h.e_phentsize != stride || h.e_phoff < sizeof(h))
			return -ENOEXEC;
		start = h.e_phoff;
		plan.count = h.e_phnum;
	} else {
		return -ENOEXEC;
	}
	if (!plan.count || plan.count > TULIP_IMAGE_PARTS || start > len ||
	    plan.count > (len - start) / stride)
		return -ENOEXEC;
	for (i = 0; i < plan.count; i++, start += stride) {
		if (plan.elf_class == ELFCLASS32) {
			Elf32_Phdr ph;

			memcpy(&ph, mdt + start, sizeof(ph));
			size = ph.p_filesz;
		} else {
			Elf64_Phdr ph;

			memcpy(&ph, mdt + start, sizeof(ph));
			size = ph.p_filesz;
		}
		if (size > (__u32)-1 - plan.image_len)
			return -EOVERFLOW;
		plan.part[i] = size;
		plan.image_len += size;
	}
	if (plan.image_len == len)
		return -ENOEXEC;
	*out = plan;
	return 0;
}

/* The caller passes the copied LOAD header, never the userspace pointer.
 * The class selects a filename only. It confers no secure address rights.
 */
static inline int tulip_image_library(const unsigned char *image, size_t available,
		__u32 mdt_len, __u32 image_len, __u32 declared_class, const char **name)
{
	struct tulip_image_layout plan;
	int ret;

	if (!name || image_len > available || mdt_len > image_len)
		return -EINVAL;
	ret = tulip_image_layout_read(&plan, image, mdt_len);
	if (ret)
		return ret;
	if (plan.elf_class != declared_class || plan.image_len != image_len)
		return -EINVAL;
	*name = plan.elf_class == ELFCLASS32 ? "cmnlib" : "cmnlib64";
	return 0;
}

/* Read a segment directly into its pre-sized slice. A reader must check the
 * exact firmware length before copying, including for zero-length pieces.
 * dst and mdt are disjoint private buffers. Never expose partial results.
 */
typedef int (*tulip_read_part_fn)(void *ctx, unsigned int index,
				  unsigned char *dst, size_t length);

static inline int tulip_image_assemble(unsigned char *dst, size_t capacity,
		const unsigned char *mdt, size_t len, __u32 expected_class,
		tulip_read_part_fn read_part, void *ctx, __u32 *written)
{
	struct tulip_image_layout plan;
	__u32 i, cursor;
	int ret;

	if (!dst || !read_part || !written)
		return -EINVAL;
	ret = tulip_image_layout_read(&plan, mdt, len);
	if (ret)
		return ret;
	if (plan.elf_class != expected_class)
		return -ENOEXEC;
	if (plan.image_len > capacity)
		return -ENOSPC;
	memcpy(dst, mdt, len);
	cursor = plan.mdt_len;
	for (i = 0; i < plan.count; i++) {
		ret = read_part(ctx, i, dst + cursor, plan.part[i]);
		if (ret) {
#ifdef __KERNEL__
			memzero_explicit(dst, plan.image_len);
#else
			memset(dst, 0, plan.image_len);
#endif
			return ret < 0 ? ret : -EIO;
		}
		cursor += plan.part[i];
	}
	*written = cursor;
	return 0;
}

#endif
