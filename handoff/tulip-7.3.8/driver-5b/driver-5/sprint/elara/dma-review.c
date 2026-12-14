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
#define kvmalloc(n, g) malloc(n)
#define kvfree_sensitive(p, n) do { memset(p, 0, n); free(p); } while (0)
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
static int atomic_cmpxchg(int *r, int from, int to)
{
    int old = *r;
    if (old == from) *r = to;
    return old;
}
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
static struct scatterlist sg = { 0x1000, 2 * SZ_4M };
static struct sg_table table = { &sg, 1 };
static int begin_rc, map_rc, end_rc;
static unsigned char bytes[128];
static bool mapped, cpu, attached;
struct dma_buf *dma_buf_get(int fd) { assert(!fd); buf.refs++; event('G'); return &buf; }
void dma_buf_put(struct dma_buf *b) { assert(b == &buf && --b->refs >= 0); event('P'); }
int dma_buf_begin_cpu_access(struct dma_buf *b, enum dma_data_direction d)
{
    assert(b->refs && !cpu && d == DMA_FROM_DEVICE);
    event('B'); cpu = !begin_rc; return begin_rc;
}
int dma_buf_end_cpu_access(struct dma_buf *b, enum dma_data_direction d)
{
    assert(b->refs && cpu && d == DMA_FROM_DEVICE);
    event('E'); cpu = false; return end_rc;
}
int dma_buf_vmap_unlocked(struct dma_buf *b, struct iosys_map *m)
{
    assert(b->refs && !mapped); event('V');
    if (map_rc) return map_rc;
    mapped = true; m->ptr = bytes; return 0;
}
void dma_buf_vunmap_unlocked(struct dma_buf *b, struct iosys_map *m)
{
    assert(b->refs && mapped && m->ptr == bytes); event('U'); mapped = false;
}
static void iosys_map_memcpy_from(void *dst, struct iosys_map *m, size_t off, size_t n)
{
    assert(cpu && mapped && !off && n <= sizeof(bytes)); event('C'); memcpy(dst, m->ptr, n);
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
    assert(a == &attachment && attached && mapped && d == DMA_BIDIRECTIONAL && t == &table);
    event('U'); mapped = false;
}
void dma_buf_detach(struct dma_buf *b, struct dma_buf_attachment *a)
{
    assert(b->refs && a == &attachment && attached && !mapped); event('D'); attached = false;
}
#include "qseecom-listener-map.h"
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
    assert(tulip_stage_image(&load) == -EOPNOTSUPP); expect("GBVCUEP");
    printf("Observed %u-byte copy with %zu-byte exporter reaching vmap\n", load.image_len, buf.size);
    begin_rc = -EINTR;
    assert(tulip_stage_image(&load) == -EINTR); expect("GBP");
    begin_rc = 0; map_rc = -ENOMEM; end_rc = -EIO;
    assert(tulip_stage_image(&load) == -ENOMEM); expect("GBVEP");
    map_rc = 0;
    assert(tulip_stage_image(&load) == -EIO); expect("GBVCUEP");
    assert(!buf.refs && !mapped && !cpu);
    puts("PASS cold copy, begin failure, simultaneous map/end errors and end failure");
}

static void listener(unsigned cmd)
{
    struct xarray registry = {};
    struct device dev = {};
    struct tulip_listener_map m = {};
    union tulip_qsee_request in = {};
    if (cmd == TULIP_QSEE_LISTENER32)
        in.listener32 = (struct tulip_qsee_listener32){ .id = 1, .length = 4096, .base = 4096 };
    else
        in.listener64 = (struct tulip_qsee_listener64){ .id = 1, .length = 4096, .base = 4096 };
    file.f_mode = FMODE_READ | FMODE_WRITE;
    assert(!tulip_map_prepare(&m, &registry, &dev, cmd, &in)); expect("GAM");
    assert(!tulip_map_begin_register(&m));
    assert(tulip_map_stop(&m) == -EINPROGRESS && mapped && registry.entry);
    assert(tulip_map_registered(&m, true) == -ENODEV && m.state == TULIP_MAP_DRAINING);
    assert(tulip_map_deregistered(&m, -EBUSY) == -EBUSY && mapped && registry.entry);
    assert(!tulip_map_deregistered(&m, 0)); expect("UDP");
    assert(!registry.entry && !buf.refs);
    m = (struct tulip_listener_map){};
    assert(!tulip_map_prepare(&m, &registry, &dev, cmd, &in)); expect("GAM");
    assert(!tulip_map_begin_register(&m) && !tulip_map_registered(&m, true));
    struct tulip_listener *held = tulip_listener_get(&registry, 1);
    assert(held && !tulip_map_post(&m) && !tulip_listener_wait(held, false));
    assert(!tulip_listener_reply(held) && !tulip_listener_wait(held, true));
    assert(!tulip_map_complete(&m)); expect("");
    assert(!tulip_map_post(&m) && tulip_map_stop(&m) == -EBUSY);
    assert(tulip_map_deregistered(&m, 0) == -EBUSY && mapped);
    assert(tulip_map_complete(&m) == -ENODEV && !m.in_flight);
    assert(!tulip_map_deregistered(&m, 0)); expect("UD");
    assert(!registry.entry && buf.refs == 1 && !mapped && !attached);
    tulip_listener_put(held); expect("P");
    assert(!buf.refs);
    printf("PASS listener%u cancellation, late acceptance, busy retry, reply, drain and retained ref\n",
           cmd == TULIP_QSEE_LISTENER32 ? 32 : 64);
}

int main(void)
{
    cold();
    listener(TULIP_QSEE_LISTENER32);
    listener(TULIP_QSEE_LISTENER64);
}
