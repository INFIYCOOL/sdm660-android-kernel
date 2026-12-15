/* SPDX-License-Identifier: GPL-2.0-only */
/* Compile-only, included after qcom_scm.c in a disposable translation unit.
 * Single submissions still rely on the caller to retain unresolved storage.
 * No production entry point, listener worker or continuation is installed.
 */
enum tulip_trial_op {
	TRIAL_START, TRIAL_LIBRARY, TRIAL_SHUTDOWN, TRIAL_REGISTER,
	TRIAL_DEREGISTER, TRIAL_SEND, TRIAL_REPLY,
};

struct tulip_trial_request {
	enum tulip_trial_op op;
	u32 id, mdt_len, status;
	u64 address, length, capacity, reply, reply_length, reply_capacity;
};

enum tulip_trial_state {
	TRIAL_IDLE, TRIAL_COMPLETE, TRIAL_REJECTED, TRIAL_INCOMPLETE,
	TRIAL_BLOCKED, TRIAL_UNCERTAIN,
};

struct tulip_trial_result {
	enum tulip_trial_state state;
	int transport;
	struct qcom_scm_qseecom_resp response;
	u32 app_id;
};

/* The staging allocator supplies the synthetic address and the actual size
 * of bytes[]. Each image is a distinct, exclusively owned allocation.
 */
struct tulip_trial_image {
	u64 address;
	u32 capacity;
	unsigned char bytes[];
};

struct tulip_trial_images {
	struct tulip_trial_image *library;
	struct tulip_trial_image *app;
};

static struct {
	struct tulip_trial_request request;
	struct tulip_trial_result result;
	struct tulip_trial_images images;
} tulip_trial_pending;

static bool tulip_trial_span(u64 addr, u64 len, u64 capacity)
{
	return addr && len && len <= capacity && len <= U32_MAX &&
	       addr <= U32_MAX - len;
}

static int tulip_trial_build(const struct tulip_trial_request *r,
			     struct qcom_scm_desc *out)
{
	struct qcom_scm_desc d = { .owner = QSEECOM_TZ_OWNER_QSEE_OS };

	if (r->op != TRIAL_START && r->op != TRIAL_LIBRARY && !r->id)
		return -EINVAL;
	switch (r->op) {
	case TRIAL_START:
	case TRIAL_LIBRARY:
		if (!r->mdt_len || r->mdt_len >= r->length ||
		    !tulip_trial_span(r->address, r->length, r->capacity))
			return -EINVAL;
		d.svc = QSEECOM_TZ_SVC_APP_MGR;
		d.cmd = r->op == TRIAL_START ? 1 : 7;
		d.arginfo = QCOM_SCM_ARGS(3, QCOM_SCM_VAL, QCOM_SCM_VAL, QCOM_SCM_VAL);
		d.args[0] = r->mdt_len;
		d.args[1] = r->length;
		d.args[2] = r->address;
		break;
	case TRIAL_SHUTDOWN:
	case TRIAL_DEREGISTER:
		d.svc = r->op == TRIAL_SHUTDOWN ? QSEECOM_TZ_SVC_APP_MGR : 2;
		d.cmd = 2;
		d.arginfo = QCOM_SCM_ARGS(1, QCOM_SCM_VAL);
		d.args[0] = r->id;
		break;
	case TRIAL_REGISTER:
		if (!tulip_trial_span(r->address, r->length, r->capacity))
			return -EINVAL;
		d.svc = 2;
		d.cmd = 1;
		d.arginfo = QCOM_SCM_ARGS(3, QCOM_SCM_VAL, QCOM_SCM_RW, QCOM_SCM_VAL);
		d.args[0] = r->id;
		d.args[1] = r->address;
		d.args[2] = r->length;
		break;
	case TRIAL_SEND:
		if (!tulip_trial_span(r->address, r->length, r->capacity) ||
		    !tulip_trial_span(r->reply, r->reply_length, r->reply_capacity) ||
		    (r->address < r->reply + r->reply_length &&
		     r->reply < r->address + r->length))
			return -EINVAL;
		d.owner = QSEECOM_TZ_OWNER_TZ_APPS;
		d.svc = QSEECOM_TZ_SVC_APP_ID_PLACEHOLDER;
		d.cmd = QSEECOM_TZ_CMD_APP_SEND;
		d.arginfo = QCOM_SCM_ARGS(5, QCOM_SCM_VAL, QCOM_SCM_RW, QCOM_SCM_VAL,
					 QCOM_SCM_RW, QCOM_SCM_VAL);
		d.args[0] = r->id;
		d.args[1] = r->address;
		d.args[2] = r->length;
		d.args[3] = r->reply;
		d.args[4] = r->reply_length;
		break;
	case TRIAL_REPLY:
		/* Legacy listener response only. Never a blocked continuation. */
		d.svc = 2;
		d.cmd = 3;
		d.arginfo = QCOM_SCM_ARGS(2, QCOM_SCM_VAL, QCOM_SCM_VAL);
		d.args[0] = r->id;
		d.args[1] = r->status;
		break;
	default:
		return -EOPNOTSUPP;
	}
	*out = d;
	return 0;
}

