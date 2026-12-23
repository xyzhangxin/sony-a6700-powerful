/* P67 Standardized Loader Microkernel v1 (Freestanding AArch64 PIC Core).
 *
 * Implements:
 *  - A/B atomic user config (/setting/pb/config.a & config.b)
 *  - Per-app crash watchdog (/setting/pb/pending.log) & Safe Mode escape hatch
 *  - Ed25519-signed Boot Schedule Policy (/setting/pb/schedule.pbs + .prev fallback)
 *  - Ed25519-signed App Package discovery (/setting/pb/apps/ .p67 files) + Dev Mode gating
 *  - Static address-claim conflict detection & base prerequisite verification
 *  - Dynamic DAG topological scheduler (hard requires + soft after/before + schedule rank)
 *  - Non-blocking Deferred Retry Queue (PB_RETRY_TRANSIENT yields to unrelated phases)
 *  - Unified Type A declarative RAM patch apply/revert engine & Type B FL23A1L1 PIC host
 *  - Shared per-app state (4 KiB), named service bus, and runtime manual load/stop API
 */
#include "pb_format.h"
#include "pb_app.h"
#include "pb_ed25519.h"
#include "pb_keys.h"

static int pb_pkg_requires_root(u32 kind) {
    return kind == PB_KIND_CORE_UPDATE || kind == PB_KIND_WEBUI_UPDATE;
}

static int pb_pkg_is_feature(u32 kind) {
    return kind == PB_KIND_PATCH || kind == PB_KIND_NATIVE_PIC || kind == PB_KIND_ASSET;
}

static int pb_dev_signer_enabled(u32 flags) {
#ifdef PB_DISABLE_DEV_SIGNER
    (void)flags;
    return 0;
#else
    return !!(flags & PB_CFG_DEV_MODE);
#endif
}
#include "pb_look_format.h"
#include "pb_cp_dmm.h"
#include "pb_clook_registry.h"
#ifdef PB_NC_PREVIEW_TRIAL
#include "pb_clook_field_provider.h"
#endif

/* Keep this list tied to execution support in this build, not to reserved
 * manifest bits. Admission and boot must make the same decision. */
#define PB_SUPPORTED_EXEC_CAPS (PB_CAP_RAM_PATCH | PB_CAP_CP_DMM | PB_CAP_UI_MENU | PB_CAP_FS_DATA | PB_CAP_NET_HTTP | PB_CAP_FLASH_TX)
#define PB_EXEC_CAP_UNSUPPORTED (-93L)

/* Shared AP Creative Look registry published on PowerBox named service bus */
static struct pb_clook_registry g_clook_registry;

static int pb_exec_caps_supported(const struct pb_manifest_hdr *manifest) {
    return !(manifest->capabilities_mask & ~(u64)PB_SUPPORTED_EXEC_CAPS);
}

/* Freestanding memcpy/memset/memcmp/strcmp helpers */
__attribute__((visibility("hidden")))
void *memcpy(void *dst, const void *src, unsigned long n) {
    volatile u8 *d = dst;
    const volatile u8 *s = src;
    for (unsigned long i = 0; i < n; ++i) d[i] = s[i];
    return dst;
}

__attribute__((visibility("hidden")))
void *memset(void *dst, int v, unsigned long n) {
    volatile u8 *d = dst;
    for (unsigned long i = 0; i < n; ++i) d[i] = (u8)v;
    return dst;
}

#include "pb_freestanding.h"

static long pb_mem_read_safe(u64 va, void *out, u32 bytes) {
    if (!va || !out || !bytes) return -22;
    int pfd[2] = {-1, -1};
    if (pb_sc(SYS_PIPE2, (long)pfd, O_CLOEXEC, 0, 0, 0, 0) != 0) return -5;
    long w = pb_sc(SYS_WRITE, pfd[1], (long)va, bytes, 0, 0, 0);
    long r = (w == (long)bytes) ? pb_sc(SYS_READ, pfd[0], (long)out, bytes, 0, 0, 0) : -14;
    pb_sc(SYS_CLOSE, pfd[0], 0, 0, 0, 0, 0);
    pb_sc(SYS_CLOSE, pfd[1], 0, 0, 0, 0, 0);
    return (r == (long)bytes) ? 0 : -14;
}

static void pb_cache_sync(u64 at, u64 n) {
    u64 ctr = 0;
    __asm__ volatile("mrs %0, ctr_el0" : "=r"(ctr));
    u64 ds = 4ULL << ((ctr >> 16) & 15u);
    u64 is = 4ULL << (ctr & 15u);
    if (!ds) ds = 64u;
    if (!is) is = 64u;
    u64 end = at + n;
    for (u64 p = at & ~(ds - 1u); p < end; p += ds)
        __asm__ volatile("dc cvau, %0" :: "r"(p) : "memory");
    __asm__ volatile("dsb ish" ::: "memory");
    for (u64 p = at & ~(is - 1u); p < end; p += is)
        __asm__ volatile("ic ivau, %0" :: "r"(p) : "memory");
    __asm__ volatile("dsb ish; isb" ::: "memory");
}

/* ---- Bounded FL23A1L1 PIC Container Loader ---- */
static u32 a1_u32(const u8 *p) { u32 v = 0; for (u32 i = 0; i < 4; ++i) v |= (u32)p[i] << (8 * i); return v; }
static u64 a1_u64(const u8 *p) { u64 v = 0; for (u32 i = 0; i < 8; ++i) v |= (u64)p[i] << (8 * i); return v; }
static u64 a1_align(u64 n, u64 a) { return (n + a - 1u) & ~(a - 1u); }
static int a1_span(u64 at, u64 n, u64 limit) { return at <= limit && n <= limit - at; }

static long pb_a1_load_impl(const u8 *p, u64 n, const u8 *expected_sha, struct pb_a1_loaded *out) {
    if (!p || !out || n < 128u || n > PB_MAX_PKG_BYTES) return -22;
    memset(out, 0, sizeof(*out));
    out->version = 1;
    if (expected_sha) {
        u8 d[32];
        pb_sha256_calc(p, (u32)n, d);
        if (!pb_memeq(d, expected_sha, 32)) { out->error = -74; return -74; }
    }
    static const u8 magic[8] = {'F','L','2','3','A','1','L','1'};
    if (!pb_memeq(p, magic, 8) || a1_u32(p + 8) != 1u || a1_u32(p + 12) != 128u || a1_u64(p + 16) != n) {
        out->error = -22;
        return -22;
    }
    u64 mem_sz = a1_u64(p + 24), entry = a1_u64(p + 32);
    u32 segs = a1_u32(p + 40), relocs = a1_u32(p + 44);
    u64 seg_tab = a1_u64(p + 48), rel_tab = a1_u64(p + 56);
    if (!mem_sz || mem_sz > 8u * 1024u * 1024u || (mem_sz & 4095u) || !segs || segs > 8u || relocs > 64u ||
        seg_tab != 128u || rel_tab != 128u + (u64)segs * 40u) {
        out->error = -22;
        return -22;
    }
    long allocated = pb_sc(SYS_MMAP, 0, (long)mem_sz, 3, 0x22, -1, 0);
    if ((u64)allocated >= (u64)-4095LL) { out->error = allocated; return allocated; }
    u64 base = (u64)allocated;
    out->mapping = base;
    out->bytes = mem_sz;
    u8 *dest = (u8 *)base;
    memset(dest, 0, mem_sz);
    for (u32 i = 0; i < segs; ++i) {
        const u8 *s = p + seg_tab + (u64)i * 40u;
        u64 off = a1_u64(s), at = a1_u64(s + 8), filesz = a1_u64(s + 16), memsz = a1_u64(s + 24);
        if (!a1_span(off, filesz, n) || !a1_span(at, memsz, mem_sz) || filesz > memsz) {
            out->error = -22;
            goto fail;
        }
        memcpy(dest + at, p + off, filesz);
    }
    for (u32 i = 0; i < relocs; ++i) {
        const u8 *r = p + rel_tab + (u64)i * 16u;
        u64 at = a1_u64(r), add = a1_u64(r + 8);
        if ((at & 7u) || !a1_span(at, 8u, mem_sz)) { out->error = -22; goto fail; }
        u64 val = base + add;
        memcpy(dest + at, &val, 8u);
    }
    long rc = pb_sc(SYS_MPROTECT, (long)base, (long)mem_sz, 0, 0, 0, 0);
    if (rc) { out->error = rc; goto fail; }
    for (u32 i = 0; i < segs; ++i) {
        const u8 *s = p + seg_tab + (u64)i * 40u;
        u64 at = a1_u64(s + 8), memsz = a1_u64(s + 24), lo = at & ~4095ULL;
        u32 flags = a1_u32(s + 32);
        long perm = 1 | ((flags & 2u) ? 2 : 0) | ((flags & 1u) ? 4 : 0);
        rc = pb_sc(SYS_MPROTECT, (long)(base + lo), (long)(a1_align(at + memsz, 4096u) - lo), perm, 0, 0, 0);
        if (rc) { out->error = rc; goto fail; }
        if (flags & 1u) pb_cache_sync(base + at, memsz);
    }
    out->entry = base + entry;
    out->state = 1;
    return 0;
fail:
    out->cleanup_error = pb_sc(SYS_MUNMAP, (long)base, (long)mem_sz, 0, 0, 0, 0);
    out->state = out->cleanup_error ? 2 : 0;
    if (!out->cleanup_error) { out->mapping = 0; out->bytes = 0; }
    return out->error;
}

static long pb_a1_unmap_impl(struct pb_a1_loaded *mod) {
    if (!mod || !mod->mapping || !mod->bytes) return 0;
    long rc = pb_sc(SYS_MUNMAP, (long)mod->mapping, (long)mod->bytes, 0, 0, 0, 0);
    if (!rc) { mod->mapping = 0; mod->bytes = 0; mod->entry = 0; mod->state = 0; }
    return rc;
}

/* ---- Core Runtime State ---- */
struct pb_service_slot {
    char name[32];
    u32  version;
    u32  used;
    void *iface;
};

struct pb_loaded_app {
    u32  used;
    u32  ephemeral;
    u32  config_mode;
    u32  quarantined;
    u32  probed;
    u32  execution_busy;
    u32  running;
    u32  needs_reboot;
    u64  pkg_sha_lo;
    u8  *pkg_map;
    u64  pkg_map_bytes;
    u64  pkg_bytes;
    struct pb_pkg_header hdr;
    struct pb_manifest_hdr man;
    struct pb_a1_loaded pic;
    u8  *app_state; /* 4096-byte private state shared across multi-phase entries */
    struct pb_host_api host;
};

struct pb_plan_node {
    u32 app_idx;
    u32 phase_idx;
    u32 band;
    u32 sched_rank;
    u32 max_attempts;
    u32 backoff_ms;
    u32 deadline_ms;
    u32 attempts;
    u32 state; /* 0=PENDING, 1=OK, 2=ALREADY, 3=DEFERRED, 4=FAILED, 5=BLOCKED, 6=UNCERTAIN */
    u64 first_try_ns;
    u64 next_due_ns;
    u32 indegree;
};

static struct pb_core_request g_req;
static struct pb_config_file g_cfg;
static u32 g_cfg_active_slot = 0; /* 0=a, 1=b */
static struct pb_sched_header g_sched_hdr;
static struct pb_sched_entry g_sched_entries[PB_MAX_SCHED_ENTRIES];
static u32 g_sched_valid = 0;
static struct pb_loaded_app g_apps[PB_MAX_APPS];
static u32 g_app_count = 0;
static struct pb_service_slot g_services[PB_MAX_SERVICES];
static struct pb_boot_log g_log;
static u32 g_order_seq = 0;
static u8 g_dir_buf[4096];

/* ---- Logging Helpers ---- */
static void pb_log_add(const char *app_id, const char *phase_id, u32 attempts,
                        long status, u64 detail, u64 elapsed_ns, u32 evt, u32 band) {
    if (g_log.record_count >= PB_MAX_LOG_RECORDS) return;
    struct pb_log_record *r = &g_log.records[g_log.record_count++];
    memset(r, 0, sizeof(*r));
    pb_strcopy(r->app_id, app_id ? app_id : "", 32);
    pb_strcopy(r->phase_id, phase_id ? phase_id : "", 24);
    r->order_seq = ++g_order_seq;
    r->attempts = attempts;
    r->status = status;
    r->detail = detail;
    r->elapsed_ns = elapsed_ns;
    r->event_kind = evt;
    r->band = band;
}

