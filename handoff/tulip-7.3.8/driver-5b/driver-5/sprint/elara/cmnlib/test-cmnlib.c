/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint32_t u32;
typedef uint64_t u64;
#include "ref-msm.h"
#include "ref-scm.h"
#include "local-enums.h"
#include "cmnlib-model.h"

_Static_assert(sizeof(struct qseecom_load_lib_image_ireq) == 16, "legacy layout");
_Static_assert(sizeof(struct qseecom_load_lib_image_64bit_ireq) == 20, "wide layout");
_Static_assert(TZ_OS_LOAD_SERVICES_IMAGE_ID == 0x32000107U, "service image ID");
_Static_assert(TZ_OS_LOAD_SERVICES_IMAGE_ID_PARAM_ID == 3, "three scalar values");
_Static_assert(TZ_SYSCALL_PARAM_TYPE_VAL == QCOM_SCM_VAL, "value encoding");

static void valid(struct tulip_cmnlib_image image)
{
	struct qcom_scm_desc d;
	memset(&d, 0xa5, sizeof(d));
	assert(tulip_cmnlib_build(&d, &image) == 0);
	assert(d.owner == TZ_OWNER_QSEE_OS && d.svc == TZ_SVC_APP_MGR && d.cmd == 7);
	assert(((d.owner << 24) | SCM_SMC_FNID(d.svc, d.cmd)) == TZ_OS_LOAD_SERVICES_IMAGE_ID);
	assert(d.arginfo == TZ_OS_LOAD_SERVICES_IMAGE_ID_PARAM_ID);
	struct qseecom_load_lib_image_ireq narrow = {
		.mdt_len = image.mdt_bytes, .img_len = image.total_bytes, .phy_addr = image.model_address,
	};
	struct qseecom_load_lib_image_64bit_ireq wide = {
		.mdt_len = image.mdt_bytes, .img_len = image.total_bytes, .phy_addr = image.model_address,
	};
	assert(d.args[0] == narrow.mdt_len && d.args[1] == narrow.img_len && d.args[2] == narrow.phy_addr);
	assert(d.args[0] == wide.mdt_len && d.args[1] == wide.img_len && d.args[2] == wide.phy_addr);
	for (unsigned i = 3; i < MAX_QCOM_SCM_ARGS; ++i)
		assert(d.args[i] == 0);
}

static void invalid(const struct tulip_cmnlib_image *image, int error)
{
	struct qcom_scm_desc d;
	unsigned char before[sizeof(d)];
	memset(&d, 0x5a, sizeof(d));
	memcpy(before, &d, sizeof(d));
	assert(tulip_cmnlib_build(&d, image) == error);
	assert(!memcmp(&d, before, sizeof(d)));
}

int main(void)
{
	struct tulip_cmnlib_image i = { 0x280, 0x5123, 0x6000, 0x100000 };
	valid(i);
	assert(tulip_cmnlib_build(NULL, &i) == -EINVAL);
	invalid(NULL, -EINVAL);
	invalid(&(struct tulip_cmnlib_image){ 0, 2, 2, 1 }, -EINVAL);
	invalid(&(struct tulip_cmnlib_image){ 2, 2, 2, 1 }, -EINVAL);
	invalid(&(struct tulip_cmnlib_image){ 3, 2, 2, 1 }, -EINVAL);
	invalid(&(struct tulip_cmnlib_image){ 1, 2, 1, 1 }, -EINVAL);
	invalid(&(struct tulip_cmnlib_image){ 1, 2, 2, 0 }, -EINVAL);
	i.model_address = UINT32_MAX - i.total_bytes;
	valid(i);
	++i.model_address;
	invalid(&i, -EOVERFLOW);
	i.model_address = UINT64_MAX;
	invalid(&i, -EOVERFLOW);
	puts("PASS descriptor, ordered scalar arguments, unused slots, bounds and error atomicity");
	assert(tulip_cmnlib_classify(0, QSEOS_RESULT_SUCCESS) == TULIP_CMNLIB_COMPLETE);
	assert(tulip_cmnlib_classify(0, QSEOS_RESULT_FAILURE) == TULIP_CMNLIB_REJECTED);
	assert(tulip_cmnlib_classify(0, QSEOS_RESULT_INCOMPLETE) == TULIP_CMNLIB_SUSPENDED);
	assert(tulip_cmnlib_classify(0, QSEOS_RESULT_BLOCKED_ON_LISTENER) == TULIP_CMNLIB_SUSPENDED);
	assert(tulip_cmnlib_classify(0, QSEOS_RESULT_CBACK_REQUEST) == TULIP_CMNLIB_UNCERTAIN);
	assert(tulip_cmnlib_classify(-EBUSY, 0) == TULIP_CMNLIB_UNCERTAIN);
	assert(tulip_cmnlib_classify(1, 0) == TULIP_CMNLIB_UNCERTAIN);
	assert(tulip_cmnlib_classify(0, UINT64_C(1) << 32) == TULIP_CMNLIB_UNCERTAIN);
	assert(tulip_cmnlib_classify(0, UINT64_MAX) == TULIP_CMNLIB_UNCERTAIN);
	puts("PASS nine response cases including nonzero status and full-width unknown results");
}
