/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <errno.h>
#include <elf.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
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
static int cold_step, locks, app_status;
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
            return app_status;
        }
    }
    *res = injected;
    return status;
}
#include "qemu/tulip-scm-check.h"

static enum tulip_trial_state expected_hold;
static struct tulip_trial_images expected_images;
static const struct tulip_trial_images *moving;
static void fixture_reset(void);

static void mutex_unlock(bool *lock)
{
    assert(*lock && tulip_trial_pending.result.state == expected_hold);
    assert(tulip_trial_pending.images.library == expected_images.library);
    assert(tulip_trial_pending.images.app == expected_images.app);
    if (moving)
        assert(!moving->library && !moving->app);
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
        fixture_reset();
    }
}

static int allocations, releases;

static struct tulip_trial_image *stage(u64 address, unsigned char value)
{
    struct tulip_trial_image *image = malloc(sizeof(*image) + 128);
    assert(image);
    image->address = address;
    image->capacity = 128;
    memset(image->bytes, value, image->capacity);
    allocations++;
    return image;
}

static struct tulip_trial_images stage_pair(void)
{
    return (struct tulip_trial_images){stage(4096, 0x5a), stage(8192, 0xa5)};
}

static void check_image(const struct tulip_trial_image *image, u64 address, unsigned char value)
{
    assert(image && image->address == address && image->capacity == 128);
    for (u32 i = 0; i < image->capacity; ++i)
        assert(image->bytes[i] == value);
}

static void release_image(struct tulip_trial_image *image)
{
    assert(!qcom_scm_qseecom_call_lock);
    volatile unsigned char *p = image->bytes;
    for (u32 i = 0; i < image->capacity; ++i)
        p[i] = 0;
    check_image(image, image->address, 0);
    free(image);
    releases++;
}

static void release_pair(struct tulip_trial_images *images)
{
    if (!images->library && !images->app)
        return;
    check_image(images->library, 4096, 0x5a);
    check_image(images->app, 8192, 0xa5);
    release_image(images->library);
    release_image(images->app);
    *images = (struct tulip_trial_images){};
}

/* Only the synchronous host mock can declare all fake transfers quiescent. */
static void fixture_reset(void)
{
    assert(expected_hold && !qcom_scm_qseecom_call_lock);
    struct tulip_trial_images retired = tulip_trial_pending.images;
    memset(&tulip_trial_pending, 0, sizeof(tulip_trial_pending));
    expected_images = (struct tulip_trial_images){};
    expected_hold = TRIAL_IDLE;
    release_pair(&retired);
}