static void pb_flush_log(void) {
    g_log.t_done_ns = pb_now_ns();
    (void)pb_write_sync("/setting/pb/boot.log", (const u8 *)&g_log, sizeof(g_log));
}

/* ---- Named Service Bus ---- */
static void pb_record_phase_checkpoint(const struct pb_host_api *host, u32 checkpoint);
static const struct pb_phase_checkpoint_service pb_phase_checkpoint = {pb_record_phase_checkpoint};

static long pb_svc_register(const char *name, u32 version, void *iface) {
    if (!name || !name[0] || !iface) return -22;
    if (pb_streq(name, PB_PHASE_CHECKPOINT_SERVICE, 32)) return -13;
    for (u32 i = 0; i < PB_MAX_SERVICES; ++i) {
        if (__atomic_load_n(&g_services[i].used, __ATOMIC_ACQUIRE) == 1u && pb_streq(g_services[i].name, name, 32)) {
            __atomic_store_n(&g_services[i].iface, iface, __ATOMIC_RELEASE);
            __atomic_store_n(&g_services[i].version, version, __ATOMIC_RELEASE);
            return 0;
        }
    }
    for (u32 i = 0; i < PB_MAX_SERVICES; ++i) {
        u32 empty = 0;
        if (__atomic_compare_exchange_n(&g_services[i].used, &empty, 2u, 0, __ATOMIC_ACQUIRE, __ATOMIC_RELAXED)) {
            pb_strcopy(g_services[i].name, name, 32);
            g_services[i].version = version;
            g_services[i].iface = iface;
            __atomic_store_n(&g_services[i].used, 1u, __ATOMIC_RELEASE);
            return 0;
        }
    }
    return -12;
}

static void *pb_svc_query(const char *name, u32 min_version) {
    if (!name || !name[0]) return 0;
    if (min_version <= 1u && pb_streq(name, PB_PHASE_CHECKPOINT_SERVICE, 32))
        return (void *)&pb_phase_checkpoint;
    for (u32 i = 0; i < PB_MAX_SERVICES; ++i) {
        if (__atomic_load_n(&g_services[i].used, __ATOMIC_ACQUIRE) == 1u &&
            __atomic_load_n(&g_services[i].version, __ATOMIC_ACQUIRE) >= min_version &&
            pb_streq(g_services[i].name, name, 32)) {
            return __atomic_load_n(&g_services[i].iface, __ATOMIC_ACQUIRE);
        }
    }
    return 0;
}

static u32 pb_readiness_cb(void) { return g_req.readiness_mask; }

/* Safe mprotect-wrapped write for RX code pages (keeps PROT_EXEC live during atomic store) */
static long pb_code_write_guarded(u64 va, const void *expected, const void *replacement, u32 len) {
    if (!va || !replacement || !len || len > 16u) return -22;
    u8 cur[16];
    if (pb_mem_read_safe(va, cur, len) != 0) return -14;
    if (expected && !pb_memeq(cur, (const u8 *)expected, len)) return -16;
    u64 page = va & ~4095ULL;
    u64 span = ((va + len - page) + 4095ULL) & ~4095ULL;
    long mrc = pb_sc(SYS_MPROTECT, (long)page, (long)span, 7 /* RWX */, 0, 0, 0);
    if (mrc != 0) return mrc;
    if (len == 4u && (va & 3u) == 0) {
        u32 w = 0;
        memcpy(&w, replacement, 4u);
        __atomic_store_n((u32 *)va, w, __ATOMIC_RELEASE);
    } else {
        memcpy((void *)va, replacement, len);
    }
    pb_cache_sync(va, len);
    (void)pb_sc(SYS_MPROTECT, (long)page, (long)span, 5 /* RX */, 0, 0, 0);
    if (pb_mem_read_safe(va, cur, len) != 0 || !pb_memeq(cur, (const u8 *)replacement, len)) return -5;
    return 0;
}

/* Safe mprotect-wrapped write for PT_GNU_RELRO / RO data pages (restores PROT_READ after write) */
static long pb_rodata_write_guarded(u64 va, const void *expected, const void *replacement, u32 len) {
    if (!va || !replacement || !len || len > 64u) return -22;
    u8 cur[64];
    if (pb_mem_read_safe(va, cur, len) != 0) return -14;
    if (expected && !pb_memeq(cur, (const u8 *)expected, len)) return -16;
    u64 page = va & ~4095ULL;
    u64 span = ((va + len - page) + 4095ULL) & ~4095ULL;
    long mrc = pb_sc(SYS_MPROTECT, (long)page, (long)span, 3 /* RW */, 0, 0, 0);
    if (mrc != 0) return mrc;
    if (len == 4u && (va & 3u) == 0) {
        u32 w = 0;
        memcpy(&w, replacement, 4u);
        __atomic_store_n((u32 *)va, w, __ATOMIC_RELEASE);
    } else if (len == 8u && (va & 7u) == 0) {
        u64 w = 0;
        memcpy(&w, replacement, 8u);
        __atomic_store_n((u64 *)va, w, __ATOMIC_RELEASE);
    } else {
        memcpy((void *)va, replacement, len);
        __asm__ volatile("dmb ish" ::: "memory");
    }
#if PB_GUARDED_LIFECYCLE
    if (pb_sc(SYS_MPROTECT, (long)page, (long)span, 1 /* R-- */, 0, 0, 0))
        return PB_ERR_UNCERTAIN;
#else
    (void)pb_sc(SYS_MPROTECT, (long)page, (long)span, 1 /* R-- */, 0, 0, 0);
#endif
    if (pb_mem_read_safe(va, cur, len) != 0 || !pb_memeq(cur, (const u8 *)replacement, len)) return -5;
    return 0;
}

static long pb_write_mem_entry(u64 va, const void *src, u32 len, u32 flags) {
    if (flags & 1u) return pb_code_write_guarded(va, 0, src, len);
    if (flags & 2u) return pb_rodata_write_guarded(va, 0, src, len);
    memcpy((void *)va, src, len);
    return 0;
}

/* ---- Unified Type A Declarative Patch Apply / Revert Engine ----
 * Applies or reverts bounded RAM patch records with strict before/after guard checking,
 * full rollback on any failure, and WBI2 idempotent ALREADY detection.
 */
static long pb_patch_apply_impl(const struct pb_patch_record *recs, u32 count, u64 *detail_out) {
    if (!recs || !count || count > 256u) return PB_ERR_FATAL;
    u64 bias = g_req.app_bias;
    u32 already = 0;
    /* Phase 1: Full read-only guard check before touching a single byte */
    for (u32 i = 0; i < count; ++i) {
        if (!recs[i].len || recs[i].len > 16u) {
            if (detail_out) *detail_out = 0x1000u + i;
            return PB_ERR_FATAL;
        }
        u8 cur[16];
        if (pb_mem_read_safe(bias + recs[i].rva, cur, recs[i].len) != 0) {
            if (detail_out) *detail_out = 0x2000u + i;
            return PB_ERR_FATAL;
        }
        if (pb_memeq(cur, recs[i].after, recs[i].len)) {
            ++already;
        } else if (!pb_memeq(cur, recs[i].before, recs[i].len)) {
            if (detail_out) *detail_out = 0x3000u + i;
            return PB_ERR_FATAL;
        }
    }
    if (already == count) {
        if (detail_out) *detail_out = count;
        return PB_OK_ALREADY;
    }
    if (already != 0) {
        if (detail_out) *detail_out = 0x4000u + already;
        return PB_ERR_FATAL; /* Mixed partial state refused */
    }
    /* Phase 2: Write + immediate independent readback; rollback on mismatch */
    u32 written = 0;
    for (u32 i = 0; i < count; ++i) {
        u64 va = bias + recs[i].rva;
        long wrc = pb_write_mem_entry(va, recs[i].after, recs[i].len, recs[i].flags);
        u8 rb[16];
        if (wrc != 0 || pb_mem_read_safe(va, rb, recs[i].len) != 0 || !pb_memeq(rb, recs[i].after, recs[i].len)) {
#if PB_GUARDED_LIFECYCLE
            /* A read-only data write can fail after copying the bytes. Undo
             * this entry too only if we can still prove its exact contents.
             * Even a successful rollback leaves the transaction uncertain. */
            if ((recs[i].flags & 3u) == 2u &&
                !pb_mem_read_safe(va, rb, recs[i].len) &&
                pb_memeq(rb, recs[i].after, recs[i].len)) {
                (void)pb_rodata_write_guarded(va, recs[i].after, recs[i].before, recs[i].len);
                wrc = PB_ERR_UNCERTAIN;
            }
#endif
            /* Rollback written entries */
            for (u32 j = i; j > 0; --j) {
                u32 idx = j - 1u;
                (void)pb_write_mem_entry(bias + recs[idx].rva, recs[idx].before, recs[idx].len, recs[idx].flags);
            }
            if (detail_out) *detail_out = 0x5000u + i;
#if PB_GUARDED_LIFECYCLE
            if (wrc == PB_ERR_UNCERTAIN) return PB_ERR_UNCERTAIN;
#endif
            return (i == 0 && wrc != 0) ? PB_ERR_FATAL : PB_ERR_UNCERTAIN;
        }
        ++written;
    }
    if (detail_out) *detail_out = written;
    return PB_OK;
}

static long pb_patch_revert_impl(const struct pb_patch_record *recs, u32 count, u64 *detail_out) {
    if (!recs || !count || count > 256u) return PB_ERR_FATAL;
    u64 bias = g_req.app_bias;
    for (u32 i = 0; i < count; ++i) {
        u8 cur[16];
        if (!recs[i].len || recs[i].len > 16u ||
            pb_mem_read_safe(bias + recs[i].rva, cur, recs[i].len) != 0 ||
            (!pb_memeq(cur, recs[i].after, recs[i].len) && !pb_memeq(cur, recs[i].before, recs[i].len))) {
            if (detail_out) *detail_out = 0x6000u + i;
            return PB_ERR_FATAL;
        }
    }
    for (u32 i = 0; i < count; ++i) {
        u64 va = bias + recs[i].rva;
        if (pb_write_mem_entry(va, recs[i].before, recs[i].len, recs[i].flags) != 0) {
            if (detail_out) *detail_out = 0x7000u + i;
            return PB_ERR_UNCERTAIN;
        }
    }
    if (detail_out) *detail_out = count;
    return PB_OK;
}

/* ---- A/B Config Load & Atomic Save ---- */
static int pb_cfg_valid(const struct pb_config_file *c) {
    static const u8 magic[8] = {'P','B','C','F','G','0','1',0};
    if (!pb_memeq(c->magic, magic, 8) || c->format_ver != PB_FORMAT_VER ||
        c->entry_count > PB_MAX_APPS) return 0;
    u32 calc = pb_crc32((const u8 *)c, sizeof(*c) - 8u);
    return calc == c->crc32;
}

static int pb_valid_pin4(const char *p) {
    if (!p) return 0;
    for (u32 i = 0; i < 4u; ++i) {
        if (p[i] < '0' || p[i] > '9') return 0;
    }
    return p[4] == 0;
}

static void pb_cfg_load(void) {
    struct pb_config_file a, b;
    u64 la = 0, lb = 0;
    int va = (pb_read_all("/setting/pb/config.a", (u8 *)&a, sizeof(a), &la) == 0 &&
              la == sizeof(a) && pb_cfg_valid(&a));
    int vb = (pb_read_all("/setting/pb/config.b", (u8 *)&b, sizeof(b), &lb) == 0 &&
              lb == sizeof(b) && pb_cfg_valid(&b));
    if (va && (!vb || a.seq >= b.seq)) {
        g_cfg = a;
        g_cfg_active_slot = 0;
    } else if (vb) {
        g_cfg = b;
        g_cfg_active_slot = 1;
    } else {
        memset(&g_cfg, 0, sizeof(g_cfg));
        memcpy(g_cfg.magic, "PBCFG01", 8);
        g_cfg.format_ver = PB_FORMAT_VER;
        g_cfg.seq = 0;
        g_cfg_active_slot = 1;
#ifdef PB_DEFAULT_REMOTE_UI_BASE
        pb_strcopy(g_cfg.remote_ui_base, PB_DEFAULT_REMOTE_UI_BASE, sizeof(g_cfg.remote_ui_base));
#endif
    }
    if (!pb_valid_pin4(g_cfg.fixed_pin)) {
        pb_strcopy(g_cfg.fixed_pin, "6700", sizeof(g_cfg.fixed_pin));
    }
}

