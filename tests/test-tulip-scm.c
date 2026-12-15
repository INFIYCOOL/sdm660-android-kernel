/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <errno.h>
#include <elf.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint32_t u32;
typedef uint64_t u64;
#define U32_MAX UINT32_MAX
#define lockdep_assert_held(lock) assert(*(lock))
#define __used __attribute__((used))
#include "ref-scm.h"
#include "qsee-types.h"

static bool qcom_scm_qseecom_call_lock;
static void *tulip_pending;
static int calls, status;
static int cold_step, locks;
static bool cold;
static struct qcom_scm_qseecom_resp app_response;
static struct qcom_scm_qseecom_resp injected;
static void mutex_lock(bool *lock) { assert(!*lock); *lock = true; locks++; }
static void mutex_unlock(bool *lock);
static int __qcom_scm_qseecom_call(const struct qcom_scm_desc *desc,
                                  struct qcom_scm_qseecom_resp *res)
{
    assert(qcom_scm_qseecom_call_lock && desc->arginfo);
    calls++;
    if (cold) {
        assert(desc->owner == 50 && desc->svc == 1 && desc->arginfo == 3);
        assert(desc->cmd == (cold_step ? 1U : 7U));
        assert(desc->args[2] == (cold_step ? 8192U : 4096U));
        if (cold_step++) {
            *res = app_response;
            return 0;
        }
    }
    *res = injected;
    return status;
}
#include "qemu/tulip-scm-check.h"

static enum tulip_trial_state expected_hold;
static void mutex_unlock(bool *lock)
{
    assert(*lock && tulip_trial_pending.result.state == expected_hold);
    *lock = false;
}

static void check(struct tulip_trial_request req, int transport, u64 result,
                  u64 type, u64 data, enum tulip_trial_state state, int rc)
{
    int before = calls;
    struct tulip_trial_result out = {};
    injected = (struct qcom_scm_qseecom_resp){result, type, data};
    status = transport;
    expected_hold = state == TRIAL_COMPLETE || state == TRIAL_REJECTED ? TRIAL_IDLE : state;
    assert(tulip_trial_submit(&req, &out) == rc);
    assert(!qcom_scm_qseecom_call_lock && calls == before + 1);
    assert(out.state == state && out.transport == transport);
    assert(out.app_id == (req.op == TRIAL_START && !rc ? data : 0));
    assert(out.response.result == (transport ? 0 : result));
    assert(out.response.resp_type == (transport ? 0 : type));
    assert(out.response.data == (transport ? 0 : data));
    if (expected_hold) {
        assert(tulip_trial_pending.request.op == req.op);
        assert(tulip_trial_pending.request.address == req.address);
        req.op = TRIAL_DEREGISTER;
        assert(tulip_trial_submit(&req, &out) == -ESHUTDOWN);
        assert(out.state == state && calls == before + 1 && !qcom_scm_qseecom_call_lock);
        memset(&tulip_trial_pending, 0, sizeof(tulip_trial_pending)); /* fixture reset */
        expected_hold = TRIAL_IDLE;
    }
}

static void test_cold(void)
{
    struct tulip_trial_request lib = { .op = TRIAL_LIBRARY, .mdt_len = 32,
        .address = 4096, .length = 128, .capacity = 128 };
    struct tulip_trial_request app = lib;
    struct tulip_trial_result out = {};
    app.op = TRIAL_START;
    cold = true;
    status = 0;
    assert(tulip_trial_cold(&lib, &app, 1, 1, &out) == -EINVAL);
    app.address = 8192;
    assert(tulip_trial_cold(&lib, &app, 1, 2, &out) == -EINVAL);
    app.capacity--;
    assert(tulip_trial_cold(&lib, &app, 1, 1, &out) == -EINVAL && !cold_step);
    app.capacity++;
    const struct {
        u64 library_result, app_result;
        int transport, rc, count;
        enum tulip_trial_state hold;
    } cases[] = {
        {U32_MAX, 0, 0, -EIO, 1, TRIAL_IDLE},
        {0, 0, -EBUSY, -EBUSY, 1, TRIAL_UNCERTAIN},
        {1, 0, 0, -EPROTO, 1, TRIAL_INCOMPLETE},
        {2, 0, 0, -EPROTO, 1, TRIAL_BLOCKED},
        {0, U32_MAX, 0, -EIO, 2, TRIAL_IDLE},
        {0, 2, 0, -EPROTO, 2, TRIAL_BLOCKED},
        {0, 0, 0, 0, 2, TRIAL_IDLE},
    };
    for (int cls = ELFCLASS32; cls <= ELFCLASS64; cls++) {
        for (size_t i = 0; i < sizeof(cases) / sizeof(*cases); ++i) {
            int before = locks;
            cold_step = 0;
            status = cases[i].transport;
            expected_hold = cases[i].hold;
            injected = (struct qcom_scm_qseecom_resp){cases[i].library_result, 0, 0};
            app_response = (struct qcom_scm_qseecom_resp){cases[i].app_result, 0xee01, 11};
            assert(tulip_trial_cold(&lib, &app, cls, cls, &out) == cases[i].rc);
            assert(cold_step == cases[i].count && locks == before + 1);
            assert(!qcom_scm_qseecom_call_lock && out.app_id == (cases[i].rc ? 0U : 11U));
            if (expected_hold) {
                assert(tulip_trial_pending.request.op == (cold_step == 1 ? TRIAL_LIBRARY : TRIAL_START));
                assert(tulip_trial_cold(&lib, &app, cls, cls, &out) == -ESHUTDOWN);
                assert(cold_step == cases[i].count);
                memset(&tulip_trial_pending, 0, sizeof(tulip_trial_pending));
            }
        }
    }
    puts("PASS ELF32/64 library before app, 14 outcomes and 3 pre-dispatch rejects");
}

