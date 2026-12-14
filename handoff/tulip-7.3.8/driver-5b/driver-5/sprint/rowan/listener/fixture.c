/* Offline deterministic lifetime fixture. No kernel or secure calls. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include "qseecom-abi.h"

typedef unsigned int u32, refcount_t, wait_queue_head_t;
typedef int atomic_t;
#define ERR_PTR(x) ((void *)(intptr_t)(x))
#define IS_ERR(x) ((uintptr_t)(x) >= (uintptr_t)-4095)
#define PTR_ERR(x) ((intptr_t)(x))
#define kzalloc(n, flags) calloc(1, n)
#define kfree free
#define refcount_set(r, n) (*(r) = (n))
#define refcount_inc(r) assert((*(r))++ > 0)
#define refcount_dec_and_test(r) (assert(*(r)), !--*(r))
#define atomic_read(p) (*(p))
#define atomic_set(p,v) (*(p) = (v))
#define atomic_xchg atomic_set
#define init_waitqueue_head(p) (*(p) = 0)
#define wake_up_all(p) (++*(p))
#define wait_event_interruptible(w, condition) ((condition) ? 0 : -EINTR)
static int atomic_cmpxchg(atomic_t *p, int from, int to)
{
    int old = *p;
    if (old == from) *p = to;
    return old;
}
struct mutex { bool locked; };
#define mutex_init(p) ((p)->locked = false)
#define mutex_lock(p) do { assert(!(p)->locked); (p)->locked = true; } while (0)
#define mutex_unlock(p) do { assert((p)->locked); (p)->locked = false; } while (0)
struct xarray { void *slot[8]; struct mutex lock; };
#define xa_lock(x) mutex_lock(&(x)->lock)
#define xa_unlock(x) mutex_unlock(&(x)->lock)
#define xa_load(x,id) (assert((x)->lock.locked), (x)->slot[id])
#define xa_insert(x,id,p,flags) ((x)->slot[id] ? -EBUSY : ((x)->slot[id] = (p), 0))
#define xa_cmpxchg(x,id,old,newp,flags) replace(x,id,old,newp)
static void *replace(struct xarray *x, u32 id, void *old, void *value)
{
    void *p = x->slot[id];
    if (p == old) x->slot[id] = value;
    return p;
}
#define FMODE_READ 1
#define FMODE_WRITE 2
#define DMA_BIDIRECTIONAL 0
#define SZ_4M (4U << 20)
struct device { int dummy; };
struct file { int f_mode; };
struct dma_buf { struct file *file; size_t size; int refs; };
struct dma_buf_attachment { struct dma_buf *buf; };
struct sg_table { void *sgl; unsigned int nents; };
static struct file rw = {3};
static struct dma_buf buffer = {&rw, 4096, 0};
static struct dma_buf_attachment attachment;
static struct sg_table table = {&rw, 1};
static int attach_error, map_error, mapped, releases;
static int cpu, begin_error, end_error;
static int dma_buf_begin_cpu_access(struct dma_buf *b, int dir)
{
    assert(b == &buffer && mapped && !dir && !cpu);
    if (begin_error) return begin_error;
    cpu++;
    return 0;
}
static int dma_buf_end_cpu_access(struct dma_buf *b, int dir)
{
    assert(b == &buffer && mapped && !dir && cpu-- == 1);
    return end_error;
}
static uint64_t fixture_address = 4096, length = 4096;
#define sg_dma_address(s) fixture_address
#define sg_dma_len(s) length
#define get_dma_buf(b) ((b)->refs++)
#define dma_buf_put(b) assert(--(b)->refs >= 0)
static struct dma_buf *dma_buf_get(int fd)
{
    if (fd != 3) return ERR_PTR(-EBADF);
    get_dma_buf(&buffer);
    return &buffer;
}
static struct dma_buf_attachment *dma_buf_attach(struct dma_buf *buf, struct device *device)
{
    assert(buf->refs && device && !attachment.buf);
    if (attach_error) return ERR_PTR(attach_error);
    attachment.buf = buf;
    return &attachment;
}
static struct sg_table *dma_buf_map_attachment_unlocked(struct dma_buf_attachment *a, int dir)
{
    assert(a->buf && !dir && !mapped);
    if (map_error) return ERR_PTR(map_error);
    mapped++;
    return &table;
}
static void dma_buf_unmap_attachment_unlocked(struct dma_buf_attachment *a, struct sg_table *sg, int dir)
{
    assert(a->buf && sg == &table && !dir && !cpu && mapped-- == 1);
    releases++;
}
static void dma_buf_detach(struct dma_buf *buf, struct dma_buf_attachment *a)
{
    assert(!mapped && buf == a->buf && buf->refs);
    a->buf = NULL;
}
#include "listener-bodies.h"

static struct xarray registry;
static struct device device;
static void exercise(bool compat)
{
    struct tulip_listener_map m = {}, other = {};
    union tulip_qsee_request in = {};
    unsigned int cmd = compat ? TULIP_QSEE_LISTENER32 : TULIP_QSEE_LISTENER64;
    if (compat) in.listener32 = (struct tulip_qsee_listener32){5,3,4096,4096};
    else in.listener64 = (struct tulip_qsee_listener64){5,3,1ULL << 32,4096,0};
#define prepare(x) tulip_map_prepare(&(x), &registry, &device, cmd, &in)
#define failed(error) do { \
    assert(prepare(m) == (error)); \
    assert(!registry.slot[5] && !buffer.refs && !attachment.buf && !mapped); \
    m = (struct tulip_listener_map){}; \
} while (0)
    buffer.size = 2 * SZ_4M;
    failed(-E2BIG);
    buffer.size = 4096;
    rw.f_mode = FMODE_READ;
    failed(-EACCES);
    rw.f_mode = 3;
    attach_error = -EPERM;
    failed(-EPERM);
    attach_error = 0;
    map_error = -ENOMEM;
    failed(-ENOMEM);
    map_error = 0;
    table.nents = 2;
    failed(-EOPNOTSUPP);
    table.nents = 1;
    length--;
    failed(-EINVAL);
    length++;
    fixture_address = (1ULL << 32) - length;
    failed(-EOVERFLOW);
    fixture_address--;
    assert(!prepare(m) && !tulip_listener_get(&registry, 5));
    assert(prepare(other) == -EBUSY && buffer.refs == 1);
    assert(!tulip_map_stop(&m) && !mapped && !buffer.refs);
    m = (struct tulip_listener_map){};
    assert(!prepare(m) && !tulip_map_begin_register(&m));
    assert(tulip_map_registered(&m, false) == -EACCES && !mapped && !buffer.refs);
    m = (struct tulip_listener_map){};
    assert(!prepare(m) && !tulip_map_begin_register(&m));
    assert(tulip_map_stop(&m) == -EINPROGRESS);
    assert(tulip_map_deregistered(&m, 0) == -EINVAL && mapped && buffer.refs);
    assert(tulip_map_registered(&m, true) == -ENODEV && mapped);
    assert(!tulip_map_deregistered(&m, 0) && !mapped && !buffer.refs);
    m = (struct tulip_listener_map){};
    assert(!prepare(m) && !tulip_map_begin_register(&m) && !tulip_map_registered(&m, true));
    struct tulip_listener *held = tulip_listener_get(&registry, 5);
    assert(held == m.owner && held->refs == 3);
    begin_error = -EIO;
    assert(tulip_map_post(&m) == -EIO && !cpu && held->state == TULIP_IDLE);
    begin_error = 0;
    for (int round = 0; round < 2; ++round) {
        assert(!tulip_map_post(&m) && cpu);
        assert(tulip_map_take_reply(&m) == -EINTR && cpu && m.in_flight);
        assert(tulip_map_complete(&m) == -EBUSY && m.in_flight);
        assert(!tulip_listener_wait(held, false));
        assert(!tulip_listener_reply(held) && tulip_listener_reply(held) == -EBUSY);
        assert(!tulip_map_take_reply(&m) && !cpu);
        assert(tulip_map_post(&m) == -EBUSY);
        if (!round) assert(!tulip_map_complete(&m));
    }
    int before = releases;
    assert(tulip_map_stop(&m) == -EBUSY && !tulip_listener_get(&registry, 5));
    assert(tulip_map_deregistered(&m, 0) == -EBUSY && mapped);
    assert(tulip_map_complete(&m) == -ENODEV && !m.in_flight);
    assert(!tulip_map_stop(&m));
    assert(tulip_map_deregistered(&m, -EBUSY) == -EBUSY);
    assert(tulip_map_deregistered(&m, 1) == -EIO);
    assert(tulip_map_deregistered(&m, -EIO) == -EIO);
    assert(prepare(other) == -EBUSY && mapped && releases == before && attachment.buf);
    assert(!tulip_map_deregistered(&m, 0));
    assert(tulip_map_deregistered(&m, 0) == -EINVAL && releases == before + 1);
    assert(!mapped && !attachment.buf && buffer.refs == 1 && held->refs == 1);
    assert(!prepare(other) && buffer.refs == 2);
    assert(tulip_listener_reply(held) == -ENODEV);
    tulip_listener_remove(&registry, held);
    assert(registry.slot[5] == other.owner);
    tulip_listener_put(held);
    assert(!tulip_map_stop(&other) && !buffer.refs && !mapped && !attachment.buf);
    for (int fail_end = 0; fail_end <= 1; ++fail_end) {
        m = (struct tulip_listener_map){};
        assert(!prepare(m) && !tulip_map_begin_register(&m) && !tulip_map_registered(&m, true));
        assert(!tulip_map_post(&m) && cpu && !tulip_listener_wait(m.owner, false));
        if (fail_end) {
            assert(!tulip_listener_reply(m.owner));
            end_error = -EIO;
            assert(tulip_map_take_reply(&m) == -EIO && !cpu && m.state == TULIP_MAP_DRAINING);
            end_error = 0;
        }
        assert(tulip_map_stop(&m) == -EBUSY && cpu == !fail_end);
        assert(tulip_map_deregistered(&m, 0) == -EBUSY && mapped);
        assert(tulip_map_complete(&m) == -ENODEV && !cpu);
        assert(!tulip_map_deregistered(&m, 0) && !buffer.refs && !mapped);
    }
    fixture_address = 4096;
    printf("PASS listener %s mapping, two replies, cancellation, delayed teardown and ID reuse\n",
           compat ? "compat" : "native");
}
int main(void)
{
    exercise(false);
    exercise(true);
    return 0;
}