static long pb_cfg_save(void) {
    g_cfg.seq += 1u;
    g_cfg.crc32 = pb_crc32((const u8 *)&g_cfg, sizeof(g_cfg) - 8u);
    g_cfg.pad = 0;
    u32 next_slot = g_cfg_active_slot ^ 1u;
    const char *path = next_slot ? "/setting/pb/config.b" : "/setting/pb/config.a";
    long rc = pb_write_sync(path, (const u8 *)&g_cfg, sizeof(g_cfg));
    if (rc == 0) g_cfg_active_slot = next_slot;
    return rc;
}

static struct pb_config_entry *pb_cfg_find(const char *app_id) {
    for (u32 i = 0; i < g_cfg.entry_count; ++i) {
        if (pb_streq(g_cfg.entries[i].app_id, app_id, 32)) return &g_cfg.entries[i];
    }
    return 0;
}

static struct pb_config_entry *pb_cfg_find_or_add(const char *app_id, u8 default_mode) {
    for (u32 i = 0; i < g_cfg.entry_count; ++i) {
        if (pb_streq(g_cfg.entries[i].app_id, app_id, 32)) return &g_cfg.entries[i];
    }
    if (g_cfg.entry_count >= PB_MAX_APPS) return 0;
    struct pb_config_entry *e = &g_cfg.entries[g_cfg.entry_count++];
    memset(e, 0, sizeof(*e));
    pb_strcopy(e->app_id, app_id, 32);
    e->mode = default_mode;
    return e;
}

/* ---- Pending Watchdog & Safe Mode ---- */
static int pb_pnd_valid(const struct pb_pending_file *p) {
    static const u8 magic[8] = {'P','B','P','N','D','0','1',0};
    if (!pb_memeq(p->magic, magic, 8) || p->format_ver != PB_FORMAT_VER) return 0;
    return pb_crc32((const u8 *)p, sizeof(*p) - 8u) == p->crc32;
}

static long pb_pnd_write(const char *path, u32 state, u32 streak,
                         const char *app_id, const char *phase_id, u64 sha_lo) {
    struct pb_pending_file pending;
    memset(&pending, 0, sizeof(pending));
    memcpy(pending.magic, "PBPND01", 8);
    pending.format_ver = PB_FORMAT_VER;
    pending.state = state;
    pending.boot_gen = g_req.boot_generation;
    pending.core_crash_streak = streak;
    if (app_id) pb_strcopy(pending.app_id, app_id, 32);
    if (phase_id) pb_strcopy(pending.phase_id, phase_id, 24);
    pending.pkg_sha_lo = sha_lo;
    pending.crc32 = pb_crc32((const u8 *)&pending, sizeof(pending) - 8u);
    return pb_write_sync(path, (const u8 *)&pending, sizeof(pending));
}

static void pb_pnd_save(u32 state, u32 streak, const char *app_id, const char *phase_id, u64 sha_lo) {
    (void)pb_pnd_write("/setting/pb/pending.log", state, streak, app_id, phase_id, sha_lo);
}

static const struct pb_host_api *g_phase_checkpoint_host;
static long g_phase_checkpoint_tid;

static void pb_record_phase_checkpoint(const struct pb_host_api *host, u32 checkpoint) {
    if (!checkpoint || !host || host != g_phase_checkpoint_host ||
        g_phase_checkpoint_tid != pb_sc(178 /* gettid */, 0, 0, 0, 0, 0, 0)) return;
    const char *path = "/setting/pb/pending.log";
    const char *temp = "/setting/pb/staging/phase-checkpoint.tmp";
    struct pb_pending_file pending;
    u64 len = 0;
    if (pb_read_all(path, (u8 *)&pending, sizeof(pending), &len) != 0 ||
        len != sizeof(pending) || !pb_pnd_valid(&pending) ||
        pending.state != PB_PND_PHASE_RUNNING || pending.boot_gen != g_req.boot_generation) return;
    pending.checkpoint = checkpoint;
    pending.crc32 = pb_crc32((const u8 *)&pending, sizeof(pending) - 8u);
    if (pb_write_sync(temp, (const u8 *)&pending, sizeof(pending)) == 0) {
        (void)pb_sc(SYS_RENAMEAT, AT_FDCWD, (long)temp, AT_FDCWD, (long)path, 0, 0);
    }
}

static void pb_quarantine_menu(u64 boot_gen) {
    g_cfg.flags |= PB_CFG_MENU_QUARANTINED;
    g_log.config_flags = g_cfg.flags;
    (void)pb_cfg_save();
    pb_log_add("pb.menu", "quarantined", 0, -104, boot_gen, 0, PB_EVT_MENU_QUARANTINED, 4);
}

#define PB_MENU_PENDING_PATH "/setting/pb/core/menu-mount.log"

static struct pb_pending_file g_pnd_interrupted;
static u32 g_pnd_interrupted_valid;
static u8  g_app_boot_cooldown[PB_MAX_APPS];

static void pb_resolve_app_recovery(void) {
    memset(g_app_boot_cooldown, 0, sizeof(g_app_boot_cooldown));
    int cfg_dirty = 0;

    /* 1. Verified official features (non-DEV_SIGNED) are never permanently quarantined.
     *    Auto-heal any stale quarantine bit carried over from older core versions. */
    for (u32 i = 0; i < g_app_count; ++i) {
        struct pb_loaded_app *a = &g_apps[i];
        if (!a->used || (a->hdr.flags & PB_PKG_FLAG_DEV_SIGNED)) continue;
        if (a->quarantined) {
            a->quarantined = 0;
            if (g_log.apps_quarantined > 0u) g_log.apps_quarantined--;
            struct pb_config_entry *ce = pb_cfg_find(a->man.app_id);
            if (ce && (ce->quarantined || ce->fail_count)) {
                ce->quarantined = 0;
                ce->fail_count = 0;
                cfg_dirty = 1;
            }
            pb_log_add(a->man.app_id, "auto_unquarantine", 0, 0, a->pkg_sha_lo, 0, PB_EVT_PHASE_OK, 0);
        }
    }

    /* 2. Resolve previous-boot PB_PND_PHASE_RUNNING interruption */
    if (g_pnd_interrupted_valid && g_pnd_interrupted.app_id[0]) {
        int idx = -1;
        for (u32 i = 0; i < g_app_count; ++i) {
            if (g_apps[i].used && pb_streq(g_apps[i].man.app_id, g_pnd_interrupted.app_id, 32)) {
                idx = (int)i;
                break;
            }
        }
        int is_verified = (idx >= 0) && !(g_apps[idx].hdr.flags & PB_PKG_FLAG_DEV_SIGNED);
        struct pb_config_entry *ce = pb_cfg_find_or_add(g_pnd_interrupted.app_id, PB_MODE_AUTO);
        if (is_verified) {
            g_app_boot_cooldown[idx] = 1u;
            if (ce && (ce->quarantined || ce->fail_count)) {
                ce->quarantined = 0;
                ce->fail_count = 0;
                cfg_dirty = 1;
            }
            pb_log_add(g_pnd_interrupted.app_id, "auto_recover_skip1", 1, 0,
                       g_pnd_interrupted.checkpoint, 0, PB_EVT_PHASE_OK, 0);
        } else {
            /* Unverified developer package: preserve per-app quarantine */
            if (ce) {
                ce->quarantined = 1;
                if (ce->fail_count < 255u) ce->fail_count++;
                ce->quarantine_sha_lo = g_pnd_interrupted.pkg_sha_lo;
                cfg_dirty = 1;
            }
            if (idx >= 0 && !g_apps[idx].quarantined) {
                g_apps[idx].quarantined = 1;
                g_log.apps_quarantined++;
            }
            pb_log_add(g_pnd_interrupted.app_id, g_pnd_interrupted.phase_id, 0, -104,
                       g_pnd_interrupted.pkg_sha_lo, 0, PB_EVT_APP_QUARANTINED, 0);
        }
    }

    if (cfg_dirty) (void)pb_cfg_save();
}

static void pb_clear_succeeded_fail_counts(const u8 selected[PB_MAX_APPS]) {
    int cfg_dirty = 0;
    for (u32 i = 0; i < g_app_count; ++i) {
        if (!selected[i] || !g_apps[i].used || !g_apps[i].running) continue;
        if (g_apps[i].hdr.flags & PB_PKG_FLAG_DEV_SIGNED) continue;
        struct pb_config_entry *ce = pb_cfg_find(g_apps[i].man.app_id);
        if (ce && (ce->fail_count || ce->quarantined)) {
            ce->fail_count = 0;
            ce->quarantined = 0;
            cfg_dirty = 1;
        }
    }
    if (cfg_dirty) (void)pb_cfg_save();
}


#include "pb_startup_recovery.h"
static int g_defer_wifi;
/* Returns 1 if Safe Mode triggered, 0 for normal boot. */
static int pb_watchdog_boot_check(u32 *out_streak) {
    int safe = pb_l1_recovery_boot();
    g_defer_wifi = 0;
    u32 streak = 0;
    if (pb_file_exists("/mnt/PB_SAFE_MODE") || pb_file_exists("/setting/pb/safe_mode")) {
        safe = 1;
    }
    if (g_cfg.flags & PB_CFG_SAFE_NEXT_BOOT) {
        safe = 1;
        g_cfg.flags &= ~PB_CFG_SAFE_NEXT_BOOT;
        (void)pb_cfg_save();
    }
    g_pnd_interrupted_valid = 0u;
    memset(&g_pnd_interrupted, 0, sizeof(g_pnd_interrupted));
    struct pb_pending_file prev;
    u64 len = 0;
    if (pb_read_all("/setting/pb/pending.log", (u8 *)&prev, sizeof(prev), &len) == 0 &&
        len == sizeof(prev) && pb_pnd_valid(&prev)) {
        if (prev.state == PB_PND_PHASE_RUNNING && prev.app_id[0]) {
            /* Defer classification until pb_discover_apps() knows verified vs DEV_SIGNED */
            g_pnd_interrupted = prev;
            g_pnd_interrupted_valid = 1u;
            g_log.interrupted_checkpoint = prev.checkpoint;
        } else if (prev.state == PB_PND_MENU_MOUNTING) {
            /* Single crash during native menu mount -> quarantine menu mount only; keep booting normally! */
            pb_quarantine_menu(prev.boot_gen);
        } else if (prev.state == PB_PND_CORE_BOOTING || prev.state == PB_PND_WIFI_SPAWNING) {
            streak = prev.core_crash_streak + 1u;
            safe = 1;
            g_defer_wifi = prev.state == PB_PND_WIFI_SPAWNING;
        }
    }
#if PB_NATIVE_MENU_V1
    len = 0;
    if (pb_read_all(PB_MENU_PENDING_PATH, (u8 *)&prev, sizeof(prev), &len) == 0 &&
        len == sizeof(prev) && pb_pnd_valid(&prev) && prev.state == PB_PND_MENU_MOUNTING &&
        !(g_cfg.flags & PB_CFG_MENU_QUARANTINED)) {
        pb_quarantine_menu(prev.boot_gen);
    }
#endif
    if (out_streak) *out_streak = streak;
    return safe;
}

