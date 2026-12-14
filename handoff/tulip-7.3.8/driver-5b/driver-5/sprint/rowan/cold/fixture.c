/* Offline host fixture. No vendor code, kernel modules or real SCM calls. */
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "qseecom-modfd.h"
#include "work/compat/tulip/qseecom-image.h"

typedef uint32_t u32, kuid_t;
typedef uint8_t u8;
typedef uint64_t phys_addr_t;
#define U32_MAX UINT32_MAX
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define sizeof_field(t, f) sizeof(((t *)0)->f)
#define SZ_64K 65536
#define SZ_4M (4U << 20)
#define __user
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, y) ((x) = (y))
#define cpu_to_le32(x) (x)
#define ERR_PTR(x) ((void *)(intptr_t)(x))
#define PTR_ERR(x) ((intptr_t)(x))
#define IS_ERR(x) ((uintptr_t)(x) >= (uintptr_t)-4095)
#define kzalloc(n, g) calloc(1, n)
static int image_allocations;
static bool fail_alloc;
static void *scratch(size_t n)
{
    if (fail_alloc) return NULL;
    image_allocations++;
    return malloc(n);
}
#define kvmalloc(n, g) scratch(n)
#define kfree free
#define kvfree_sensitive(p, n) do { assert(image_allocations-- == 1); memset(p,0,n); free(p); } while (0)
#define container_of(p, t, m) ((t *)((char *)(p) - offsetof(t, m)))
#define swap(a,b) do { typeof(a) t = (a); (a) = (b); (b) = t; } while (0)
#define u64_to_user_ptr(x) ((void *)(uintptr_t)(x))
#define access_ok(p,n) ((uintptr_t)(p) < (1ULL << 48) - (n))
#define FMODE_READ 1
#define FMODE_WRITE 2
#define current_user_ns() (&init_user_ns)
#define current_euid() fixture_uid
#define uid_eq(a,b) ((a) == (b))
#define KUIDT_INIT(x) (x)
#define GLOBAL_ROOT_UID 0
#define capable(c) false
#define nonseekable_open(i,f) (assert(!(i) && (f)->private_data), 0)
#define in_compat_syscall() fixture_compat
#define put_device(d) ((void)(d))
#define put_user(v,p) (*(p) = (v), 0)
#define copy_from_user(d,s,n) copy(d,s,n,false)
#define copy_to_user(d,s,n) copy_out(d,s,n)
struct inode;
struct device;
struct miscdevice { int minor; };
struct cred { u32 euid; };
struct file { int f_mode; struct cred *f_cred; void *private_data; };
struct mutex { bool locked; };
struct kref { int refs; };
static int init_user_ns;
static u32 fixture_uid = 1000;
static bool fixture_compat, fault;
static void kref_get(struct kref *k) { k->refs++; }
static void kref_put(struct kref *k, void (*release)(struct kref *))
{ if (!--k->refs) release(k); }
static void mutex_init(struct mutex *m) { m->locked = false; }
static bool mutex_trylock(struct mutex *m)
{ if (m->locked) return false; m->locked = true; return true; }
static void mutex_lock(struct mutex *m) { assert(mutex_trylock(m)); }
static void mutex_unlock(struct mutex *m) { assert(m->locked); m->locked = false; }
static int copy(void *d, const void *s, size_t n, bool fail)
{ if (fail || !d || !s) return 1; memcpy(d,s,n); return 0; }
static int copy_out(void *d, const void *s, size_t n);