static int tulip_trial_locked(const struct tulip_trial_request *r,
			      struct tulip_trial_images *images,
			      struct tulip_trial_result *out)
{
	struct tulip_trial_result result = { .state = TRIAL_UNCERTAIN };
	struct qcom_scm_qseecom_resp res = {};
	struct qcom_scm_desc desc;
	int ret;

	lockdep_assert_held(&qcom_scm_qseecom_call_lock);
	if (!r || !out)
		return -EINVAL;
	ret = tulip_trial_build(r, &desc);
	if (ret)
		return ret;
	/* Only the descriptor is evidenced. No active listener protocol. */
	if (r->op == TRIAL_REPLY)
		return -EOPNOTSUPP;
	if (tulip_pending || tulip_trial_pending.result.state != TRIAL_IDLE)
		return -ESHUTDOWN;
	result.transport = __qcom_scm_qseecom_call(&desc, &res);
	ret = -EPROTO;
	if (result.transport) {
		ret = result.transport == -EBUSY ? -EBUSY : -EIO;
		goto hold;
	}
	result.response = res;
	switch (res.result) {
	case QSEECOM_RESULT_SUCCESS:
		if (r->op == TRIAL_START) {
			if (res.resp_type != QSEECOM_SCM_RES_APP_ID ||
			    !res.data || res.data > U32_MAX)
				goto hold;
			result.app_id = res.data;
		}
		result.state = TRIAL_COMPLETE;
		ret = 0;
		goto publish;
	case QSEECOM_RESULT_FAILURE:
		result.state = TRIAL_REJECTED;
		ret = -EIO;
		goto publish;
	case QSEECOM_RESULT_INCOMPLETE:
		result.state = TRIAL_INCOMPLETE;
		break;
	case QSEECOM_RESULT_BLOCKED_ON_LISTENER:
		result.state = TRIAL_BLOCKED;
		break;
	}
hold:
	/* Move the entire cold pair only for this call's unresolved result.
	 * A refused submission must never replace a previous owner's storage.
	 */
	if (images) {
		tulip_trial_pending.images = *images;
		*images = (struct tulip_trial_images){};
	}
	tulip_trial_pending.request = *r;
	tulip_trial_pending.result = result;
publish:
	*out = result;
	return ret;
}

static int __used tulip_trial_submit(const struct tulip_trial_request *r,
				    struct tulip_trial_result *out)
{
	int ret;

	mutex_lock(&qcom_scm_qseecom_call_lock);
	ret = tulip_trial_locked(r, NULL, out);
	mutex_unlock(&qcom_scm_qseecom_call_lock);
	return ret;
}

/* The caller wipes and frees the images left in its pair after return.
 * An unresolved step transfers both to pending until proven quiescence.
 * This compile-only trial provides no reset or transport recovery path.
 */
static int __used tulip_trial_cold(const struct tulip_trial_request *library,
				   const struct tulip_trial_request *app,
				   u32 library_class, u32 app_class,
				   struct tulip_trial_images *images,
				   struct tulip_trial_result *out)
{
	struct qcom_scm_desc scratch;
	int ret;

	if (!library || !app || !out || !images || !images->library || !images->app ||
	    images->library == images->app ||
	    library->address != images->library->address ||
	    library->capacity != images->library->capacity ||
	    app->address != images->app->address || app->capacity != images->app->capacity ||
	    library->op != TRIAL_LIBRARY ||
	    app->op != TRIAL_START || library_class != app_class ||
	    (app_class != ELFCLASS32 && app_class != ELFCLASS64) ||
	    tulip_trial_build(library, &scratch) || tulip_trial_build(app, &scratch) ||
	    (app->address < library->address + library->length &&
	     library->address < app->address + app->length))
		return -EINVAL;
	mutex_lock(&qcom_scm_qseecom_call_lock);
	ret = tulip_trial_locked(library, images, out);
	if (!ret)
		ret = tulip_trial_locked(app, images, out);
	mutex_unlock(&qcom_scm_qseecom_call_lock);
	return ret;
}