int main(void)
{
    const struct qcom_scm_desc expected[] = {
        {1, 1, 3, {32, 128, 4096}, 50}, {1, 7, 3, {32, 128, 4096}, 50},
        {1, 2, 1, {41}, 50}, {2, 1, 0x83, {41, 4096, 128}, 50},
        {2, 2, 1, {41}, 50}, {0, 1, 0x885, {41, 4096, 128, 4224, 16}, 48},
        {2, 3, 2, {41, UINT32_MAX}, 50},
    };
    struct tulip_trial_request r = { .id = 41, .mdt_len = 32, .status = UINT32_MAX,
        .address = 4096, .length = 128, .capacity = 128, .reply = 4224,
        .reply_length = 16, .reply_capacity = 16 };
    struct tulip_trial_result out = {};
    struct qcom_scm_desc d;
    for (unsigned i = 0; i < sizeof(expected) / sizeof(*expected); i++) {
        r.op = i;
        assert(!tulip_trial_build(&r, &d));
        assert(d.owner == expected[i].owner && d.svc == expected[i].svc);
        assert(d.cmd == expected[i].cmd && d.arginfo == expected[i].arginfo);
        assert(!memcmp(d.args, expected[i].args, sizeof(d.args)));
        if (r.op == TRIAL_REPLY) {
            assert(tulip_trial_submit(&r, &out) == -EOPNOTSUPP);
            continue;
        }
        check(r, 0, 0, 0xee01, U32_MAX, TRIAL_COMPLETE, 0);
        check(r, 0, U32_MAX, 0, 0, TRIAL_REJECTED, -EIO);
        check(r, 0, 1, 0xee02, 33, TRIAL_INCOMPLETE, -EPROTO);
        check(r, 0, 2, 13, 33, TRIAL_BLOCKED, -EPROTO);
        check(r, 0, UINT64_MAX, 0, 0, TRIAL_UNCERTAIN, -EPROTO);
        check(r, 0, 1ULL << 32, 0xee01, 1, TRIAL_UNCERTAIN, -EPROTO);
        check(r, -EBUSY, 0, 0xee01, 33, TRIAL_UNCERTAIN, -EBUSY);
        check(r, 1, U32_MAX, 13, 33, TRIAL_UNCERTAIN, -EIO);
    }
    r.op = TRIAL_START;
    check(r, 0, 0, 0xee01, 0, TRIAL_UNCERTAIN, -EPROTO);
    check(r, 0, 0, 0xee01, 1ULL << 32, TRIAL_UNCERTAIN, -EPROTO);
    check(r, 0, 0, 0x10000ee01ULL, 1, TRIAL_UNCERTAIN, -EPROTO);
    r.op = TRIAL_LIBRARY;
    check(r, 0, 0, 0, 0, TRIAL_COMPLETE, 0);
    tulip_pending = &r;
    assert(tulip_trial_submit(&r, &out) == -ESHUTDOWN);
    tulip_pending = NULL;
    r.capacity--;
    assert(tulip_trial_submit(&r, &out) == -EINVAL);
    r.capacity++;
    r.address = U32_MAX - r.length;
    assert(!tulip_trial_build(&r, &d));
    r.address++;
    assert(tulip_trial_submit(&r, &out) == -EINVAL);
    r.address = 4096;
    r.op = TRIAL_SEND;
    r.reply--;
    assert(tulip_trial_submit(&r, &out) == -EINVAL);
    assert(!qcom_scm_qseecom_call_lock && calls == 52);
    puts("PASS 7 descriptors, 52 SCM response cases, locking, pending state and bounds");
    test_cold();
}
