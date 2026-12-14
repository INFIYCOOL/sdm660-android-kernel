/* Single-worker userspace review fixture. No kernel memory or hardware. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "qseecom-image.h"

typedef uint32_t u32;
typedef int atomic_t, refcount_t, wait_queue_head_t;
struct mutex { int held; };
struct xarray { void *entry; };
struct device { int id; };
struct file { unsigned f_mode; };
struct dma_buf { size_t size; struct file *file; int refs; };
struct dma_buf_attachment { struct dma_buf *buf; };
struct scatterlist { uint64_t addr; unsigned len; };
struct sg_table { struct scatterlist *sgl; unsigned nents; };
struct iosys_map { unsigned char *ptr; };
enum dma_data_direction { DMA_BIDIRECTIONAL, DMA_TO_DEVICE, DMA_FROM_DEVICE };
#include "api.h"

#define SZ_4M (4U << 20)
#define FMODE_READ 1
#define FMODE_WRITE 2
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define kzalloc(n, g) calloc(1, n)
#define kfree free
#define kvmalloc(n, g) allocate_image(n)
#define kvfree_sensitive(p, n) release_image(p, n)
#define sg_dma_address(s) ((s)->addr)
#define sg_dma_len(s) ((s)->len)
#define mutex_init(m) ((m)->held = 0)
#define mutex_lock(m) assert(!(m)->held++)
#define mutex_unlock(m) assert(!--(m)->held)
#define get_dma_buf(b) ((b)->refs++)
#define refcount_set(r, n) (*(r) = (n))
#define refcount_dec_and_test(r) (!--*(r))
#define refcount_inc(r) (++*(r))
#define atomic_set(r, n) (*(r) = (n))
#define atomic_read(r) (*(r))
#define atomic_xchg(r, n) (*(r) = (n))
static int atomic_cmpxchg(int *r, int from, int to);
#define init_waitqueue_head(w) (*(w) = 0)
#define wake_up_all(w) (++*(w))
#define wait_event_interruptible(w, cond) ((cond) ? 0 : -EINTR)
#define xa_lock(x) ((void)(x))
#define xa_unlock(x) ((void)(x))
#define xa_load(x, id) ((void)(id), (x)->entry)
#define xa_insert(x, id, p, g) ((x)->entry ? -EBUSY : ((x)->entry = (p), 0))
#define xa_cmpxchg(x, id, p, v, g) ((x)->entry == (p) ? ((x)->entry = (v), (p)) : NULL)

static char trace[64];
static unsigned count;
static void event(char c) { assert(count + 1 < sizeof(trace)); trace[count++] = c; }
static void expect(const char *s)
{
    assert(!strcmp(trace, s));
    memset(trace, 0, sizeof(trace));
    count = 0;
}
static struct file file = { FMODE_READ };
static struct dma_buf buf = { 2 * SZ_4M, &file, 0 };
static struct dma_buf_attachment attachment = { &buf };
static struct scatterlist sg = { 0x1000, SZ_4M };
static struct sg_table table = { &sg, 1 };
static int begin_rc, map_rc, end_rc;
static unsigned char bytes[SZ_4M];
static bool mapped, cpu, attached;
static size_t allocated;
static void *allocate_image(size_t n)
{
    assert(!allocated && n && n <= SZ_4M);
    allocated = n;
    event('L');
    return malloc(n);
}
static void release_image(void *p, size_t n)
{
    assert(p && allocated == n && !cpu && !mapped && !buf.refs);
    memset(p, 0, n);
    allocated = 0;
    free(p);
    event('F');
}
#include "qseecom-listener-map.h"

static struct tulip_listener *held;
static bool cancel_begin, cancel_end;
static int atomic_cmpxchg(int *r, int from, int to)
{
    int old = *r;
    if (old == from) {
        if (to == TULIP_READY) {
            assert(cpu && attached && mapped);
            event('R');
        }
        *r = to;
    }
    return old;
}
struct dma_buf *dma_buf_get(int fd) { assert(!fd); buf.refs++; event('G'); return &buf; }
void dma_buf_put(struct dma_buf *b)
{
    assert(b == &buf && b->refs > 0);
    if (!--b->refs) assert(!mapped && !attached && !cpu);
    event('P');
}
int dma_buf_begin_cpu_access(struct dma_buf *b, enum dma_data_direction d)
{
    assert(b == &buf && b->refs && mapped && !cpu);
    assert(d == (attached ? DMA_BIDIRECTIONAL : DMA_FROM_DEVICE));
    if (attached) assert(held && held->state == TULIP_IDLE);
    event('B');
    if (cancel_begin) tulip_listener_cancel(held);
    cpu = !begin_rc;
    return begin_rc;
}
int dma_buf_end_cpu_access(struct dma_buf *b, enum dma_data_direction d)
{
    assert(b == &buf && b->refs && mapped && cpu);
    assert(d == (attached ? DMA_BIDIRECTIONAL : DMA_FROM_DEVICE));
    if (attached) assert(held && (held->state == TULIP_RESUMING || held->state == TULIP_STOPPED));
    event('E');
    if (cancel_end) tulip_listener_cancel(held);
    cpu = false;
    return end_rc;
}
int dma_buf_vmap_unlocked(struct dma_buf *b, struct iosys_map *m)
{
    assert(b->refs && !mapped); event('V');
    if (map_rc) return map_rc;
    mapped = true; m->ptr = bytes; return 0;
}
void dma_buf_vunmap_unlocked(struct dma_buf *b, struct iosys_map *m)
{
    assert(b->refs && mapped && !cpu && m->ptr == bytes); event('U'); mapped = false;
}
static void iosys_map_memcpy_from(void *dst, struct iosys_map *m, size_t off, size_t n)
{
    assert(cpu && mapped && !off && n == allocated && n <= sizeof(bytes));
    event('C'); memcpy(dst, m->ptr, n);
}
struct dma_buf_attachment *dma_buf_attach(struct dma_buf *b, struct device *dev)
{
    assert(dev && b->refs && !attached); event('A'); attached = true; return &attachment;
}
struct sg_table *dma_buf_map_attachment_unlocked(struct dma_buf_attachment *a, enum dma_data_direction d)
{
    assert(a == &attachment && attached && !mapped && d == DMA_BIDIRECTIONAL);
    event('M'); mapped = true; return &table;
}
void dma_buf_unmap_attachment_unlocked(struct dma_buf_attachment *a, struct sg_table *t,
                                       enum dma_data_direction d)
{
    assert(a == &attachment && attached && mapped && !cpu && d == DMA_BIDIRECTIONAL && t == &table);
    event('U'); mapped = false;
}
void dma_buf_detach(struct dma_buf *b, struct dma_buf_attachment *a)
{
    assert(b->refs && a == &attachment && attached && !mapped); event('D'); attached = false;
}
#include "stage.h"

static void cold(void)
{
    Elf32_Ehdr h = { .e_phoff = sizeof(h), .e_phnum = 1, .e_phentsize = sizeof(Elf32_Phdr) };
    Elf32_Phdr ph = { .p_filesz = 32 };
    struct tulip_qsee_load load = { .name = "keymaster", .elf_class = ELFCLASS32,
        .mdt_len = sizeof(h) + sizeof(ph), .image_len = sizeof(h) + sizeof(ph) + 32 };
    memcpy(h.e_ident, ELFMAG, SELFMAG);
    h.e_ident[EI_CLASS] = ELFCLASS32;
    h.e_ident[EI_VERSION] = EV_CURRENT;
    h.e_ident[EI_DATA] = ELFDATA2LSB;
    memcpy(bytes, &h, sizeof(h)); memcpy(bytes + sizeof(h), &ph, sizeof(ph));
    assert(tulip_stage_image(&load) == -E2BIG); expect("GP");
    buf.size = SZ_4M + 1;
    assert(tulip_stage_image(&load) == -E2BIG); expect("GP");
    buf.size = SZ_4M;
    assert(tulip_stage_image(&load) == -EOPNOTSUPP); expect("GLVBCEUPF");
    buf.size = 4096;
    assert(tulip_stage_image(&load) == -EOPNOTSUPP); expect("GLVBCEUPF");
    map_rc = -ENOMEM;
    assert(tulip_stage_image(&load) == -ENOMEM); expect("GLVPF");
    map_rc = 0;
    begin_rc = -EINTR;
    assert(tulip_stage_image(&load) == -EINTR); expect("GLVBUPF");
    begin_rc = 0; end_rc = -EIO;
    assert(tulip_stage_image(&load) == -EIO); expect("GLVBCEUPF");
    end_rc = 0;
    buf.size = load.image_len = SZ_4M;
    ph.p_filesz = load.image_len - load.mdt_len;
    memcpy(bytes + sizeof(h), &ph, sizeof(ph));
    assert(tulip_stage_image(&load) == -EOPNOTSUPP); expect("GLVBCEUPF");
    load.image_len++;
    assert(tulip_stage_image(&load) == -E2BIG); expect("");
    assert(!buf.refs && !mapped && !cpu && !allocated);
    puts("PASS cold image and backing caps, live vmap, failed vmap/begin/end and cleanup");
}

static struct xarray registry;
static struct device dev;
static struct tulip_listener_map m;
static union tulip_qsee_request in;

static void activate(unsigned cmd)
{
    assert(!registry.entry && !buf.refs && !held && !cpu && !attached && !mapped);
    m = (struct tulip_listener_map){};
    assert(!tulip_map_prepare(&m, &registry, &dev, cmd, &in)); expect("GAM");
    assert(!tulip_map_begin_register(&m) && !tulip_map_registered(&m, true));
    held = tulip_listener_get(&registry, 1);
    assert(held && held == m.owner && held->refs == 3);
}

static void retire(void)
{
    assert(m.state == TULIP_MAP_DRAINING && !m.in_flight && !m.cpu_access && !cpu);
    assert(tulip_map_deregistered(&m, -EBUSY) == -EBUSY);
    assert(tulip_map_deregistered(&m, 1) == -EIO);
    assert(held == registry.entry && held->refs == 3 && mapped && attached);
    assert(!tulip_listener_get(&registry, 1)); expect("");
    assert(!tulip_map_deregistered(&m, 0)); expect("UD");
    assert(m.state == TULIP_MAP_RETIRED && !m.owner && !registry.entry && !mapped && !attached);
    assert(held->refs == 1 && held->slot.buf == &buf && buf.refs == 1);
    assert(tulip_listener_wait(held, false) == -ENODEV);
    assert(tulip_map_deregistered(&m, 0) == -EINVAL);
    tulip_listener_put(held); held = NULL; expect("P");
    assert(!buf.refs);
}

static void delivered(void)
{
    assert(!tulip_map_post(&m)); expect("BR");
    assert(cpu && m.cpu_access && m.in_flight && held->state == TULIP_READY);
    assert(!tulip_listener_wait(held, false));
    assert(tulip_map_post(&m) == -EBUSY && tulip_map_complete(&m) == -EBUSY);
    assert(tulip_map_take_reply(&m) == -EINTR && cpu && m.cpu_access); expect("");
}

static void delayed_drain(unsigned cmd, bool fail_end)
{
    activate(cmd);
    delivered();
    tulip_listener_cancel(held);
    assert(tulip_map_take_reply(&m) == -ENODEV);
    assert(tulip_map_stop(&m) == -EBUSY);
    assert(tulip_map_deregistered(&m, 0) == -EBUSY);
    assert(tulip_map_stop(&m) == -EBUSY && cpu && m.cpu_access && m.in_flight);
    assert(registry.entry == held && attached && mapped && buf.refs == 1); expect("");
    /* The worker is now told CPU users and transport have quiesced. */
    if (fail_end) {
        end_rc = -EIO;
        assert(tulip_map_complete(&m) == -EIO); expect("E");
        end_rc = 0;
        assert(!cpu && !m.cpu_access && m.in_flight && mapped);
        assert(tulip_map_deregistered(&m, 0) == -EBUSY);
    }
    assert(tulip_map_complete(&m) == -ENODEV); expect(fail_end ? "" : "E");
    assert(tulip_map_complete(&m) == -EINVAL);
    retire();
}