/* ---- Boot Schedule Loader (.p67s) ---- */
static int pb_load_schedule_file(const char *path) {
    u8 raw[sizeof(struct pb_sched_header) + PB_MAX_SCHED_ENTRIES * sizeof(struct pb_sched_entry)];
    u64 len = 0;
    if (pb_read_all(path, raw, sizeof(raw), &len) != 0) return -2;
    if (len < sizeof(struct pb_sched_header)) return -22;
    struct pb_sched_header hdr;
    memcpy(&hdr, raw, sizeof(hdr));
    static const u8 magic[8] = {'P','B','S','C','H','0','1',0};
    if (!pb_memeq(hdr.magic, magic, 8) || hdr.format_ver != PB_FORMAT_VER ||
        hdr.abi_ver != PB_ABI_VER || hdr.entry_count > PB_MAX_SCHED_ENTRIES ||
        hdr.total_bytes != sizeof(hdr) + hdr.entry_count * sizeof(struct pb_sched_entry) ||
        hdr.total_bytes != len) return -22;
    u8 digest[32];
    pb_sha256_calc(raw + sizeof(hdr), (u32)(len - sizeof(hdr)), digest);
    if (!pb_memeq(digest, hdr.content_sha256, 32)) return -74;
    if (pb_ed25519_verify(hdr.ed25519_sig, raw, 72u, pb_maintainer_pubkey) != 0) return -13;
    g_sched_hdr = hdr;
    for (u32 i = 0; i < hdr.entry_count; ++i) {
        memcpy(&g_sched_entries[i], raw + sizeof(hdr) + (u64)i * sizeof(struct pb_sched_entry),
               sizeof(struct pb_sched_entry));
    }
    g_sched_valid = 1;
    return 0;
}

static void pb_load_schedule(void) {
    g_sched_valid = 0;
    g_log.sched_source = 0;
    g_log.schedule_version = 0;
    if (pb_load_schedule_file("/setting/pb/schedule.pbs") == 0) {
        g_log.sched_source = 1;
        g_log.schedule_version = g_sched_hdr.schedule_version;
    } else if (pb_load_schedule_file("/setting/pb/schedule.prev.p67s") == 0) {
        g_log.sched_source = 2;
        g_log.schedule_version = g_sched_hdr.schedule_version;
    }
}

static const struct pb_sched_entry *pb_sched_lookup(const char *app_id, const char *phase_id) {
    if (!g_sched_valid) return 0;
    for (u32 i = 0; i < g_sched_hdr.entry_count; ++i) {
        if (pb_streq(g_sched_entries[i].app_id, app_id, 32) &&
            pb_streq(g_sched_entries[i].phase_id, phase_id, 24)) {
            return &g_sched_entries[i];
        }
    }
    return 0;
}

/* ---- Manifest Accessors for Loaded App ---- */
static const struct pb_phase_desc *app_phases(const struct pb_loaded_app *a) {
    return (const struct pb_phase_desc *)(a->pkg_map + a->hdr.manifest_off + sizeof(struct pb_manifest_hdr));
}
static const struct pb_dep_desc *app_deps(const struct pb_loaded_app *a) {
    return (const struct pb_dep_desc *)((const u8 *)app_phases(a) + (u64)a->man.phase_count * sizeof(struct pb_phase_desc));
}
static const struct pb_addr_claim *app_claims(const struct pb_loaded_app *a) {
    return (const struct pb_addr_claim *)((const u8 *)app_deps(a) + (u64)a->man.dep_count * sizeof(struct pb_dep_desc));
}

/* ---- Generic Maintainer-Signed Declarative Flash Sector Transaction Engine ---- */
#include "pb_flash_tx.h"

#if PB_GUARDED_LIFECYCLE
#include "pb_guarded_lifecycle.h"
#include "pb_personal.h"
#endif

/* ---- Package Discovery, Ed25519 Verification & Conflict Check ---- */
static int pb_check_claim_conflicts(const struct pb_loaded_app *cand) {
    const struct pb_addr_claim *cc = app_claims(cand);
    for (u32 i = 0; i < cand->man.claim_count; ++i) {
        u64 lo = cc[i].rva_start, hi = lo + cc[i].rva_len;
        for (u32 a = 0; a < g_app_count; ++a) {
            const struct pb_loaded_app *o = &g_apps[a];
            const struct pb_addr_claim *oc = app_claims(o);
            for (u32 j = 0; j < o->man.claim_count; ++j) {
                u64 olo = oc[j].rva_start, ohi = olo + oc[j].rva_len;
                if (lo < ohi && olo < hi) {
                    int shared = ((cc[i].flags & PB_CLAIM_SHARED_OK) && (oc[j].flags & PB_CLAIM_SHARED_OK));
                    if (!(shared && cc[i].value_hash_lo == oc[j].value_hash_lo)) {
                        return -16; /* EBUSY / address conflict */
                    }
                }
            }
        }
    }
    return 0;
}

static long pb_admit_package(const char *full_path, const char *fname, int defer_missing_base) {
    if (g_app_count >= PB_MAX_APPS) return -28;
    long fd = pb_sc(SYS_OPENAT, AT_FDCWD, (long)full_path, O_RDONLY | O_CLOEXEC, 0, 0, 0);
    if (fd < 0) return fd;
    long sz = pb_sc(SYS_LSEEK, fd, 0, 2, 0, 0, 0);
    if (sz < (long)sizeof(struct pb_pkg_header) || (u64)sz > PB_MAX_PKG_BYTES) {
        pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
        g_log.apps_rejected++;
        pb_log_add(fname, "admit", 0, -22, (u64)sz, 0, PB_EVT_APP_REJECTED, 0);
        return -22;
    }
    u64 map_sz = a1_align((u64)sz, 4096u);
    long map = pb_sc(SYS_MMAP, 0, (long)map_sz, 3, 0x22, -1, 0);
    if ((u64)map >= (u64)-4095LL) {
        pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
        return -12;
    }
    u8 *buf = (u8 *)map;
    u64 off = 0;
    while (off < (u64)sz) {
        long r = pb_sc(SYS_PREAD64, fd, (long)(buf + off), (long)((u64)sz - off), (long)off, 0, 0);
        if (r == -4) continue;
        if (r <= 0) break;
        off += (u64)r;
    }
    pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
    if (off != (u64)sz) {
        pb_sc(SYS_MUNMAP, (long)buf, (long)map_sz, 0, 0, 0, 0);
        g_log.apps_rejected++;
        pb_log_add(fname, "read", 0, -5, off, 0, PB_EVT_APP_REJECTED, 0);
        return -5;
    }

    struct pb_loaded_app *a = &g_apps[g_app_count];
    memset(a, 0, sizeof(*a));
    memcpy(&a->hdr, buf, sizeof(a->hdr));

    static const u8 magic[8] = {'P','B','P','K','G','0','1',0};
    long err = 0;
    if (!pb_memeq(a->hdr.magic, magic, 8) || a->hdr.format_ver != PB_FORMAT_VER ||
        a->hdr.abi_ver != PB_ABI_VER || a->hdr.total_bytes != (u64)sz ||
        a->hdr.manifest_off != sizeof(struct pb_pkg_header) ||
        a->hdr.manifest_bytes < sizeof(struct pb_manifest_hdr) ||
        !a1_span(a->hdr.manifest_off, a->hdr.manifest_bytes, (u64)sz) ||
        !a1_span(a->hdr.payload_off, a->hdr.payload_bytes, (u64)sz) ||
        !a1_span(a->hdr.aux_off, a->hdr.aux_bytes, (u64)sz)) {
        err = -22;
    }
    u8 digest[32];
    if (!err) {
        pb_sha256_calc(buf + a->hdr.manifest_off, (u32)((u64)sz - a->hdr.manifest_off), digest);
        if (!pb_memeq(digest, a->hdr.content_sha256, 32)) err = -74;
    }
    if (!err) {
        int is_dev = (a->hdr.flags & PB_PKG_FLAG_DEV_SIGNED) != 0;
        if (pb_personal(&a->hdr)) {
            err=pb_personal_check(buf,(u64)sz);
        } else if (is_dev) {
            if (pb_ed25519_verify(a->hdr.ed25519_sig, buf, 104u, pb_dev_pubkey) != 0) {
                err = -74;
            } else if (!pb_dev_signer_enabled(g_cfg.flags)) {
                err = -13; /* Valid dev-signed package refused when Dev Mode is off */
            }
        } else {
            if (pb_ed25519_verify(a->hdr.ed25519_sig, buf, 104u, pb_feature_pubkey) != 0) {
                err = -74;
            }
        }
    }
    if (!err) {
        memcpy(&a->man, buf + a->hdr.manifest_off, sizeof(a->man));
        u64 need_man = sizeof(struct pb_manifest_hdr) +
                       (u64)a->man.phase_count * sizeof(struct pb_phase_desc) +
                       (u64)a->man.dep_count * sizeof(struct pb_dep_desc) +
                       (u64)a->man.claim_count * sizeof(struct pb_addr_claim) +
                       (u64)a->man.flash_tx_bytes;
        if (!pb_pkg_is_feature(a->hdr.kind) ||
            !a->man.app_id[0] || !a->man.phase_count || a->man.phase_count > PB_MAX_PHASES_PER_APP ||
            a->man.dep_count > PB_MAX_DEPS_PER_APP || a->man.claim_count > PB_MAX_CLAIMS_PER_APP ||
            need_man > a->hdr.manifest_bytes) {
            err = -22;
        } else if (!pb_streq(a->man.target_model, "ILCE-6700", 16) ||
                   !pb_streq(a->man.target_fw, "2.00", 16)) {
            err = -95; /* Target mismatch */
        } else if (!pb_exec_caps_supported(&a->man)) {
            err = PB_EXEC_CAP_UNSUPPORTED;
#if PB_GUARDED_LIFECYCLE
        } else if (pb_guard_validate(a, buf, 0)) {
            err = -95;
#endif
        } else {
            if (a->hdr.flags & PB_PKG_FLAG_HAS_FLASH_TX) {
                struct pb_flash_tx_view fv;
                err = pb_flash_tx_view_init(buf, (u64)sz, &a->hdr, &a->man, &fv);
                if (!err) err = pb_flash_tx_check_app_conflicts(&fv, a->man.app_id);
#if PB_GUARDED_LIFECYCLE
                if (!err && (fv.hdr.grants_base_mask & PB_BASE_GUARDED_LIFECYCLE)) err = -95;
#endif
                if (!err && fv.hdr.grants_base_mask && pb_flash_tx_probe_all_enabled(&fv, a->man.app_id)) {
                    g_req.base_caps_mask |= fv.hdr.grants_base_mask;
                    g_log.base_caps_mask = g_req.base_caps_mask;
                }
            }
            if (!err && (a->man.requires_base_mask & g_req.base_caps_mask) != a->man.requires_base_mask) {
                err = -19; /* ENODEV: missing hardware/firmware base prerequisite */
            }
        }
    }
    if (!err) {
        a->pkg_map = buf;
        a->pkg_map_bytes = map_sz;
        a->pkg_bytes = (u64)sz;
        err = pb_check_claim_conflicts(a);
    }
    if (err) {
        pb_sc(SYS_MUNMAP, (long)buf, (long)map_sz, 0, 0, 0, 0);
        if (!(err == -19 && defer_missing_base)) {
            g_log.apps_rejected++;
            pb_log_add(a->man.app_id[0] ? a->man.app_id : fname, "admit", 0, err, a->man.requires_base_mask,
                        0, PB_EVT_APP_REJECTED, 0);
        }
        memset(a, 0, sizeof(*a));
        return err;
    }

    a->used = 1;
    a->pkg_sha_lo = pb_u64_le(digest);
    u8 def_mode = (a->hdr.flags & PB_PKG_FLAG_DEFAULT_AUTO) ? PB_MODE_AUTO : PB_MODE_MANUAL;
    struct pb_config_entry *ce = pb_cfg_find_or_add(a->man.app_id, def_mode);
    a->config_mode = pb_persistent(a) ? PB_MODE_MANUAL : (ce ? ce->mode : def_mode);
    if (pb_personal(&a->hdr))
        a->config_mode=pb_personal_allowed(a) ? PB_MODE_MANUAL : PB_MODE_DISABLED;
    a->quarantined = ce ? ce->quarantined : 0;
    if (a->quarantined) g_log.apps_quarantined++;
    g_app_count++;
    g_log.apps_discovered++;
    return 0;
}

struct linux_dirent64 {
    u64 d_ino;
    i64 d_off;
    u16 d_reclen;
    u8  d_type;
    char d_name[];
};