struct dma_buf { struct file *file; size_t size; int refs; u32 data[0xb000/4]; };
struct dma_buf_attachment { struct dma_buf *buf; };
struct iosys_map { void *ptr; };
struct sg_table { void *sgl; unsigned nents; };
static struct file rw = { .f_mode = 3 };
static struct dma_buf buffers[2] = { {.file=&rw,.size=0xb000}, {.file=&rw,.size=0xb000} };
static struct sg_table table = { &rw, 1 };
static int attached, mapped, cpu, vmapped, map_error, vmap_error, sync_error;
static u32 span = 0xb000;
#define DMA_BIDIRECTIONAL 0
#define DMA_FROM_DEVICE 2
static int begin_error, imports;
static bool mutate_export;
#define sg_dma_address(s) (1ULL << 32)
#define sg_dma_len(s) span
#define get_dma_buf(b) ((b)->refs++)
#define dma_buf_put(b) assert(--(b)->refs >= 0)
static struct dma_buf *dma_buf_get(int fd)
{
    imports++;
    if (fd != 0 && fd != 3 && fd != 4) return ERR_PTR(-EBADF);
    int index = fd == 4;
    get_dma_buf(&buffers[index]);
    return &buffers[index];
}
static struct dma_buf_attachment *dma_buf_attach(struct dma_buf *buf, struct device *dev)
{
    struct dma_buf_attachment *a = malloc(sizeof(*a));
    assert(!dev && buf->refs && a);
    a->buf = buf;
    attached++;
    return a;
}
static void dma_buf_detach(struct dma_buf *buf, struct dma_buf_attachment *a)
{ assert(a->buf == buf && buf->refs && --attached >= 0); free(a); }
static struct sg_table *dma_buf_map_attachment_unlocked(struct dma_buf_attachment *a, int d)
{ assert(a->buf->refs && d == DMA_BIDIRECTIONAL); if (map_error) return ERR_PTR(map_error); mapped++; return &table; }
static void dma_buf_unmap_attachment_unlocked(struct dma_buf_attachment *a, struct sg_table *s, int d)
{ assert(d == DMA_BIDIRECTIONAL && s == &table && a->buf->refs && --mapped >= 0); }
static int dma_buf_begin_cpu_access(struct dma_buf *b, int d)
{
    assert(vmapped == (d == DMA_FROM_DEVICE));
    assert(!cpu && ((d == DMA_BIDIRECTIONAL && b->refs == 2) ||
                    (d == DMA_FROM_DEVICE && b->refs == 1)));
    if (begin_error) return begin_error;
    cpu++;
    return 0;
}
static int dma_buf_end_cpu_access(struct dma_buf *b, int d)
{
    assert(vmapped == (d == DMA_FROM_DEVICE));
    assert(!--cpu && ((d == DMA_BIDIRECTIONAL && b->refs == 2) ||
                                  (d == DMA_FROM_DEVICE && b->refs == 1)));
    if (mutate_export) b->data[0] = 0;
    return sync_error;
}
static int dma_buf_vmap_unlocked(struct dma_buf *b, struct iosys_map *m)
{ if (vmap_error) return vmap_error; vmapped++; m->ptr = b->data; return 0; }
static void dma_buf_vunmap_unlocked(struct dma_buf *b, struct iosys_map *m)
{ assert(!--vmapped && m->ptr == b->data); }
#define iosys_map_memcpy_from(p,m,o,n) memcpy(p,(char *)(m)->ptr+(o),n)
#define iosys_map_memcpy_to(m,o,p,n) memcpy((char *)(m)->ptr+(o),p,n)

static struct mutex qcom_scm_qseecom_call_lock;
static int lookup_status, feature_error, send_error, sends, ta_status, allocations;
static u32 app_id = 17, feature_result, result;
static phys_addr_t pa_fixture = 0x100000;
static u32 tz[0xa000/4];
static bool unwritten;
struct qcom_scm_qseecom_resp { uint64_t result, resp_type, data; };
struct qcom_scm_desc { int owner, svc, cmd, arginfo; uint64_t args[5]; };
#define QSEECOM_TZ_OWNER_SIP 2
#define QSEECOM_TZ_OWNER_TZ_APPS 48
#define QSEECOM_TZ_SVC_INFO 6
#define QSEECOM_TZ_SVC_APP_ID_PLACEHOLDER 0
#define QSEECOM_TZ_CMD_INFO_VERSION 3
#define QSEECOM_TZ_CMD_APP_SEND 1
#define QCOM_SCM_ARGS(n, ...) n
#define QSEECOM_RESULT_SUCCESS 0
#define QSEECOM_RESULT_FAILURE UINT32_MAX
#define qcom_tzmem_to_phys(b) pa_fixture
#define qcom_tzmem_alloc(pool,n,g) allocate(n)
#define memzero_explicit(p,n) memset(p,0,n)
#define dma_wmb() ((void)0)
#define dma_rmb() ((void)0)
static void *memchr_inv(void *p, int c, size_t n)
{ for (u8 *q = p; n--; q++) if (*q != c) return q; return NULL; }
static void *allocate(size_t n) { assert(n == sizeof(tz) && !allocations++); return tz; }
static void qcom_tzmem_free(void *p)
{ assert(p == tz && !memchr_inv(p,0,sizeof(tz)) && !--allocations); }
static int qcom_scm_qseecom_app_get_id(const char *name, u32 *id)
{
    assert(!strcmp(name,"keymaster64") || !strcmp(name,"keymaster"));
    *id = app_id;
    return lookup_status;
}
static int __qcom_scm_qseecom_call(struct qcom_scm_desc *d, struct qcom_scm_qseecom_resp *r)
{
    assert(qcom_scm_qseecom_call_lock.locked);
    if (d->owner == 2) {
        assert(d->svc == 6 && d->cmd == 3 && d->arginfo == 1 && d->args[0] == 15);
        r->result = feature_result;
        return feature_error;
    }
    assert(d->owner == 48 && !d->svc && d->cmd == 1 && d->arginfo == 5);
    assert(d->args[0] == app_id && d->args[1] == pa_fixture);
    assert(d->args[3] == pa_fixture + d->args[2] && d->args[2] + d->args[4] == sizeof(tz));
    assert((tz[0] == 0x200 && d->args[2] == 4) || (tz[0] == 0x207 && d->args[2] == 24));
    sends++;
    r->result = result;
    if (!unwritten) tz[d->args[2]/4] = ta_status;
    return send_error;
}