static void listener(unsigned cmd)
{
    in = (union tulip_qsee_request){};
    if (cmd == TULIP_QSEE_LISTENER32)
        in.listener32 = (struct tulip_qsee_listener32){ .id = 1, .length = 4096, .base = 4096 };
    else
        in.listener64 = (struct tulip_qsee_listener64){ .id = 1, .length = 4096, .base = 4096 };
    file.f_mode = FMODE_READ | FMODE_WRITE;
    const size_t oversized[] = { SZ_4M + 1, 2 * SZ_4M };
    for (size_t i = 0; i < sizeof(oversized) / sizeof(*oversized); i++) {
        buf.size = oversized[i];
        m = (struct tulip_listener_map){};
        assert(tulip_map_prepare(&m, &registry, &dev, cmd, &in) == -E2BIG); expect("GP");
        assert(!registry.entry && !buf.refs && !attached && !mapped);
    }
    buf.size = SZ_4M;
    m = (struct tulip_listener_map){};
    assert(!tulip_map_prepare(&m, &registry, &dev, cmd, &in)); expect("GAM");
    assert(!tulip_map_begin_register(&m));
    assert(tulip_map_stop(&m) == -EINPROGRESS && mapped && registry.entry);
    assert(tulip_map_registered(&m, true) == -ENODEV && m.state == TULIP_MAP_DRAINING);
    assert(tulip_map_deregistered(&m, -EBUSY) == -EBUSY && mapped && registry.entry);
    assert(!tulip_map_deregistered(&m, 0)); expect("UDP");
    assert(!registry.entry && !buf.refs);
    activate(cmd);
    begin_rc = -EINTR;
    assert(tulip_map_post(&m) == -EINTR); expect("B");
    assert(!cpu && !m.cpu_access && !m.in_flight && held->state == TULIP_IDLE);
    assert(m.state == TULIP_MAP_ACTIVE && mapped && registry.entry == held);
    begin_rc = 0;
    assert(!tulip_map_stop(&m)); retire();

    activate(cmd);
    for (int round = 0; round < 2; round++) {
        delivered();
        assert(!tulip_listener_reply(held));
        assert(!tulip_map_take_reply(&m)); expect("E");
        assert(!cpu && !m.cpu_access && m.in_flight && held->state == TULIP_RESUMING);
        assert(tulip_map_take_reply(&m) == -EINVAL);
        assert(!tulip_map_complete(&m) && held->state == TULIP_IDLE); expect("");
    }
    assert(!tulip_map_stop(&m)); retire();

    /* Cancellation can occur while either exporter callback is running. */
    for (int fail = 0; fail <= 1; fail++) {
        activate(cmd);
        cancel_begin = true;
        end_rc = fail ? -EIO : 0;
        assert(tulip_map_post(&m) == -ENODEV); expect("BE");
        cancel_begin = false; end_rc = 0;
        assert(!cpu && !m.in_flight && !m.cpu_access);
        if (fail) assert(m.state == TULIP_MAP_DRAINING);
        assert(!tulip_map_stop(&m)); retire();
    }

    for (int fail = 0; fail <= 1; fail++) {
        activate(cmd);
        delivered();
        assert(!tulip_listener_reply(held));
        cancel_end = !fail;
        end_rc = fail ? -EIO : 0;
        assert(tulip_map_take_reply(&m) == (fail ? -EIO : -ENODEV)); expect("E");
        cancel_end = false; end_rc = 0;
        assert(!cpu && !m.cpu_access && m.in_flight && held->state == TULIP_STOPPED);
        if (fail) assert(m.state == TULIP_MAP_DRAINING);
        assert(tulip_map_stop(&m) == -EBUSY && tulip_map_deregistered(&m, 0) == -EBUSY);
        assert(tulip_map_complete(&m) == -ENODEV); expect("");
        retire();
    }
    delayed_drain(cmd, false);
    delayed_drain(cmd, true);
    printf("PASS listener%u backing cap, callback order, wait retry, errors, cancellation, drain and final put\n",
           cmd == TULIP_QSEE_LISTENER32 ? 32 : 64);
}

int main(void)
{
    cold();
    listener(TULIP_QSEE_LISTENER32);
    listener(TULIP_QSEE_LISTENER64);
}