static void pb_discover_apps(void) {
#if PB_GUARDED_LIFECYCLE
    g_unadmitted_prereq_count = 0;
#endif
    long fd = pb_sc(SYS_OPENAT, AT_FDCWD, (long)"/setting/pb/apps", O_RDONLY | O_DIRECTORY | O_CLOEXEC, 0, 0, 0);
#if PB_GUARDED_LIFECYCLE
    if (fd < 0 && fd != -2) g_guard_inventory_unknown = 1;
#endif
    if (fd < 0) return;
    static char deferred[PB_MAX_APPS][64];
    u32 deferred_count = 0;
    const char *pfx = "/setting/pb/apps/";
    u32 pl = pb_strlen(pfx, 64);
    for (;;) {
        long n = pb_sc(SYS_GETDENTS64, fd, (long)g_dir_buf, sizeof(g_dir_buf), 0, 0, 0);
#if PB_GUARDED_LIFECYCLE
        if (n < 0) g_guard_inventory_unknown = 1;
#endif
        if (n <= 0) break;
        for (long pos = 0; pos < n; ) {
            struct linux_dirent64 *de = (struct linux_dirent64 *)(g_dir_buf + pos);
            if (!de->d_reclen) break;
            if (de->d_name[0] != '.' && pb_ends_with(de->d_name, ".pb")) {
                char full[128];
                u32 nl = pb_strlen(de->d_name, 60);
                if (pl + nl + 1u < sizeof(full)) {
                    memcpy(full, pfx, pl);
                    memcpy(full + pl, de->d_name, nl + 1u);
                    int can_defer = (deferred_count < PB_MAX_APPS && nl + 1u <= sizeof(deferred[0]));
                    long rc = pb_admit_package(full, de->d_name, can_defer);
                    if (rc == -19 && can_defer) {
                        memcpy(deferred[deferred_count], de->d_name, nl + 1u);
                        deferred_count++;
                    } else if (rc != 0) {
#if PB_GUARDED_LIFECYCLE
                        if (rc == -19 || rc == -13) g_unadmitted_prereq_count++;
                        else g_guard_inventory_unknown = 1;
#endif
                    }
                }
            }
            pos += de->d_reclen;
        }
    }
    pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
    for (u32 k = 0; k < deferred_count; ++k) {
        char full[128];
        u32 nl = pb_strlen(deferred[k], 60);
        memcpy(full, pfx, pl);
        memcpy(full + pl, deferred[k], nl + 1u);
        long rc = pb_admit_package(full, deferred[k], 0);
        if (rc != 0) {
#if PB_GUARDED_LIFECYCLE
            if (rc == -19 || rc == -13) g_unadmitted_prereq_count++;
            else g_guard_inventory_unknown = 1;
#endif
        }
    }
}

/* ---- Execute Single Phase (Type A or Type B) ---- */
static long pb_prepare_app_runtime(struct pb_loaded_app *a) {
    if (!a->app_state) {
        long st = pb_sc(SYS_MMAP, 0, 4096, 3, 0x22, -1, 0);
        if ((u64)st >= (u64)-4095LL) return PB_ERR_FATAL;
        a->app_state = (u8 *)st;
        memset(a->app_state, 0, 4096);
    }
    a->host.abi_version = PB_ABI_VER;
    a->host.boot_kind = g_req.boot_kind;
    a->host.app_bias = g_req.app_bias;
    a->host.boot_generation = g_req.boot_generation;
    a->host.pid = (u64)pb_sc(SYS_GETPID, 0, 0, 0, 0, 0, 0);
    a->host.boot_ctx = g_req.boot_ctx;
    a->host.app_state = a->app_state;
    a->host.aux_data = a->hdr.aux_bytes ? (a->pkg_map + a->hdr.aux_off) : 0;
    a->host.aux_bytes = a->hdr.aux_bytes;
    a->host.mem_read_safe = pb_mem_read_safe;
    a->host.patch_apply = pb_patch_apply_impl;
    a->host.patch_revert = pb_patch_revert_impl;
    a->host.load_a1 = pb_a1_load_impl;
    a->host.unmap_a1 = pb_a1_unmap_impl;
    a->host.service_register = pb_svc_register;
    a->host.service_query = pb_svc_query;
    a->host.monotonic_ns = pb_now_ns;
    a->host.readiness_mask = pb_readiness_cb;

    if (a->hdr.kind == PB_KIND_NATIVE_PIC && !a->pic.entry) {
        long rc = pb_a1_load_impl(a->pkg_map + a->hdr.payload_off, a->hdr.payload_bytes, 0, &a->pic);
        if (rc != 0) return PB_ERR_FATAL;
    }
    return PB_OK;
}

static long pb_menu_sync_ready_rows(void);
static long pb_menu_app_ready_visible(const struct pb_loaded_app *a);
static long pb_exec_phase_impl(struct pb_loaded_app *a, u32 phase_idx, u32 trigger, struct pb_phase_result *res) {
    memset(res, 0, sizeof(*res));
    const struct pb_phase_desc *ph = &app_phases(a)[phase_idx];
    if (ph->wait_for_mask && ((g_req.readiness_mask & ph->wait_for_mask) != ph->wait_for_mask)) {
        res->retry_hint_ms = ph->backoff_ms ? ph->backoff_ms : 200u;
        res->detail = 0x77616974ULL; /* "wait" */
        return PB_RETRY_TRANSIENT;
    }
    long prc = pb_prepare_app_runtime(a);
    if (prc != PB_OK) return prc;
    a->host.boot_kind = trigger;

    if (a->hdr.kind == PB_KIND_PATCH) {
        if (a->hdr.payload_bytes < sizeof(struct pb_patch_table_hdr)) return PB_ERR_FATAL;
        const struct pb_patch_table_hdr *th = (const struct pb_patch_table_hdr *)(a->pkg_map + a->hdr.payload_off);
        u64 need = sizeof(*th) + (u64)th->count * sizeof(struct pb_patch_record);
        if (need > a->hdr.payload_bytes) return PB_ERR_FATAL;
        const struct pb_patch_record *recs = (const struct pb_patch_record *)(th + 1);
        long rc = pb_patch_apply_impl(recs, th->count, &res->detail);
        if (rc == PB_OK || rc == PB_OK_ALREADY) { a->running = 1; (void)pb_menu_sync_ready_rows(); }
        return rc;
    }
    if (a->hdr.kind == PB_KIND_NATIVE_PIC) {
        pb_app_entry_fn fn = (pb_app_entry_fn)a->pic.entry;
        if (!a->probed) {
            long probe_rc = fn(&a->host, PB_OP_PROBE, 0, res);
            if (probe_rc == PB_RETRY_TRANSIENT) return PB_RETRY_TRANSIENT;
            if (probe_rc != PB_OK && probe_rc != PB_OK_ALREADY) return probe_rc;
            a->probed = 1;
        }
        g_phase_checkpoint_tid = pb_sc(178 /* gettid */, 0, 0, 0, 0, 0, 0);
        g_phase_checkpoint_host = &a->host;
        long rc = fn(&a->host, PB_OP_PHASE_RUN, ph->entry_index, res);
        g_phase_checkpoint_host = 0;
        if (rc == PB_OK || rc == PB_OK_ALREADY) { a->running = 1; (void)pb_menu_sync_ready_rows(); }
        return rc;
    }
    return PB_OK;
}

/* Resource and runtime calls share ownership of a package's mapped module/state. */
static long pb_exec_phase(struct pb_loaded_app *a,u32 phase_idx,u32 trigger,struct pb_phase_result *res) {
    if(__atomic_exchange_n(&a->execution_busy,1u,__ATOMIC_ACQ_REL)){
        memset(res,0,sizeof(*res));res->retry_hint_ms=100u;return PB_RETRY_TRANSIENT;
    }
    long rc=pb_personal_allowed(a) ? pb_exec_phase_impl(a,phase_idx,trigger,res) : -13;
    __atomic_store_n(&a->execution_busy,0u,__ATOMIC_RELEASE);return rc;
}
static long pb_resource_call(struct pb_loaded_app *a,struct pb_resource_request *r) {
    if(!a||!a->used||a->ephemeral||a->hdr.kind!=PB_KIND_NATIVE_PIC||
       !(a->hdr.flags&PB_PKG_FLAG_RESOURCE_OPS)||!(a->man.capabilities_mask&PB_CAP_FS_DATA))return -95;
    if(!r||r->version!=PB_RESOURCE_ABI||r->input_bytes>PB_MAX_ASSET_BYTES||r->output_cap>PB_MAX_ASSET_BYTES)return -22;
#if PB_GUARDED_LIFECYCLE
    /* Preflight and cleanup are called under the outer operation's lifecycle lock. */
    PB_GUARD_SCOPE_IF(r->action != PB_RESOURCE_PREFLIGHT && r->action != PB_RESOURCE_CLEANUP);
#endif
    if(__atomic_exchange_n(&a->execution_busy,1u,__ATOMIC_ACQ_REL))return -16;
    long rc=pb_prepare_app_runtime(a);
    if(!rc)rc=((pb_app_entry_fn)a->pic.entry)(&a->host,PB_OP_RESOURCE,0u,r);
    if(!rc&&(r->output_bytes>r->output_cap||(!r->output&&r->output_bytes)))rc=-75;
    __atomic_store_n(&a->execution_busy,0u,__ATOMIC_RELEASE);return rc;
}

/* ---- Dynamic DAG Topological Scheduler + Non-Blocking Deferred Retry Engine ---- */
static struct pb_plan_node g_nodes[PB_MAX_TOTAL_PHASES];
static u8 g_adj[PB_MAX_TOTAL_PHASES][PB_MAX_TOTAL_PHASES]; /* 0=none, 1=hard, 2=soft */
static u32 g_node_count = 0;

static int pb_find_plan_node(const char *app_id, const char *phase_id) {
    for (u32 i = 0; i < g_node_count; ++i) {
        const struct pb_loaded_app *a = &g_apps[g_nodes[i].app_idx];
        const struct pb_phase_desc *ph = &app_phases(a)[g_nodes[i].phase_idx];
        if (pb_streq(a->man.app_id, app_id, 32) && pb_streq(ph->phase_id, phase_id, 24))
            return (int)i;
    }
    return -1;
}

/* Global runtime state for staged boot progress, SD safe-mode, previous boot log, & dual-slot core */
static u32 g_sd_state = PB_SD_NOT_MOUNTED;
static u32 g_boot_in_progress = 0;
static u32 g_boot_done = 0;
static u32 g_boot_total = 0;
static char g_boot_cur_name[48];
static struct pb_boot_log g_prev_boot_log;
static u32 g_prev_boot_valid = 0;
static struct pb_core_slot_state g_core_state;
static u32 g_core_state_valid = 0;
static u32 g_core_just_confirmed = 0;

static int pb_core_state_load(struct pb_core_slot_state *st) {
    u64 got = 0;
    if (pb_read_all("/setting/pb/core/state.bin", (u8 *)st, sizeof(*st), &got) != 0 || got != sizeof(*st)) return 0;
    static const u8 m[8] = {'P','B','C','S','T','0','1',0};
    if (!pb_memeq(st->magic, m, 8) || st->version != 1u) return 0;
    return pb_crc32((const u8 *)st, sizeof(*st) - 8u) == st->crc32;
}

static long pb_core_state_save(struct pb_core_slot_state *st) {
    static const u8 m[8] = {'P','B','C','S','T','0','1',0};
    memcpy(st->magic, m, 8);
    st->version = 1u;
    st->crc32 = pb_crc32((const u8 *)st, sizeof(*st) - 8u);
    pb_sc(34 /* SYS_MKDIRAT */, AT_FDCWD, (long)"/setting/pb", 0755, 0, 0, 0);
    pb_sc(34 /* SYS_MKDIRAT */, AT_FDCWD, (long)"/setting/pb/core", 0755, 0, 0, 0);
    pb_sc(34 /* SYS_MKDIRAT */, AT_FDCWD, (long)"/setting/pb/staging", 0755, 0, 0, 0);
    long wrc = pb_write_sync("/setting/pb/staging/core_state.tmp", (const u8 *)st, sizeof(*st));
    if (wrc != 0) return wrc;
    return pb_sc(SYS_RENAMEAT, AT_FDCWD, (long)"/setting/pb/staging/core_state.tmp",
                 AT_FDCWD, (long)"/setting/pb/core/state.bin", 0, 0);
}

