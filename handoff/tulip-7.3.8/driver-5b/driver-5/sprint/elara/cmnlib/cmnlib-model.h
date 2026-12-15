/* SPDX-License-Identifier: GPL-2.0-only */
/* Offline contract model. No transport, firmware reader or address translation. */
#ifndef TULIP_CMNLIB_MODEL_H
#define TULIP_CMNLIB_MODEL_H
#ifdef __KERNEL__
#error "This host model has no verified Tulip transport"
#endif
#include <errno.h>
#include <stdint.h>

/* Include after the SCM definitions and QSEE enums in the test translation unit. */
struct tulip_cmnlib_image {
	uint32_t mdt_bytes;
	uint32_t total_bytes;
	uint64_t allocation_bytes;
	uint64_t model_address;
};

static inline int tulip_cmnlib_build(struct qcom_scm_desc *out,
				     const struct tulip_cmnlib_image *image)
{
	if (!out || !image || !image->mdt_bytes || image->mdt_bytes >= image->total_bytes ||
	    image->allocation_bytes < image->total_bytes || !image->model_address)
		return -EINVAL;
	/* Provisional port policy for the exclusive end, independent of the wire width. */
	if (image->model_address > UINT32_MAX - image->total_bytes)
		return -EOVERFLOW;
	*out = (struct qcom_scm_desc){
		.owner = QSEECOM_TZ_OWNER_QSEE_OS,
		.svc = QSEECOM_TZ_SVC_APP_MGR,
		.cmd = 7,
		.arginfo = QCOM_SCM_ARGS(3, QCOM_SCM_VAL, QCOM_SCM_VAL, QCOM_SCM_VAL),
		.args = {image->mdt_bytes, image->total_bytes, image->model_address},
	};
	return 0;
}

enum tulip_cmnlib_outcome {
	TULIP_CMNLIB_UNCERTAIN,
	TULIP_CMNLIB_COMPLETE,
	TULIP_CMNLIB_REJECTED,
	TULIP_CMNLIB_SUSPENDED,
};

static inline enum tulip_cmnlib_outcome tulip_cmnlib_classify(int status, uint64_t result)
{
	if (status)
		return TULIP_CMNLIB_UNCERTAIN;
	switch (result) {
	case QSEECOM_RESULT_SUCCESS:
		return TULIP_CMNLIB_COMPLETE;
	case QSEECOM_RESULT_FAILURE:
		return TULIP_CMNLIB_REJECTED;
	case QSEECOM_RESULT_INCOMPLETE:
	case QSEECOM_RESULT_BLOCKED_ON_LISTENER:
		return TULIP_CMNLIB_SUSPENDED;
	default:
		return TULIP_CMNLIB_UNCERTAIN;
	}
}
#endif