static void test_cold(void)
{
    struct tulip_trial_request lib = { .op = TRIAL_LIBRARY, .mdt_len = 32,
        .address = 4096, .length = 128, .capacity = 128 };
    struct tulip_trial_request app = lib;
    struct tulip_trial_result out = { .app_id = 77 };
    struct tulip_trial_images images = stage_pair();
    struct tulip_trial_images original = images;
    app.op = TRIAL_START;
    cold = true;
    status = 0;
    app.address = images.app->address = 4096;
    assert(tulip_trial_cold(&lib, &app, 1, 1, &images, &out) == -EINVAL);
    app.address = images.app->address = 8192;
    assert(tulip_trial_cold(&lib, &app, 1, 2, &images, &out) == -EINVAL);
    app.capacity--;
    images.app->capacity--;
    assert(tulip_trial_cold(&lib, &app, 1, 1, &images, &out) == -EINVAL);
    app.capacity++;
    assert(tulip_trial_cold(&lib, &app, 1, 1, &images, &out) == -EINVAL);
    images.app->capacity++;
    lib.address++;
    assert(tulip_trial_cold(&lib, &app, 1, 1, &images, &out) == -EINVAL);
    lib.address--;
    assert(tulip_trial_cold(&lib, &app, 1, 1, NULL, &out) == -EINVAL);
    struct tulip_trial_images invalid = { .library = images.library };
    assert(tulip_trial_cold(&lib, &app, 1, 1, &invalid, &out) == -EINVAL);
    invalid.app = invalid.library;
    assert(tulip_trial_cold(&lib, &app, 1, 1, &invalid, &out) == -EINVAL);
    tulip_pending = &lib;
    assert(tulip_trial_cold(&lib, &app, 1, 1, &images, &out) == -ESHUTDOWN);
    tulip_pending = NULL;
    assert(!cold_step && out.app_id == 77);
    assert(images.library == original.library && images.app == original.app);
    release_pair(&images);
    assert(allocations == releases);

    const struct {
        int count, transport;
        struct qcom_scm_qseecom_resp response;
        int rc;
        enum tulip_trial_state hold;
    } cases[] = {
        {1, 0, {U32_MAX, 0, 0}, -EIO, TRIAL_IDLE},
        {1, -EBUSY, {0, 0, 11}, -EBUSY, TRIAL_UNCERTAIN},
        {1, 1, {U32_MAX, 13, 33}, -EIO, TRIAL_UNCERTAIN},
        {1, 0, {1, 0xee02, 33}, -EPROTO, TRIAL_INCOMPLETE},
        {1, 0, {2, 13, 33}, -EPROTO, TRIAL_BLOCKED},
        {1, 0, {1ULL << 32, 0, 0}, -EPROTO, TRIAL_UNCERTAIN},
        {2, 0, {U32_MAX, 0, 0}, -EIO, TRIAL_IDLE},
        {2, -EBUSY, {0, 0xee01, 11}, -EBUSY, TRIAL_UNCERTAIN},
        {2, 1, {U32_MAX, 13, 33}, -EIO, TRIAL_UNCERTAIN},
        {2, 0, {1, 0xee02, 33}, -EPROTO, TRIAL_INCOMPLETE},
        {2, 0, {2, 13, 33}, -EPROTO, TRIAL_BLOCKED},
        {2, 0, {UINT64_MAX, 0, 0}, -EPROTO, TRIAL_UNCERTAIN},
        {2, 0, {0, 0x10000ee01ULL, 11}, -EPROTO, TRIAL_UNCERTAIN},
        {2, 0, {0, 0xee01, 1ULL << 32}, -EPROTO, TRIAL_UNCERTAIN},
        {2, 0, {0, 0xee01, 11}, 0, TRIAL_IDLE},
    };
    for (int cls = ELFCLASS32; cls <= ELFCLASS64; cls++) {
        for (size_t i = 0; i < sizeof(cases) / sizeof(*cases); ++i) {
            int before = locks;
            bool first = cases[i].count == 1;
            cold_step = 0;
            images = stage_pair();
            status = first ? cases[i].transport : 0;
            app_status = first ? 0 : cases[i].transport;
            expected_hold = cases[i].hold;
            if (expected_hold) {
                expected_images = images;
                moving = &images;
            }
            injected = first ? cases[i].response : (struct qcom_scm_qseecom_resp){};
            app_response = cases[i].response;
            assert(tulip_trial_cold(&lib, &app, cls, cls, &images, &out) == cases[i].rc);
            moving = NULL;
            assert(cold_step == cases[i].count && locks == before + 1);
            assert(!qcom_scm_qseecom_call_lock && out.app_id == (cases[i].rc ? 0U : 11U));
            assert(out.transport == cases[i].transport);
            assert(out.response.result == (out.transport ? 0 : cases[i].response.result));
            assert(out.response.resp_type == (out.transport ? 0 : cases[i].response.resp_type));
            assert(out.response.data == (out.transport ? 0 : cases[i].response.data));
            release_pair(&images); /* normal caller cleanup, including errors */
            if (expected_hold) {
                assert(allocations - releases == 2 && out.state == expected_hold);
                assert(tulip_trial_pending.request.op == (first ? TRIAL_LIBRARY : TRIAL_START));
                /* A different caller reuses the synthetic addresses. */
                images = stage_pair();
                original = images;
                out.app_id = 77;
                assert(tulip_trial_cold(&lib, &app, cls, cls, &images, &out) == -ESHUTDOWN);
                assert(tulip_trial_submit(&app, &out) == -ESHUTDOWN);
                assert(out.app_id == 77 && images.library == original.library);
                assert(images.app == original.app);
                release_pair(&images);
                assert(allocations - releases == 2);
                assert(cold_step == cases[i].count);
                fixture_reset();
            }
            assert(allocations == releases);
        }
    }
    printf("PASS ELF32/64 library before app, %zu outcomes, 9 pre-dispatch rejects, "
           "%d images wiped and freed\n", 2 * (sizeof(cases) / sizeof(*cases)), releases);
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
