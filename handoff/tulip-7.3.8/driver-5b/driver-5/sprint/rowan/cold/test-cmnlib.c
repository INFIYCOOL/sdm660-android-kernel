// SPDX-License-Identifier: GPL-2.0-only
/* Synthetic firmware API. Reuse the two ELF constructors from the framing suite. */
#include <stdlib.h>
#define main test_framing
#include "test-qseecom-image.c"
#undef main

struct device { int id; };
struct firmware { const unsigned char *data; size_t size; };
static struct device device;
static struct firmware pieces[4];
static unsigned char mdt[256], data[32];
static int live, calls, missing, fail_alloc, freed, expect_partial;
static const char *prefix;
#define SZ_4M (4U * 1024 * 1024)
#define kvmalloc(len, flags) (fail_alloc ? NULL : malloc(len))

static void kvfree_sensitive(unsigned char *p, size_t len)
{
	assert(len > pieces[0].size && len < 512);
	if (expect_partial) {
		for (size_t i = 0; i < len; i++)
			assert(!p[i]);
	} else {
		assert(!memcmp(p, mdt, pieces[0].size));
		for (size_t i = pieces[0].size; i < len; i++)
			assert(p[i] == 0xa5);
	}
	free(p);
	freed++;
}

static int request_firmware_direct(const struct firmware **fw, const char *name, struct device *dev)
{
	char expected[32];
	int index = calls++;
	assert(dev == &device && index < 4 && live == !!index);
	if (!index)
		snprintf(expected, sizeof(expected), "%s.mdt", prefix);
	else
		snprintf(expected, sizeof(expected), "%s.b%02d", prefix, index - 1);
	assert(!strcmp(name, expected));
	if (missing == index)
		return -ENOENT;
	live++;
	*fw = &pieces[index];
	return 0;
}

static void release_firmware(const struct firmware *fw)
{
	assert(fw && live > 0);
	live--;
}

#include "qseecom-cmnlib.h"

static void check(int cls, int error, int reads, int frees)
{
	calls = freed = 0;
	assert(tulip_stage_library(&device, prefix, cls) == error);
	assert(!live && calls == reads && freed == frees);
}

int main(void)
{
	int cls;
	memset(data, 0xa5, sizeof(data));
	assert(tulip_stage_library(NULL, "cmnlib", ELFCLASS32) == -EINVAL);
	assert(tulip_stage_library(&device, "other", ELFCLASS32) == -EINVAL);
	assert(tulip_stage_library(&device, "cmnlib64", ELFCLASS32) == -EINVAL);
	for (cls = ELFCLASS32; cls <= ELFCLASS64; cls++) {
		int is64 = cls == ELFCLASS64;
		int count = is64 ? 3 : 4;
		prefix = is64 ? "cmnlib64" : "cmnlib";
		pieces[0] = (struct firmware){ mdt, is64 ? make64(mdt) : make32(mdt) };
		pieces[1] = (struct firmware){ data, is64 ? 17 : 7 };
		pieces[2] = (struct firmware){ data, is64 ? 19 : 11 };
		pieces[3] = (struct firmware){ data, 13 };
		expect_partial = 1;
		for (missing = 0; missing < count; missing++)
			check(cls, -ENOENT, missing + 1, !!missing);
		missing = -1;
		pieces[2].size++;
		check(cls, -ENOEXEC, 3, 1);
		pieces[2].size -= 2;
		check(cls, -ENOEXEC, 3, 1);
		pieces[2].size++;
		fail_alloc = 1;
		check(cls, -ENOMEM, 1, 0);
		fail_alloc = expect_partial = 0;
		check(cls, -EOPNOTSUPP, count, 1);
		pieces[0].size--;
		check(cls, -ENOEXEC, 1, 0);
	}
	prefix = "cmnlib";
	pieces[0].size = make64(mdt);
	check(ELFCLASS32, -ENOEXEC, 1, 0);
	Elf64_Phdr ph = { .p_filesz = SZ_4M };
	memcpy(mdt + sizeof(Elf64_Ehdr), &ph, sizeof(ph));
	prefix = "cmnlib64";
	check(ELFCLASS64, -E2BIG, 1, 0);
	puts("PASS cmnlib class, exact requests, staging, cleanup and fail-closed result");
	return 0;
}
