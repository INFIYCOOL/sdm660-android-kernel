/* SPDX-License-Identifier: GPL-2.0-only */
/* Experimental firmware acquisition. No authentication or SCM endpoint. */
#ifndef TULIP_QSEECOM_CMNLIB_H
#define TULIP_QSEECOM_CMNLIB_H
#ifdef __KERNEL__
#include <linux/firmware.h>
#include <linux/slab.h>
#include <linux/sizes.h>
#endif
#include "qseecom-image.h"

struct tulip_library_reader {
	struct device *dev;
	const char *name;
};

static int tulip_library_part(void *opaque, unsigned int i, unsigned char *dst, size_t len)
{
	struct tulip_library_reader *reader = opaque;
	const struct firmware *part;
	char file[24];
	int ret;

	if (i >= TULIP_IMAGE_PARTS)
		return -EINVAL;
	snprintf(file, sizeof(file), "%s.b%02u", reader->name, i);
	ret = request_firmware_direct(&part, file, reader->dev);
	if (ret)
		return ret;
	if (part->size != len || (len && !part->data))
		ret = -ENOEXEC;
	else if (len)
		memcpy(dst, part->data, len);
	release_firmware(part);
	return ret;
}

/* Caller holds a device reference. No device or SCM mutex across file I/O.
 * The only supported action is to validate private staging and discard it.
 */
static int tulip_stage_library(struct device *dev, const char *name, __u32 elf_class)
{
	struct tulip_library_reader reader = { .dev = dev, .name = name };
	struct tulip_image_layout plan;
	const struct firmware *mdt;
	unsigned char *image;
	char file[24];
	__u32 written = 0;
	int ret;

	if (!dev || !name || !((elf_class == ELFCLASS32 && !strcmp(name, "cmnlib")) ||
			       (elf_class == ELFCLASS64 && !strcmp(name, "cmnlib64"))))
		return -EINVAL;
	snprintf(file, sizeof(file), "%s.mdt", name);
	ret = request_firmware_direct(&mdt, file, dev);
	if (ret)
		return ret;
	ret = tulip_image_layout_read(&plan, mdt->data, mdt->size);
	if (ret)
		goto out;
	if (plan.elf_class != elf_class) {
		ret = -ENOEXEC;
		goto out;
	}
	if (plan.image_len > SZ_4M) {
		ret = -E2BIG;
		goto out;
	}
	image = kvmalloc(plan.image_len, GFP_KERNEL_ACCOUNT);
	if (!image) {
		ret = -ENOMEM;
		goto out;
	}
	ret = tulip_image_assemble(image, plan.image_len, mdt->data, mdt->size,
				   elf_class, tulip_library_part, &reader, &written);
	if (!ret)
		ret = written == plan.image_len ? -EOPNOTSUPP : -EIO;
	kvfree_sensitive(image, plan.image_len);
out:
	release_firmware(mdt);
	return ret;
}
#endif