#include "bodies.h"

/* Deterministic interleaving at the point where copy_to_user can sleep. */
static struct file *close_during_copy;
static int copy_out(void *d, const void *s, size_t n)
{
    if (close_during_copy) {
        struct tulip_qsee_file *closing = close_during_copy->private_data;
        struct tulip_resident *app = closing->resident;
        assert(!closing->dev->lock.locked && app->clients == 2);
        assert(!tulip_release(NULL,close_during_copy));
        close_during_copy = NULL;
        assert(app->clients == 1 && app->id == app_id);
    }
    return copy(d,s,n,fault);
}

#define call(cmd,p) tulip_ioctl(&file,cmd,(unsigned long)(p))
static void cold_load(struct file file, struct tulip_qsee_load load)
{
    struct tulip_qsee_file *ctx = file.private_data;
    struct dma_buf *b = &buffers[0];
    Elf32_Ehdr h = { .e_phoff = sizeof(h), .e_phentsize = sizeof(Elf32_Phdr), .e_phnum = 1 };
    Elf32_Phdr p = { .p_filesz = 32 };
    memcpy(h.e_ident, ELFMAG, SELFMAG);
    h.e_ident[EI_DATA] = ELFDATA2LSB;
    h.e_ident[EI_CLASS] = ELFCLASS32;
    h.e_ident[EI_VERSION] = EV_CURRENT;
    memcpy(b->data, &h, sizeof(h));
    memcpy((char *)b->data + sizeof(h), &p, sizeof(p));
    load.mdt_len = sizeof(h) + sizeof(p);
    load.image_len = SZ_4M + 1;
    imports = 0;
    assert(call(TULIP_QSEE_LOAD,&load) == -E2BIG && !imports);
    load.image_len = b->size + 1;
    assert(call(TULIP_QSEE_LOAD,&load) == -EINVAL && !b->refs);
    load.image_len = load.mdt_len + p.p_filesz;
    load.fd = 22;
    assert(call(TULIP_QSEE_LOAD,&load) == -EBADF);
    load.fd = 0;
    size_t original = b->size;
    b->size = 2 * SZ_4M;
    assert(call(TULIP_QSEE_LOAD,&load) == -E2BIG && !b->refs && !image_allocations);
    b->size = 4096;
    assert(call(TULIP_QSEE_LOAD,&load) == -EOPNOTSUPP);
    b->size = original;
    rw.f_mode = FMODE_WRITE;
    assert(call(TULIP_QSEE_LOAD,&load) == -EACCES);
    rw.f_mode = FMODE_READ;
    fail_alloc = true;
    assert(call(TULIP_QSEE_LOAD,&load) == -ENOMEM);
    fail_alloc = false;
    begin_error = -EINTR;
    assert(call(TULIP_QSEE_LOAD,&load) == -EINTR);
    begin_error = 0;
    vmap_error = -ENOMEM;
    assert(call(TULIP_QSEE_LOAD,&load) == -ENOMEM);
    vmap_error = 0;
    sync_error = -EIO;
    assert(call(TULIP_QSEE_LOAD,&load) == -EIO);
    sync_error = 0;
    load.elf_class = ELFCLASS64;
    assert(call(TULIP_QSEE_LOAD,&load) == -EINVAL);
    load.elf_class = ELFCLASS32;
    load.image_len++;
    assert(call(TULIP_QSEE_LOAD,&load) == -EINVAL);
    load.image_len--;
    mutate_export = true;
    assert(call(TULIP_QSEE_LOAD,&load) == -EOPNOTSUPP && !b->data[0]);
    mutate_export = false;
    assert(call(TULIP_QSEE_LOAD,&load) == -ENOEXEC);
    assert(!ctx->resident && !ctx->shared && !ctx->dev->offline && load.id == 9);
    assert(!b->refs && !image_allocations && !cpu && !vmapped && !mapped && !attached && !sends);
    rw.f_mode = FMODE_READ | FMODE_WRITE;
    imports = 0;
    puts("PASS cold LOAD snapshot, independent copy, cleanup and refusal without transport");
}
static void exercise(bool arm, u32 pending)
{
    struct cred cred = {1000};
    struct tulip_qsee_device dev = { .refs = {1}, .ops = tulip_ops };
    struct file file = {3, &cred, &dev.misc};
    struct tulip_qsee_query q = {"keymaster64", 55, 2};
    struct tulip_qsee_load load = { 40, 200, 3, "keymaster", 1, 9 };
    unsigned mem = arm ? TULIP_QSEE_MEM32 : TULIP_QSEE_MEM64;
    unsigned cmd = arm ? TULIP_QSEE_CMD32 : TULIP_QSEE_CMD64;
    union tulip_qsee_request m = {}, get = {}, set = {};
    u32 *data = buffers[0].data, version = 0;
    const u32 record[] = {0x207,4,5,4,5,0};
    fixture_compat = arm;
    sends = result = 0;
    fixture_uid = 2000;
    assert(tulip_open(NULL,&file) == -EACCES);
    fixture_uid = 1000;
    assert(!tulip_open(NULL,&file));
    assert(!call(TULIP_QSEE_VERSION,&version) && version == 0x14);
    fixture_uid = 2000;
    assert(call(TULIP_QSEE_QUERY,&q) == -EACCES);
    fixture_uid = 1000;
    assert(call(TULIP_QSEE_QUERY,NULL) == -EFAULT);
    assert(call(TULIP_QSEE_UNLOAD,NULL) == -EINVAL);
    assert(call(TULIP_QSEE_RECEIVE,NULL) == -EOPNOTSUPP);
    lookup_status = -ENOENT;
    assert(!call(TULIP_QSEE_QUERY,&q) && q.id == 55);
    cold_load(file, load);
    lookup_status = -EEXIST;
    assert(call(TULIP_QSEE_QUERY,&q) == -EIO);
    lookup_status = 0;
    fault = true;
    assert(call(TULIP_QSEE_QUERY,&q) == -EFAULT);
    assert(call(TULIP_QSEE_LOAD,&load) == -EFAULT);
    assert(!imports);
    assert(!dev.apps[0].clients && !dev.apps[1].clients);
    assert(!dev.apps[0].id && !dev.apps[1].id);
    fault = false;
    struct file closing = {3, &cred, &dev.misc};
    assert(!tulip_open(NULL,&closing));
    assert(tulip_ioctl(&closing,TULIP_QSEE_QUERY,(unsigned long)&q) == -EEXIST);
    close_during_copy = &closing;
    fault = true;
    assert(call(TULIP_QSEE_LOAD,&load) == -EFAULT && !close_during_copy);
    assert(!dev.apps[0].clients && !dev.apps[1].clients && dev.refs.refs == 2);
    assert(!dev.apps[0].id && !dev.apps[1].id);
    fault = false;
    if (arm) {
        assert(!call(TULIP_QSEE_LOAD,&load) && load.id == 17);
        m.mem32 = (struct tulip_qsee_mem32){3,4096,0xa080};
        get.cmd32 = (struct tulip_qsee_cmd32){4096,4,4100,0x9ffc};
        set.cmd32 = (struct tulip_qsee_cmd32){4096,24,4120,0x9fe8};
    } else {
        assert(call(TULIP_QSEE_QUERY,&q) == -EEXIST && q.id == 17 && !q.elf_class);
        m.mem64 = (struct tulip_qsee_mem64){3,0,4096,0xa080,0};
        get.cmd64 = (struct tulip_qsee_cmd64){4096,4,0,4100,0x9ffc,0};
        set.cmd64 = (struct tulip_qsee_cmd64){4096,24,0,4120,0x9fe8,0};
    }
    assert(call(TULIP_QSEE_QUERY,&q) == -EBUSY);
    assert(call(arm ? TULIP_QSEE_MEM64 : TULIP_QSEE_MEM32,&m) == -ENOTTY);
    assert(!call(mem,&m));
    if (arm) m.mem32.fd = 0; else m.mem64.fd = 0;
    assert(!call(mem,&m));
    if (arm) m.mem32.fd = 4; else m.mem64.fd = 4;
    map_error = -ENOMEM;
    assert(call(mem,&m) == -ENOMEM);
    map_error = 0;
    table.nents = 2;
    assert(call(mem,&m) == -EOPNOTSUPP);
    table.nents = 1;
    span = 0xa000;
    assert(call(mem,&m) == -EINVAL);
    span = 0xb000;
    assert(mapped == 1 && attached == 1 && buffers[0].refs == 1 && !buffers[1].refs);
    assert(call(cmd,&set) == -EPERM);
    data[0] = 0x999;
    assert(call(cmd,&get) == -EOPNOTSUPP);
    data[0] = 0x200;
    data[1] = 99;
    vmap_error = -ENOMEM;
    assert(call(cmd,&get) == -ENOMEM && !cpu);
    vmap_error = 0;
    app_id++;
    assert(call(cmd,&get) == -ESTALE);
    app_id--;
    feature_result = 1U << 22;
    assert(call(cmd,&get) == -EOPNOTSUPP);
    feature_result = 0;
    feature_error = -EBUSY;
    assert(call(cmd,&get) == -EBUSY);
    feature_error = 0;
    pa_fixture = 1ULL << 32;
    assert(call(cmd,&get) == -EOVERFLOW && !sends);
    /* Xiaomi rejects a 32-bit response whose exclusive end is 4 GiB. */
    pa_fixture -= sizeof(tz);
    assert(call(cmd,&get) == -EOVERFLOW && !sends && !allocations);
    pa_fixture--;
    assert(!call(cmd,&get) && sends == 1 && !allocations);
    data[1] = 99;
    pa_fixture = 0x100000;
    send_error = -EAGAIN;
    assert(call(cmd,&get) == -EAGAIN && data[1] == 99);
    send_error = 0;
    result = UINT32_MAX;
    assert(call(cmd,&get) == -EIO && data[1] == 99);
    result = 0;
    ta_status = -7;
    assert(!call(cmd,&get) && data[1] == (u32)-7 && call(cmd,&set) == -EPERM);
    ta_status = 0;
    sync_error = -EIO;
    assert(call(cmd,&get) == -EIO && call(cmd,&set) == -EPERM);
    sync_error = 0;
    assert(!call(cmd,&get));
    /* Two independent HAL opens sharing the same resident app. */
    struct file peer = {3, &cred, &dev.misc};
    struct tulip_qsee_file *ctx = file.private_data;
    int sent = sends;
    assert(!tulip_open(NULL,&peer));
    struct tulip_qsee_file *other = peer.private_data;
    struct tulip_resident *resident = ctx->resident;
    assert(resident->clients == 1 && resident->id == app_id);
    assert(!strcmp(ctx->name,arm ? "keymaster" : "keymaster64"));
    fault = true;
    assert(tulip_ioctl(&peer,TULIP_QSEE_QUERY,(unsigned long)&q) == -EFAULT);
    assert(tulip_ioctl(&peer,TULIP_QSEE_LOAD,(unsigned long)&load) == -EFAULT);
    fault = false;
    assert(resident->clients == 1 && !other->resident);
    resident->clients = U32_MAX;
    assert(tulip_ioctl(&peer,TULIP_QSEE_QUERY,(unsigned long)&q) == -EOVERFLOW);
    assert(resident->clients == U32_MAX && !other->resident);
    resident->clients = 1;
    /* Occupied slots survive SCM ID changes until their own clients close. */
    app_id++;
    assert(tulip_ioctl(&peer,TULIP_QSEE_QUERY,(unsigned long)&q) == -EEXIST);
    assert(other->resident != resident && other->resident->clients == 1);
    struct file third = {3, &cred, &dev.misc};
    assert(!tulip_open(NULL,&third));
    app_id++;
    assert(tulip_ioctl(&third,TULIP_QSEE_QUERY,(unsigned long)&q) == -EBUSY);
    assert(resident->clients == 1 && other->resident->clients == 1);
    assert(!tulip_release(NULL,&peer));
    assert(tulip_ioctl(&third,TULIP_QSEE_QUERY,(unsigned long)&q) == -EEXIST);
    assert(!tulip_release(NULL,&third));
    app_id -= 2;
    peer.private_data = &dev.misc;
    assert(!tulip_open(NULL,&peer));
    other = peer.private_data;
    assert(tulip_ioctl(&peer,TULIP_QSEE_QUERY,(unsigned long)&q) == -EEXIST);
    assert(other->resident == resident && resident->clients == 2);
    assert(!strcmp(other->name,"keymaster64"));
    assert(!tulip_ioctl(&peer,mem,(unsigned long)&m));
    assert(attached == 2 && mapped == 2 && buffers[1].refs == 1);
    mutex_lock(&ctx->lock);
    assert(call(TULIP_QSEE_UNLOAD,NULL) == -EBUSY);
    assert(resident->clients == 2);
    mutex_unlock(&ctx->lock);
    assert(!call(TULIP_QSEE_UNLOAD,NULL));
    assert(!ctx->version_read && !ctx->shared && !ctx->resident);
    assert(!ctx->name[0] && resident->clients == 1 && resident->id == app_id);
    assert(mapped == 1 && attached == 1 && !buffers[0].refs && buffers[1].refs == 1);
    assert(call(TULIP_QSEE_UNLOAD,NULL) == -EINVAL && sends == sent);
    assert(call(cmd,&get) == -EINVAL && call(mem,&m) == -EINVAL);
    buffers[1].data[0] = 0x200;
    assert(!tulip_ioctl(&peer,cmd,(unsigned long)&get) && sends == sent + 1);
    assert(!tulip_ioctl(&peer,TULIP_QSEE_UNLOAD,0));
    assert(!resident->clients && !resident->id);
    assert(!tulip_release(NULL,&peer) && !mapped && !attached && !buffers[1].refs);
    assert(call(TULIP_QSEE_QUERY,&q) == -EEXIST);
    if (arm) m.mem32.fd = 3; else m.mem64.fd = 3;
    assert(!call(mem,&m) && call(cmd,&set) == -EPERM);
    assert(!call(cmd,&get));
    memcpy(data,record,sizeof(record));
    data[5] = 1;
    assert(call(cmd,&set) == -EOPNOTSUPP);
    data[0] = 0x200;
    assert(!call(cmd,&get));
    memcpy(data,record,sizeof(record));
    assert(!call(cmd,&set) && !data[6]);
    assert(call(cmd,&set) == -EPERM);
    data[0] = 0x200;
    data[1] = 99;
    result = pending;
    unwritten = !pending;
    assert(call(cmd,&get) == -EPROTO && data[1] == 99);
    assert(call(cmd,&get) == -ENODEV && dev.offline);
    assert(call(TULIP_QSEE_UNLOAD,NULL) == -ENODEV);
    assert(!tulip_release(NULL,&file) && dev.refs.refs == 1);
    assert(!dev.apps[0].clients && !dev.apps[1].clients);
    assert(!dev.apps[0].id && !dev.apps[1].id);
    assert(!cpu && !vmapped && !attached && !mapped && !buffers[0].refs && !buffers[1].refs);
    assert(allocations == !!pending && !!tulip_pending == !!pending);
    /* Simulated reset only in the fixture. */
    allocations = 0;
    tulip_pending = NULL;
    unwritten = false;
    printf("PASS host %s dispatch, rollback, DMA, SCM framing, failure/reset case %u\n",
           arm ? "compat" : "native", pending);
}
int main(void)
{
    exercise(false,1);
    exercise(true,2);
    exercise(false,0);
    return 0;
}
