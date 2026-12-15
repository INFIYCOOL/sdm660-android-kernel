// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>

typedef uint32_t u32;
typedef uint64_t u64;
#define IS_ENABLED(x) (x)
#define U32_MAX UINT32_MAX
#include "types.h"

static int lookup(int status, struct qcom_scm_qseecom_resp res, u32 *app_id)
{
#include "lookup.h"

static void check(int status, u64 result, u64 type, u64 data, int expected)
{
	u32 id = 0x12345678;
	struct qcom_scm_qseecom_resp reply = { result, type, data };

	assert(lookup(status, reply, &id) == expected);
	assert(id == (expected ? 0x12345678 : (u32)data));
}

int main(void)
{
	const u64 app = QSEECOM_SCM_RES_APP_ID, high = 1ULL << 32;
	const int overflow = CONFIG_TULIP_QSEECOM ? -EOVERFLOW : 0;

	check(0, 0, app, 1, 0);
	check(0, 0, app, U32_MAX, 0);
	check(0, 0, app, 0, CONFIG_TULIP_QSEECOM ? -ENOENT : 0);
	check(0, 0, app, high, overflow);
	check(0, 0, app, high | 1, overflow);
	check(0, 0, app, UINT64_MAX, overflow);
	check(0, 0, high | app, 1, -EINVAL);
	check(0, high, app, 1, -EINVAL);
	check(0, QSEECOM_RESULT_FAILURE, app, high, -ENOENT);
	check(-EIO, 0, app, 1, -EIO);
	printf("SCM lookup: 10 replies passed (Tulip enabled=%d)\n", CONFIG_TULIP_QSEECOM);
	return 0;
}