static void pb_core_confirm_boot(void) {
    g_core_just_confirmed = 0;
    g_core_state_valid = pb_core_state_load(&g_core_state) ? 1u : 0u;
    if (!g_core_state_valid) return;
    if (g_core_state.pending_status == PB_CORE_PENDING_STAGED && g_core_state.pending_tries >= 1u) {
#if PB_NATIVE_MENU_V1
        if (g_core_state.pending_ver != PB_CORE_VERSION_CODE || g_core_state.active_source != 2u) return;
#endif
        /* Trial boot survived core self-check: atomically promote pending.a1 -> confirmed.a1 */
        long rrc = pb_sc(SYS_RENAMEAT, AT_FDCWD, (long)"/setting/pb/core/pending.a1",
                         AT_FDCWD, (long)"/setting/pb/core/confirmed.a1", 0, 0);
        if (rrc == 0) {
            g_core_state.confirmed_ver = g_core_state.pending_ver;
            g_core_state.confirmed_bytes = g_core_state.pending_bytes;
            memcpy(g_core_state.confirmed_sha256, g_core_state.pending_sha256, 32u);
            g_core_state.pending_status = PB_CORE_PENDING_NONE;
            g_core_state.pending_tries = 0u;
            g_core_state.pending_ver = 0ULL;
            g_core_state.pending_bytes = 0u;
            g_core_state.failed_ver = 0ULL;
            g_core_state.active_source = 1u;
            memset(g_core_state.pending_sha256, 0, 32u);
            if (pb_core_state_save(&g_core_state)) return;
            g_core_just_confirmed = 1u;
            pb_log_add("pb.core", "confirm_upgrade", 1, 0, g_core_state.confirmed_ver, 0, PB_EVT_CORE_UPGRADE, 0);
        }
    } else if (g_core_state.pending_status == PB_CORE_PENDING_ROLLED_BACK && g_core_state.failed_ver) {
        pb_log_add("pb.core", "rollback_recovered", 1, -14, g_core_state.failed_ver, 0, PB_EVT_CORE_ROLLBACK, 0);
    }
}

/* Distinguish SD_NOT_MOUNTED vs SD_MOUNTED_NO_MARKER vs SD_SAFE_TRIGGERED (POWERBOX_SAFE) */
static u32 pb_check_sd_safe_boot(void) {
    static const char *const sd_roots[] = { "/mnt/sdcard", "/media/sdcard", "/tmp/pb_sd" };
    for (u32 i = 0; i < 3u; ++i) {
        char mkr[64], ready[64];
        u32 rlen = pb_strlen(sd_roots[i], 32u);
        memcpy(mkr, sd_roots[i], rlen);
        memcpy(mkr + rlen, "/POWERBOX_SAFE", 15u);
        if (pb_file_exists(mkr)) {
            g_sd_state = PB_SD_SAFE_TRIGGERED;
            return g_sd_state;
        }
        /* Check if SD mount root is actually present/mounted (directory open or DCIM/marker) */
        long dfd = pb_sc(SYS_OPENAT, AT_FDCWD, (long)sd_roots[i], O_RDONLY | O_DIRECTORY | O_CLOEXEC, 0, 0, 0);
        if (dfd >= 0) {
            u8 dbuf[256];
            long n = pb_sc(SYS_GETDENTS64, dfd, (long)dbuf, sizeof(dbuf), 0, 0, 0);
            pb_sc(SYS_CLOSE, dfd, 0, 0, 0, 0, 0);
            /* On real Linux, an empty unmounted mountpoint has only . and ..; check for DCIM/mounted sentinel or non-empty dir */
            memcpy(ready, sd_roots[i], rlen);
            memcpy(ready + rlen, "/DCIM", 6u);
            if (pb_file_exists(ready) || n > 64) {
                g_sd_state = PB_SD_MOUNTED_NO_MARKER;
                return g_sd_state;
            }
        }
    }
    g_sd_state = PB_SD_NOT_MOUNTED;
    return g_sd_state;
}

static int pb_node_before(u32 a_idx, u32 b_idx) {
    const struct pb_plan_node *na = &g_nodes[a_idx], *nb = &g_nodes[b_idx];
    int ua = (na->sched_rank > 0u && na->sched_rank < 1000u);
    int ub = (nb->sched_rank > 0u && nb->sched_rank < 1000u);
    if (ua || ub) {
        if (ua && !ub) return 1;
        if (!ua && ub) return 0;
        if (na->sched_rank != nb->sched_rank) return na->sched_rank < nb->sched_rank;
    }
    if (na->band != nb->band) return na->band < nb->band;
    if (na->sched_rank != nb->sched_rank) return na->sched_rank < nb->sched_rank;
    const struct pb_loaded_app *aa = &g_apps[na->app_idx], *ab = &g_apps[nb->app_idx];
    int c = pb_strcmp(aa->man.app_id, ab->man.app_id, 32);
    if (c != 0) return c < 0;
    return pb_strcmp(app_phases(aa)[na->phase_idx].phase_id, app_phases(ab)[nb->phase_idx].phase_id, 24) < 0;
}

static void pb_propagate_hard_block(u32 failed_idx) {
    for (u32 v = 0; v < g_node_count; ++v) {
        if (g_adj[failed_idx][v] == 1u && (g_nodes[v].state == 0u || g_nodes[v].state == 3u)) {
            g_nodes[v].state = 5u; /* BLOCKED */
            g_log.phases_blocked++;
            const struct pb_loaded_app *av = &g_apps[g_nodes[v].app_idx];
            const struct pb_phase_desc *pv = &app_phases(av)[g_nodes[v].phase_idx];
            pb_log_add(av->man.app_id, pv->phase_id, 0, -105, failed_idx, 0, PB_EVT_DEP_FAILED, g_nodes[v].band);
            pb_propagate_hard_block(v);
        }
        /* Soft edge releases indegree even if upstream failed */
        if (g_adj[failed_idx][v] == 2u && g_nodes[v].indegree > 0u) {
            g_nodes[v].indegree--;
        }
    }
}

static int pb_run_selected_apps(const u8 selected[PB_MAX_APPS], u32 trigger, u32 core_streak) {
    g_node_count = 0;
    memset(g_adj, 0, sizeof(g_adj));

    /* 1. Expand all matching phases for selected apps */
    for (u32 a = 0; a < g_app_count; ++a) {
        if (!selected[a]) continue;
        const struct pb_loaded_app *app = &g_apps[a];
        const struct pb_phase_desc *phs = app_phases(app);
        for (u32 p = 0; p < app->man.phase_count && g_node_count < PB_MAX_TOTAL_PHASES; ++p) {
            if (!(phs[p].triggers & trigger)) continue;
            struct pb_plan_node *nd = &g_nodes[g_node_count++];
            memset(nd, 0, sizeof(*nd));
            nd->app_idx = a;
            nd->phase_idx = p;
            nd->band = phs[p].band;
            nd->sched_rank = 0xFFFFFFFFu;
            nd->max_attempts = phs[p].max_attempts ? phs[p].max_attempts : 10u;
            nd->backoff_ms = phs[p].backoff_ms ? phs[p].backoff_ms : 250u;
            nd->deadline_ms = phs[p].deadline_ms ? phs[p].deadline_ms : 15000u;
            const struct pb_sched_entry *se = pb_sched_lookup(app->man.app_id, phs[p].phase_id);
            if (se) {
                nd->sched_rank = se->priority_rank;
                if (se->band_override != PB_BAND_KEEP) nd->band = se->band_override;
                if (se->max_attempts_override) nd->max_attempts = se->max_attempts_override;
                if (se->backoff_ms_override) nd->backoff_ms = se->backoff_ms_override;
                if (se->deadline_ms_override) nd->deadline_ms = se->deadline_ms_override;
            }
            /* User custom startup priority (1..999) overrides default order among ready nodes;
             * DAG hard dependencies always take strict precedence over user priority! */
            struct pb_config_entry *uce = pb_cfg_find(app->man.app_id);
            if (uce && uce->user_priority > 0u && uce->user_priority < 1000u) {
                nd->sched_rank = uce->user_priority;
            }
        }
    }
    g_log.phases_planned += g_node_count;
    g_boot_total = g_node_count;
    g_boot_done = 0;

    /* 2. Build hard (REQUIRES) and soft (AFTER/BEFORE) DAG edges */
    for (u32 i = 0; i < g_node_count; ++i) {
        const struct pb_loaded_app *app = &g_apps[g_nodes[i].app_idx];
        const struct pb_dep_desc *deps = app_deps(app);
        for (u32 d = 0; d < app->man.dep_count; ++d) {
            if (deps[d].from_phase_idx != g_nodes[i].phase_idx) continue;
            int t = pb_find_plan_node(deps[d].target_app_id, deps[d].target_phase_id);
            if (deps[d].kind == PB_DEP_REQUIRES) {
                /* Check if target app is already running (e.g. during manual load) */
                int already_ok = 0;
                if (t < 0) {
                    for (u32 k = 0; k < g_app_count; ++k) {
                        if (g_apps[k].used && g_apps[k].running &&
                            pb_streq(g_apps[k].man.app_id, deps[d].target_app_id, 32)) {
                            already_ok = 1;
                            break;
                        }
                    }
                }
                if (t >= 0) {
                    if (!g_adj[t][i]) g_nodes[i].indegree++;
                    g_adj[t][i] = 1u; /* hard */
                } else if (!already_ok) {
                    g_nodes[i].state = 5u; /* BLOCKED: missing hard dependency */
                    g_log.phases_blocked++;
                    pb_log_add(app->man.app_id, app_phases(app)[g_nodes[i].phase_idx].phase_id,
                                0, -2, d, 0, PB_EVT_DEP_MISSING, g_nodes[i].band);
                }
            } else if (deps[d].kind == PB_DEP_AFTER) {
                if (t >= 0 && t != (int)i) {
                    if (!g_adj[t][i]) { g_adj[t][i] = 2u; g_nodes[i].indegree++; }
                }
            } else if (deps[d].kind == PB_DEP_BEFORE) {
                if (t >= 0 && t != (int)i) {
                    if (!g_adj[i][t]) { g_adj[i][t] = 2u; g_nodes[t].indegree++; }
                }
            }
        }
    }
    /* Propagate any initial missing-dep blocks */
    for (u32 i = 0; i < g_node_count; ++i) {
        if (g_nodes[i].state == 5u) pb_propagate_hard_block(i);
    }

    /* 3. Execute with priority selection + non-blocking Deferred Retry Queue */
    for (;;) {
        u64 now = pb_now_ns();
        int best = -1;
        int earliest_deferred = -1;
        u32 pending_left = 0;

        for (u32 i = 0; i < g_node_count; ++i) {
            if (g_nodes[i].state != 0u && g_nodes[i].state != 3u) continue;
            pending_left++;
            if (g_nodes[i].indegree != 0u) continue;
            if (g_nodes[i].state == 3u && g_nodes[i].next_due_ns > now) {
                if (earliest_deferred < 0 || g_nodes[i].next_due_ns < g_nodes[earliest_deferred].next_due_ns) {
                    earliest_deferred = (int)i;
                }
                continue;
            }
            if (best < 0 || pb_node_before(i, (u32)best)) best = (int)i;
        }

        if (best < 0) {
            if (earliest_deferred >= 0) {
                u64 wait_ns = g_nodes[earliest_deferred].next_due_ns - now;
                u32 wait_ms = (u32)((wait_ns + 999999ULL) / 1000000ULL);
                if (wait_ms > 500u) wait_ms = 500u;
                pb_sleep_ms(wait_ms ? wait_ms : 1u);
                continue;
            }
            /* Any remaining pending_left with indegree > 0 indicates a dependency cycle */
            if (pending_left > 0) {
                for (u32 i = 0; i < g_node_count; ++i) {
                    if (g_nodes[i].state == 0u || g_nodes[i].state == 3u) {
                        g_nodes[i].state = 5u;
                        g_log.phases_blocked++;
                        const struct pb_loaded_app *a = &g_apps[g_nodes[i].app_idx];
                        pb_log_add(a->man.app_id, app_phases(a)[g_nodes[i].phase_idx].phase_id,
                                    0, -40 /* ELOOP */, 0, 0, PB_EVT_DEP_CYCLE, g_nodes[i].band);
                    }
                }
            }
            break;
        }

        struct pb_plan_node *nd = &g_nodes[best];
        struct pb_loaded_app *app = &g_apps[nd->app_idx];
        const struct pb_phase_desc *ph = &app_phases(app)[nd->phase_idx];
        pb_strcopy(g_boot_cur_name, app->man.display_name[0] ? app->man.display_name : app->man.app_id, sizeof(g_boot_cur_name));

        u64 t0 = pb_now_ns();
        if (!nd->first_try_ns) nd->first_try_ns = t0;
        nd->attempts++;

        pb_pnd_save(PB_PND_PHASE_RUNNING, core_streak, app->man.app_id, ph->phase_id, app->pkg_sha_lo);
        struct pb_phase_result pres;
        long rc = pb_exec_phase(app, nd->phase_idx, trigger, &pres);
        pb_pnd_save(PB_PND_CORE_BOOTING, core_streak, 0, 0, 0);
        u64 elapsed = pb_now_ns() - t0;

        if (rc == PB_OK || rc == PB_OK_ALREADY) {
            g_boot_done++;
            nd->state = (rc == PB_OK) ? 1u : 2u;
            g_log.phases_ok++;
            pb_log_add(app->man.app_id, ph->phase_id, nd->attempts, rc, pres.detail, elapsed,
                        (rc == PB_OK) ? PB_EVT_PHASE_OK : PB_EVT_PHASE_ALREADY, nd->band);
            for (u32 v = 0; v < g_node_count; ++v) {
                if (g_adj[best][v] && g_nodes[v].indegree > 0u) g_nodes[v].indegree--;
            }
        } else if (rc == PB_RETRY_TRANSIENT) {
            g_log.phases_retried++;
            u64 spent_ms = (pb_now_ns() - nd->first_try_ns) / 1000000ULL;
            if (nd->attempts < nd->max_attempts && spent_ms < nd->deadline_ms) {
                u32 delay_ms = pres.retry_hint_ms > nd->backoff_ms ? pres.retry_hint_ms : nd->backoff_ms;
                nd->state = 3u; /* DEFERRED */
                nd->next_due_ns = pb_now_ns() + (u64)delay_ms * 1000000ULL;
            } else {
                nd->state = 4u; /* TIMEOUT FAILED */
                g_log.phases_failed++;
                pb_log_add(app->man.app_id, ph->phase_id, nd->attempts, -110, pres.detail, elapsed,
                            PB_EVT_PHASE_TIMEOUT, nd->band);
                pb_propagate_hard_block((u32)best);
            }
        } else if (rc == PB_ERR_UNCERTAIN) {
            nd->state = 6u;
            g_log.phases_failed++;
            pb_log_add(app->man.app_id, ph->phase_id, nd->attempts, rc, pres.detail, elapsed,
                        PB_EVT_PHASE_UNCERTAIN, nd->band);
            pb_propagate_hard_block((u32)best);
        } else {
            nd->state = 4u;
            g_log.phases_failed++;
            pb_log_add(app->man.app_id, ph->phase_id, nd->attempts, rc, pres.detail, elapsed,
                        PB_EVT_PHASE_FATAL, nd->band);
            pb_propagate_hard_block((u32)best);
        }
    }
    return 0;
}

