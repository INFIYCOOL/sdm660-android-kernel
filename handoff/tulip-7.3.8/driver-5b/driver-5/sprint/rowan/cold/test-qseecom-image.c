/* Offline image framing fixture. Never loads or invokes trusted firmware. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "qseecom-image.h"

struct parts {
	uint32_t length[3];
	int fail;
};

static int read_part(void *opaque, unsigned int index, unsigned char *dst, size_t length)
{
	struct parts *parts = opaque;

	if (index >= 3 || parts->fail == (int)index)
		return -EIO;
	if (parts->length[index] != length)
		return -EINVAL;
	memset(dst, (int)(index + 1), length);
	return 0;
}

static size_t make32(unsigned char *mdt)
{
	Elf32_Ehdr header = {}, *head = &header;
	Elf32_Phdr ph[3] = {};

	memcpy(head->e_ident, ELFMAG, SELFMAG);
	head->e_ident[EI_CLASS] = ELFCLASS32;
	head->e_ident[EI_DATA] = ELFDATA2LSB;
	head->e_ident[EI_VERSION] = EV_CURRENT;
	head->e_phoff = sizeof(*head);
	head->e_phentsize = sizeof(Elf32_Phdr);
	head->e_phnum = 3;
	ph[0].p_filesz = 7;
	ph[1].p_filesz = 11;
	ph[2].p_filesz = 13;
	memcpy(mdt, head, sizeof(*head));
	memcpy(mdt + sizeof(*head), ph, sizeof(ph));
	return sizeof(*head) + sizeof(ph);
}

static size_t make64(unsigned char *mdt)
{
	Elf64_Ehdr header = {}, *head = &header;
	Elf64_Phdr ph[2] = {};

	memcpy(head->e_ident, ELFMAG, SELFMAG);
	head->e_ident[EI_CLASS] = ELFCLASS64;
	head->e_ident[EI_DATA] = ELFDATA2LSB;
	head->e_ident[EI_VERSION] = EV_CURRENT;
	head->e_phoff = sizeof(*head);
	head->e_phentsize = sizeof(Elf64_Phdr);
	head->e_phnum = 2;
	ph[0].p_filesz = 17;
	ph[1].p_filesz = 19;
	memcpy(mdt, head, sizeof(*head));
	memcpy(mdt + sizeof(*head), ph, sizeof(ph));
	return sizeof(*head) + sizeof(ph);
}

int main(void)
{
	unsigned char storage[257], *mdt = storage + 1, image[256];
	struct tulip_image_layout plan;
	struct parts parts = {.length = {7, 11, 13}, .fail = -1};
	const char *library = NULL;
	uint32_t written = 0;
	size_t len = make32(mdt);

	assert(!tulip_image_layout_read(&plan, mdt, len));
	assert(plan.elf_class == ELFCLASS32 && plan.mdt_len == len);
	assert(plan.image_len == len + 31 && plan.count == 3);
	assert(!tulip_image_assemble(image, sizeof(image), mdt, len, ELFCLASS32,
					 read_part, &parts, &written));
	assert(written == len + 31 && image[len] == 1 && image[written - 1] == 3);
	assert(!memcmp(image, mdt, len) && image[len + 7] == 2 && image[len + 18] == 3);
	assert(!tulip_image_library(image, written, len, written, ELFCLASS32, &library));
	assert(!strcmp(library, "cmnlib"));
	assert(tulip_image_library(image, written, len, written, ELFCLASS64, &library) == -EINVAL);
	assert(tulip_image_library(image, written - 1, len, written, ELFCLASS32, &library) == -EINVAL);
	assert(tulip_image_library(image, written, len, written - 1, ELFCLASS32, &library) == -EINVAL);
	written = 0;
	parts.fail = 1;
	memset(image, 0xa5, sizeof(image));
	assert(tulip_image_assemble(image, sizeof(image), mdt, len, ELFCLASS32,
					 read_part, &parts, &written) == -EIO);
	for (size_t i = 0; i < len + 31; i++)
		assert(!image[i]);
	assert(!written && image[len + 31] == 0xa5);
	parts.fail = -1;
	for (unsigned int n = 12; n <= 14; n += 2) {
		parts.length[2] = n;
		assert(tulip_image_assemble(image, sizeof(image), mdt, len, ELFCLASS32,
					     read_part, &parts, &written) == -EINVAL);
		assert(!written && !image[0] && !image[len + 7]);
	}

	len = make64(mdt);
	parts = (struct parts){.length = {17, 19}, .fail = -1};
	assert(!tulip_image_layout_read(&plan, mdt, len));
	assert(plan.elf_class == ELFCLASS64 && plan.image_len == len + 36);
	assert(!tulip_image_assemble(image, len + 36, mdt, len, ELFCLASS64,
					 read_part, &parts, &written));
	assert(!tulip_image_library(image, written, len, written, ELFCLASS64, &library));
	assert(!strcmp(library, "cmnlib64"));
	assert(tulip_image_assemble(image, len + 35, mdt, len, ELFCLASS64,
					 read_part, &parts, &written) == -ENOSPC);
	for (size_t n = 0; n < len; n++)
		assert(tulip_image_layout_read(&plan, mdt, n) < 0);
	Elf64_Phdr ph = {.p_filesz = UINT32_MAX - len - 19};
	memcpy(mdt + sizeof(Elf64_Ehdr), &ph, sizeof(ph));
	assert(!tulip_image_layout_read(&plan, mdt, len) && plan.image_len == UINT32_MAX);
	ph.p_filesz++;
	memcpy(mdt + sizeof(Elf64_Ehdr), &ph, sizeof(ph));
	assert(tulip_image_layout_read(&plan, mdt, len) == -EOVERFLOW);
	ph.p_filesz = UINT64_MAX;
	memcpy(mdt + sizeof(Elf64_Ehdr), &ph, sizeof(ph));
	assert(tulip_image_layout_read(&plan, mdt, len) == -EOVERFLOW);
	Elf64_Ehdr h;
	memcpy(&h, mdt, sizeof(h));
	h.e_phoff = UINT64_MAX;
	memcpy(mdt, &h, sizeof(h));
	assert(tulip_image_layout_read(&plan, mdt, len) == -ENOEXEC);
	make64(mdt);
	mdt[EI_DATA] = ELFDATA2MSB;
	assert(tulip_image_layout_read(&plan, mdt, len) == -ENOEXEC);
	puts("PASS cold-load image class, segment, rollback and bounds fixture");
	return 0;
}