/* ---- Runtime Manual Load / Stop Entrypoint (for Phase 2 HTTP / Menu) ---- */
#if PB_GUARDED_LIFECYCLE
static long pb_core_manual_locked(struct pb_manual_request *mreq) {
#else
static long pb_core_manual_op(struct pb_manual_request *mreq) {
#endif
    if (!mreq || mreq->magic != 0x314e414d42500000ULL) return -22;
    g_log.manual_ops++;
    int idx = -1;
    for (u32 i = 0; i < g_app_count; ++i) {
        if (g_apps[i].used && pb_streq(g_apps[i].man.app_id, mreq->app_id, 32)) {
            idx = (int)i;
            break;
        }
    }
    if (mreq->op == 4u) { /* GET_LOG */
        mreq->out_status = 0;
        mreq->out_detail = (u64)&g_log;
        return 0;
    }
    if (idx < 0) {
        mreq->out_status = -2;
        return -2;
    }
    struct pb_loaded_app *app = &g_apps[idx];
    if (pb_personal(&app->hdr) && (!pb_personal_allowed(app) ||
        (mreq->op==3u && mreq->mode_arg==PB_MODE_AUTO))) return mreq->out_status=-13;
#if PB_GUARDED_LIFECYCLE
    if (pb_persistent(app)) return mreq->out_status = -95;
    if (pb_guarded(app)) {
        if (mreq->op == 1u && app->config_mode != PB_MODE_AUTO)
            return mreq->out_status = -13;
        if (mreq->op == 2u || mreq->op == 3u)
            return mreq->out_status = pb_guard_change(app, mreq);
    }
#endif
    if (mreq->op == 1u) { /* MANUAL START (also clears quarantine if manual run succeeds!) */
        if (app->needs_reboot) {
            mreq->out_status = -11;
            return -11;
        }
        u8 sel[PB_MAX_APPS];
        memset(sel, 0, sizeof(sel));
        sel[idx] = 1u;
        u32 ok_before = g_log.phases_ok;
        u32 fail_before = g_log.phases_failed + g_log.phases_blocked;
        pb_run_selected_apps(sel, PB_TRIG_MANUAL, 0);
        pb_pnd_save(PB_PND_IDLE, 0, 0, 0, 0);
        if (g_log.phases_ok > ok_before && (g_log.phases_failed + g_log.phases_blocked) == fail_before) {
            if (app->quarantined) {
                app->quarantined = 0;
                struct pb_config_entry *ce = pb_cfg_find_or_add(app->man.app_id, (u8)app->config_mode);
                if (ce) { ce->quarantined = 0; (void)pb_cfg_save(); }
            }
            pb_log_add(app->man.app_id, "manual_start", 1, PB_OK, 0, 0, PB_EVT_MANUAL_OK, 0);
            pb_flush_log();
            mreq->out_status = PB_OK;
            return PB_OK;
        }
        pb_flush_log();
        mreq->out_status = PB_ERR_FATAL;
        return PB_ERR_FATAL;
    }
    if (mreq->op == 2u) { /* MANUAL STOP */
        if (!(app->hdr.flags & PB_PKG_FLAG_HOT_STOP)) {
            mreq->out_status = PB_ERR_NOTSUP;
            return PB_ERR_NOTSUP;
        }
        long rc = PB_ERR_NOTSUP;
        if (app->hdr.kind == PB_KIND_PATCH) {
            const struct pb_patch_table_hdr *th = (const struct pb_patch_table_hdr *)(app->pkg_map + app->hdr.payload_off);
            const struct pb_patch_record *recs = (const struct pb_patch_record *)(th + 1);
            rc = pb_patch_revert_impl(recs, th->count, &mreq->out_detail);
        } else if (app->hdr.kind == PB_KIND_NATIVE_PIC && app->pic.entry) {
            struct pb_phase_result res = {0};
            rc = ((pb_app_entry_fn)app->pic.entry)(&app->host, PB_OP_STOP, 0, &res);
            mreq->out_detail = res.detail;
        }
        if (rc == PB_OK) {
            app->running = 0;
            (void)pb_menu_sync_ready_rows();
            pb_log_add(app->man.app_id, "manual_stop", 1, rc, mreq->out_detail, 0, PB_EVT_MANUAL_STOP, 0);
            pb_flush_log();
        }
        mreq->out_status = rc;
        return rc;
    }
    if (mreq->op == 3u) { /* SET_MODE (AUTO / MANUAL / DISABLED) */
        app->config_mode = mreq->mode_arg;
        struct pb_config_entry *ce = pb_cfg_find_or_add(app->man.app_id, (u8)mreq->mode_arg);
        if (ce) { ce->mode = (u8)mreq->mode_arg; (void)pb_cfg_save(); }
        mreq->out_status = 0;
        return 0;
    }
    mreq->out_status = -22;
    return -22;
}

#if PB_GUARDED_LIFECYCLE
static long pb_core_manual_op(struct pb_manual_request *mreq) {
    PB_GUARD_SCOPE_IF(1);
    return pb_core_manual_locked(mreq);
}
#endif

/* ---- Phase 2: Wireless Micro-HTTP Server & On-Camera Single-Entry Menu Bridge ---- */
#if PB_NATIVE_MENU_V1
static _Atomic u32 g_menu_mount_flags = 0;
static _Atomic i64 g_menu_mount_rc = -116;
#else
static u32 g_menu_mount_flags = 0;
static i64 g_menu_mount_rc = -116;
#endif
static u32 g_wifi_thread_running = 0;
static u32 g_menu_waiter_running = 0;
static long pb_menu_mount_native(const char *phase, u32 streak, u32 next_state);
#include "pb_factory.h"
static u32 g_pb_mymenu_saved_count;
static u32 g_pb_mymenu_restored_count;
#include "pb_httpd.h"
#include "pb_menu_bridge.h"

static long pb_core_control_op(struct pb_control_request *creq) {
    if (!creq || creq->magic != 0x314c544342500000ULL) return -22;
    long rc = -22;
    creq->out_len = 0;
    switch (creq->op) {
    case 10u: /* WIFI_START */
        rc = pb_wireless_start();
        break;
    case 11u: /* WIFI_STOP */
        pb_wireless_stop();
        rc = 0;
        break;
    case 12u: /* WIFI_POLL */
        rc = pb_wireless_poll_once(creq->arg0 ? creq->arg0 : 100u);
        break;
    case 13u: /* HTTP_HANDLE (buffer-to-buffer HTTP/1.1 dispatch) */
        if (creq->in_ptr && creq->out_ptr && creq->out_cap >= 128u) {
            rc = pb_http_handle_buffer((const u8 *)creq->in_ptr, creq->in_len,
                                        (u8 *)creq->out_ptr, creq->out_cap, &creq->out_len);
        }
        break;
    case 14u: /* WIFI_INFO ("active|ip|port|pin|token") */
        if (creq->out_ptr && creq->out_cap >= 96u) {
            struct pb_buf b;
            jb_init(&b, (char *)creq->out_ptr, creq->out_cap);
            jb_u64(&b, g_wifi.active); jb_raw(&b, "|", 1);
            jb_str(&b, g_wifi.wlan_ip); jb_raw(&b, "|", 1);
            jb_u64(&b, g_wifi.port); jb_raw(&b, "|", 1);
            jb_str(&b, g_wifi.pin); jb_raw(&b, "|", 1);
            jb_str(&b, g_wifi.token);
            creq->out_len = b.len;
            rc = 0;
        }
        break;
    case 20u: /* MENU_LABEL */
        if (creq->out_ptr && creq->out_cap >= 16u) {
            rc = pb_menu_leaf_label(creq->arg0, (char *)creq->out_ptr, (u32)creq->out_cap);
            creq->out_len = pb_strlen((const char *)creq->out_ptr, (u32)creq->out_cap);
        }
        break;
    case 21u: /* MENU_CONFIRM */
        rc = pb_menu_leaf_confirm(creq->arg0);
        break;
    case 22u: /* MENU_REGISTER */
#if PB_NATIVE_MENU_V1
        rc = -95; /* Registration is part of the guarded mount transaction. */
#else
        rc = pb_menu_register_native(g_req.app_bias, creq->in_ptr, creq->in_len, creq->out_cap, creq->arg0);
#endif
        break;
    case 23u: /* MENU_MOUNT (complete Scheme B mount: descriptors + std::map + 3 text hooks + Setup Option row) */
        rc = pb_menu_mount_native("mount_manual", 0, PB_PND_IDLE);
        creq->out_len = g_menu_mount_flags;
        break;
    default:
        rc = -22;
        break;
    }
    creq->out_status = rc;
    return rc;
}

/* ---- Detached Background Threads (reusing verified A6700 2.00 libpthread guards) ---- */
static long pb_spawn_detached_pthread(void *(*entry)(void *)) {
    static const u8 plt_g[16] = {176,189,1,144,17,90,68,249,16,194,34,145,32,2,31,214};
    static const u8 self_g[16] = {64,208,59,213,0,192,27,209,192,3,95,214,0,0,0,0};
    static const u8 create_g[16] = {253,123,177,169,253,3,0,145,247,99,3,169,248,3,2,170};
    static const u8 detach_g[16] = {2,208,64,185,162,3,248,55,253,123,190,169,225,3,0,170};
    u64 bias = g_req.app_bias;
    u8 rb[16];
    u64 target = 0;
    if (pb_mem_read_safe(bias + 0x176cf70ULL, rb, 16u) != 0 || !pb_memeq(rb, plt_g, 16u)) return -3;
    if (pb_mem_read_safe(bias + 0x4f208b0ULL, &target, 8u) != 0 || target < 0x8440ULL || target >= 0x8000000000ULL) return -5;
    u64 lib = target - 0x8440ULL;
    if (lib & 4095u) return -5;
    if (pb_mem_read_safe(target, rb, 16u) != 0 || !pb_memeq(rb, self_g, 16u)) return -6;
    if (pb_mem_read_safe(lib + 0x7320ULL, rb, 16u) != 0 || !pb_memeq(rb, create_g, 16u)) return -6;
    if (pb_mem_read_safe(lib + 0x7fc0ULL, rb, 16u) != 0 || !pb_memeq(rb, detach_g, 16u)) return -6;
    typedef int (*create_fn)(u64 *, const void *, void *(*)(void *), void *);
    typedef int (*detach_fn)(u64);
    u64 tid = 0;
    if (((create_fn)(lib + 0x7320ULL))(&tid, 0, entry, 0) != 0) return -8;
    (void)((detach_fn)(lib + 0x7fc0ULL))(tid);
    return 0;
}

static void *pb_wifi_daemon_thread(void *arg) {
    (void)arg;
    /* Start listening immediately on 0.0.0.0:6700 and persist PIN right away */
    if (!g_wifi.active && pb_wireless_start() != 0) {
        __atomic_store_n(&g_wifi_thread_running, 0u, __ATOMIC_RELEASE);
        return 0;
    }
    pb_wifi_guard_init(pb_now_ns());
    struct pb_lan_discovery discovery = {.fd = -1};
    while (g_wifi.active) {
        u64 now_ns = pb_now_ns();
        pb_lan_poll(&discovery, now_ns);
        long prc = pb_wireless_poll_once(250u);
        if (prc == -110 || prc == -19) break;
        /* Retry deferred menu mount unless auto-quarantined */
        if (g_menu_mount_rc == -116 && !(g_cfg.flags & PB_CFG_MENU_QUARANTINED)) {
            (void)pb_menu_mount_native("mount_wifi_retry", 0, PB_PND_IDLE);
        }
        u64 post_ns = pb_now_ns();
        pb_wifi_guard_tick(post_ns);
        pb_cold_reboot_poll(post_ns);
    }
    pb_lan_close(&discovery);
    __atomic_store_n(&g_wifi_thread_running, 0u, __ATOMIC_RELEASE);
    return 0;
}

static void *pb_menu_waiter_thread(void *arg) {
    (void)arg;
    for (u32 i = 0; i < 60u && g_menu_mount_rc == -116; ++i) {
        pb_sleep_ms(500u);
        if (g_cfg.flags & PB_CFG_MENU_QUARANTINED) break;
        long drc = pb_menu_mount_native("mount_deferred", 0, PB_PND_IDLE);
        if (drc == 0) {
            pb_log_add("pb.menu", "mount_deferred", i + 1u, 0, g_menu_mount_flags, 0, PB_EVT_PHASE_OK, 4);
            pb_flush_log();
            break;
        }
    }
    __atomic_store_n(&g_menu_waiter_running, 0u, __ATOMIC_RELEASE);
    return 0;
}

static long pb_spawn_wifi_daemon(void) {
    if (__atomic_exchange_n(&g_wifi_thread_running, 1u, __ATOMIC_ACQ_REL)) return 0;
    long rc = pb_spawn_detached_pthread(pb_wifi_daemon_thread);
    if (rc != 0) __atomic_store_n(&g_wifi_thread_running, 0u, __ATOMIC_RELEASE);
    return rc;
}

static long pb_spawn_menu_waiter(void) {
    if (__atomic_exchange_n(&g_menu_waiter_running, 1u, __ATOMIC_ACQ_REL)) return 0;
    long rc = pb_spawn_detached_pthread(pb_menu_waiter_thread);
    if (rc != 0) __atomic_store_n(&g_menu_waiter_running, 0u, __ATOMIC_RELEASE);
    return rc;
}

/* ---- Main Entrypoint ---- */
__attribute__((visibility("default")))
long pb_core_boot(struct pb_core_request *req) {
    if (!req || req->magic != 0x3145524f43425000ULL || req->version != 1u || !req->app_bias) {
        return -22;
    }
    g_req = *req;
    g_req.base_caps_mask |= PB_BASE_NATIVE_MENU_READY | PB_BASE_MENU_HUB_V2 | PB_BASE_RESOURCE_OPS;
#if PB_GUARDED_LIFECYCLE
    g_req.base_caps_mask |= PB_BASE_GUARDED_LIFECYCLE | PB_BASE_PERSISTENT_NATIVE;
    g_guard_inventory_unknown = 0;
#endif
    memset(&g_log, 0, sizeof(g_log));
    memcpy(g_log.magic, "PBLOG01", 8);
    g_log.version = 1;
    g_log.boot_gen = req->boot_generation;
    g_log.boot_kind = req->boot_kind;
    g_log.base_caps_mask = g_req.base_caps_mask;
    g_log.t_entry_ns = pb_now_ns();
    g_order_seq = 0;
    g_app_count = 0;
    memset(g_apps, 0, sizeof(g_apps));
    memset(g_services, 0, sizeof(g_services));
    pb_clook_reg_init(&g_clook_registry);
#ifdef PB_NC_PREVIEW_TRIAL
    (void)pb_svc_register(PB_CLOOK_FIELD_SERVICE, PB_CLOOK_FIELD_ABI, &pb_field_provider);
#endif
    (void)pb_svc_register(PB_CLOOK_REG_SERVICE_NAME, PB_CLOOK_REG_SERVICE_VER, &g_clook_registry);

    req->out_log_ptr = (u64)&g_log;
    req->out_manual_fn = (u64)pb_core_manual_op;
    req->out_control_fn = (u64)pb_core_control_op;

    /* Preserve previous boot log so both Web UI & Camera Menu can inspect last boot result */
    {
        u64 prev_len = 0;
        g_prev_boot_valid = 0;
        if (pb_read_all("/setting/pb/boot.log", (u8 *)&g_prev_boot_log, sizeof(g_prev_boot_log), &prev_len) == 0 &&
            prev_len == sizeof(g_prev_boot_log) && pb_memeq(g_prev_boot_log.magic, (const u8 *)"PBLOG01", 8)) {
            g_prev_boot_valid = 1u;
        }
    }

    pb_cfg_load();
    pb_owner_load();
    g_log.config_flags = g_cfg.flags;

#ifdef PB_SIMULATE_BOOT_CRASH
    /* Deliberate bad-core test fixture: fails self-check BEFORE confirming upgrade! */
    return -14;
#endif

    /* A v2.2.0 trial is confirmed only after the native model publishes its menu. */
#if PB_NATIVE_MENU_V1
    g_core_state_valid = pb_core_state_load(&g_core_state) ? 1u : 0u;
#else
    pb_core_confirm_boot();
#endif

    u32 core_streak = 0;
    int safe_mode = pb_watchdog_boot_check(&core_streak);
    if (pb_menu_recovery_boot()) safe_mode = 1;
    u32 sd_state = pb_check_sd_safe_boot();
    pb_log_add("pb.sd", sd_state == PB_SD_SAFE_TRIGGERED ? "safe_marker" :
                        (sd_state == PB_SD_MOUNTED_NO_MARKER ? "mounted_clean" : "not_mounted"),
               1, 0, sd_state, 0, PB_EVT_SD_CHECK, 0);
    if (sd_state == PB_SD_SAFE_TRIGGERED) safe_mode = 1;
    g_pb_safe_mode_active = safe_mode ? 1u : 0u;

#ifdef PB_MENU_UPDATES
    if (!safe_mode && !(g_cfg.flags & PB_CFG_MENU_QUARANTINED)) pb_menu_load_data();
#endif

    pb_pnd_save(PB_PND_CORE_BOOTING, core_streak, 0, 0, 0);
    pb_load_schedule();
    pb_discover_apps();
    pb_resolve_app_recovery();

    /* Default Stage 1: Mount single-entry PowerBox menu EARLY in progress view before running features */
    g_boot_in_progress = 1u;
    pb_strcopy(g_boot_cur_name, "初始化", sizeof(g_boot_cur_name));
    if (!(g_cfg.flags & PB_CFG_MENU_QUARANTINED)) {
        long mrc = pb_menu_mount_native("mount", core_streak, PB_PND_CORE_BOOTING);
        if (mrc == 0) {
            pb_log_add("pb.menu", "mount", 1, 0, g_menu_mount_flags, 0, PB_EVT_PHASE_OK, 4);
        } else if (mrc == -115) {
            pb_log_add("pb.menu", "await_native_model", 1, mrc, g_menu_mount_flags, 0, PB_EVT_PHASE_OK, 4);
        } else if (mrc == -116) {
            long wrc_m = pb_spawn_menu_waiter();
            if (wrc_m == 0) {
                pb_log_add("pb.menu", "mount_defer", 1, mrc, g_menu_mount_flags, 0, PB_EVT_PHASE_OK, 4);
            }
        } else {
            pb_log_add("pb.menu", "mount_err", 1, mrc, g_menu_mount_flags, 0, PB_EVT_PHASE_FATAL, 4);
        }
    }

    /* Stage 2: Execute business .pb modules (respecting hard deps > user priority > default schedule) */
    if (safe_mode) {
        g_log.safe_mode = 1;
        pb_log_add("pb.core", sd_state == PB_SD_SAFE_TRIGGERED ? "sd_safe_mode" : "safe_mode",
                   0, 0, core_streak, 0, PB_EVT_SAFE_MODE, 0);
    } else {
        u8 selected[PB_MAX_APPS];
        memset(selected, 0, sizeof(selected));
        for (u32 i = 0; i < g_app_count; ++i) {
            if (g_apps[i].used && g_apps[i].config_mode == PB_MODE_AUTO &&
                !g_apps[i].quarantined && !g_app_boot_cooldown[i]) {
                selected[i] = 1u;
            }
        }
        pb_run_selected_apps(selected, req->boot_kind, core_streak);
        pb_clear_succeeded_fail_counts(selected);
    }

    /* Stage 3: Seamlessly upgrade single-entry PowerBox menu from progress view -> full menu */
    g_boot_in_progress = 0u;
    g_boot_cur_name[0] = 0;
    if (!safe_mode && !(g_cfg.flags & PB_CFG_MENU_QUARANTINED)) {
        pb_mymenu_restore_and_arm();
    }

    /* Safe Mode preserves recovery access even when auto-start is disabled. */
    if (!g_defer_wifi && pb_wifi_should_auto_start(safe_mode)) {
        pb_pnd_save(PB_PND_WIFI_SPAWNING, core_streak, "pb.wifi", "spawn", 0);
        long wrc = pb_spawn_wifi_daemon();
        if (wrc == 0) {
            pb_log_add("pb.wifi", "spawn", 1, wrc, 0, 0, PB_EVT_PHASE_OK, 4);
        }
    }

    /* Disarm pending watchdog ONLY AFTER every boot step has completed cleanly */
    pb_pnd_save(PB_PND_IDLE, 0, 0, 0, 0);
    pb_flush_log();

#if PB_NATIVE_MENU_V1
    if (!g_log.phases_failed) {
        __atomic_store_n(&g_pb_menu_boot_ready, 1u, __ATOMIC_RELEASE);
        pb_menu_confirm_if_ready();
    }
#endif
    req->out_status = g_log.phases_failed ? -1 : 0;
    return (long)req->out_status;
}
