/* PowerBox Native PIC App: 10-Slot Custom Shutter Sound Runtime Adapter (Type B).
 *
 * Wraps the hardware-verified rev=13 10-slot custom shutter sound A1 coordinator
 * (passed as SHA-256 pinned aux_blob inside com.powerbox.custom_sound.pb),
 * provides an isolated 4096-byte a1_boot_context page so diagnostics [1664..1968)
 * never collide with PowerBox's boot_ctx, and publishes "pb.custom_sound.runtime" v1
 * on the PowerBox named service bus.
 */
#include "pb_app.h"
#include "pb_csnd_pin.h"
#include "pb_custom_sound_diagnostic.h"
#include "custom_sound_powerbox.h"

#ifndef CSND_RUNTIME_SERVICE
#define CSND_RUNTIME_SERVICE "pb.custom_sound.runtime"
#endif

#define CSND_AUTOLOAD_DIAG_OFFSET 1664u
#define CSND_TX_DIAG_OFFSET       1536u
#define CSND_TX_DIAG_MAGIC        0x3147494458545343ULL /* "CSTXDIG1" */
#define CSND_TX_DIAG_WORDS        16u
#define CSND_SESSION_NONCE_OFFSET 1344u
_Static_assert(CSND_SESSION_NONCE_OFFSET + 16u <= CSND_TX_DIAG_OFFSET, "nonce and tx diag do not overlap");
_Static_assert(CSND_WAKE_REPORT_OFFSET + CSND_WAKE_REPORT_WORDS * 8u <= CSND_TX_DIAG_OFFSET, "wake report and tx diag do not overlap");
_Static_assert(CSND_TX_DIAG_OFFSET + CSND_TX_DIAG_WORDS * 8u <= CSND_AUTOLOAD_DIAG_OFFSET, "tx diag and autoload diag do not overlap");
#define CSND_DIAG_MAGIC           0x314c444e554f5343ULL /* "CSOUNDL1" */

struct csnd_boot_context {
    u64 version, bias, app_this, pid, creator_tid, handle, parent_state;
    i64 create_rc, detach_rc;
    u8  reservation[192];
    u64 worker_state, worker_error, reserved[17];
};
_Static_assert(sizeof(struct csnd_boot_context) == 416, "csnd_boot_context ABI");

struct pb_csnd_runtime_service {
    u64 generation;
    u64 diag_magic;
    u64 slot_count;
    u64 last_rc;
};

struct csnd_app_priv {
    struct pb_csnd_runtime_service svc;
    u64 published_once;
    u64 retained_mapping;
    u64 retained_bytes;
    struct pb_csnd_diagnostics diagnostic;
};

/* Dedicated 4 KiB RW page for csnd_package diagnostics [1664..1968) & observer [2048..4032) */
static u8 g_csnd_ctx_page[4096] __attribute__((aligned(4096)));

__attribute__((visibility("hidden")))
void *memset(void *dst, int v, unsigned long n) {
    volatile u8 *d = dst;
    for (unsigned long i = 0; i < n; ++i) d[i] = (u8)v;
    return dst;
}

__attribute__((visibility("hidden")))
void *memcpy(void *dst, const void *src, unsigned long n) {
    volatile u8 *d = dst;
    const volatile u8 *s = src;
    for (unsigned long i = 0; i < n; ++i) d[i] = s[i];
    return dst;
}

#include "pb_custom_sound_assets.h"
#ifdef PB_CSND_WAKE_REPORT
_Static_assert(CSND_WAKE_REPORT_OFFSET >= CSND_PB_HUB_OFFSET + 16 &&
               CSND_WAKE_REPORT_OFFSET + CSND_WAKE_REPORT_WORDS*8 <= CSND_AUTOLOAD_DIAG_OFFSET,
               "wake report overlaps sound ABI");
/* Fixed scalar counters only. Reading never wakes the worker or contacts CP. */
static long wake_report_read(struct pb_resource_request *r) {
    if (r->action != PB_RESOURCE_READ || r->slot || !r->output || r->output_cap < 384u) return -22;
    const u64 *words = (const void *)(g_csnd_ctx_page + CSND_WAKE_REPORT_OFFSET);
    if (__atomic_load_n(words,__ATOMIC_ACQUIRE) != CSND_WAKE_REPORT_MAGIC) return -116;
    struct pb_buf b;
    jb_init(&b,(char *)r->output,r->output_cap);
    jb_str(&b,"{\"version\":1,\"wake\":[");
    for (u32 i=1;i<CSND_WAKE_REPORT_WORDS;++i) {
        if (i>1) jb_str(&b,",");
        jb_u64(&b,__atomic_load_n(words+i,__ATOMIC_ACQUIRE));
    }
    jb_str(&b,"]}");
    r->output_bytes=b.len;
    pb_strcopy(r->content_type,"application/json",sizeof(r->content_type));
    return 0;
}
#endif

static int csnd_file_exists(const char *path) {
    long fd = pb_sc(SYS_OPENAT, AT_FDCWD, (long)path, O_RDONLY | O_CLOEXEC, 0, 0, 0);
    if (fd >= 0) {
        (void)pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
        return 1;
    }
    return 0;
}

static long csnd_boot_diag_resource(const struct pb_host_api *host, const struct csnd_app_priv *priv,
                                    struct pb_resource_request *r) {
    if (r->action != PB_RESOURCE_READ || r->slot) return -95;
    if (!r->output || r->output_cap < 768u) return -27;
    const u64 *diag = (const u64 *)(g_csnd_ctx_page + CSND_AUTOLOAD_DIAG_OFFSET);
    const u64 *tx = (const u64 *)(g_csnd_ctx_page + CSND_TX_DIAG_OFFSET);
    int has_diag = (__atomic_load_n(diag, __ATOMIC_ACQUIRE) == CSND_DIAG_MAGIC) ? 1 : 0;
    int has_tx = (__atomic_load_n(tx, __ATOMIC_ACQUIRE) == CSND_TX_DIAG_MAGIC) ? 1 : 0;
    struct pb_buf b;
    jb_init(&b, (char *)r->output, r->output_cap);
    jb_str(&b, "{\"version\":1,\"boot_gen\":"); jb_u64(&b, host->boot_generation);
    jb_str(&b, ",\"running\":"); jb_u64(&b, priv && priv->published_once ? 1u : 0u);
    jb_str(&b, ",\"has_diag\":"); jb_u64(&b, (u64)has_diag);
    jb_str(&b, ",\"status\":"); jb_i64(&b, has_diag ? (i64)diag[2] : 0);
    jb_str(&b, ",\"step\":"); jb_u64(&b, has_diag ? diag[3] : 0u);
    jb_str(&b, ",\"audit_rc\":"); jb_i64(&b, has_diag ? (i64)diag[4] : 0);
    jb_str(&b, ",\"attempts\":"); jb_u64(&b, has_diag ? diag[16] : 0u);
    jb_str(&b, ",\"audio_fail\":"); jb_u64(&b, has_diag ? diag[17] : 0u);
    jb_str(&b, ",\"retained\":"); jb_u64(&b, has_diag ? diag[18] : 0u);
    jb_str(&b, ",\"stage\":"); jb_u64(&b, has_diag ? diag[19] : 0u);
    jb_str(&b, ",\"seized\":"); jb_u64(&b, has_diag ? diag[20] : 0u);
    jb_str(&b, ",\"detached\":"); jb_u64(&b, has_diag ? diag[21] : 0u);
    jb_str(&b, ",\"pub_mask\":"); jb_u64(&b, has_diag ? diag[22] : 0u);
    jb_str(&b, ",\"recovery\":"); jb_u64(&b, has_diag ? diag[25] : 0u);
    jb_str(&b, ",\"prepare_polls\":"); jb_u64(&b, has_diag ? diag[31] : 0u);
    jb_str(&b, ",\"host_state\":"); jb_u64(&b, has_diag ? diag[32] : 0u);
    jb_str(&b, ",\"start_polls\":"); jb_u64(&b, has_diag ? diag[33] : 0u);
    jb_str(&b, ",\"finish_rc\":"); jb_i64(&b, has_diag ? (i64)diag[34] : 0);
    jb_str(&b, ",\"has_tx\":"); jb_u64(&b, (u64)has_tx);
    jb_str(&b, ",\"tx_us\":"); jb_u64(&b, has_tx ? tx[1] / 1000ULL : 0u);
    jb_str(&b, ",\"groups\":"); jb_u64(&b, has_tx ? tx[2] : 0u);
    jb_str(&b, ",\"core_err\":[");
    jb_i64(&b, has_tx ? (i64)tx[3] : 0); jb_str(&b, ",");
    jb_i64(&b, has_tx ? (i64)tx[4] : 0); jb_str(&b, ",");
    jb_i64(&b, has_tx ? (i64)tx[5] : 0); jb_str(&b, "]");
    jb_str(&b, ",\"tx_flags\":"); jb_u64(&b, has_tx ? tx[6] : 0u);
    jb_str(&b, ",\"timeout_recovered\":"); jb_u64(&b, has_tx ? tx[7] : 0u);
    jb_str(&b, ",\"recap_rc\":"); jb_i64(&b, has_tx ? (i64)tx[8] : 0);
    jb_str(&b, ",\"restore_st\":"); jb_u64(&b, has_tx ? tx[9] : 0u);
    jb_str(&b, ",\"preflight_rc\":"); jb_i64(&b, has_tx ? (i64)tx[10] : 0);
    jb_str(&b, ",\"tx_status\":"); jb_u64(&b, has_tx ? tx[11] : 0u);
    jb_str(&b, ",\"freeze_us\":"); jb_u64(&b, has_tx ? tx[12] / 1000ULL : 0u);
    jb_str(&b, ",\"stop_us\":"); jb_u64(&b, has_tx ? tx[13] / 1000ULL : 0u);
    jb_str(&b, ",\"timeout_retries\":"); jb_u64(&b, has_tx ? (tx[14] >> 32) : 0u);
    jb_str(&b, ",\"first_timeout_mask\":"); jb_u64(&b, has_tx ? tx[15] : 0u);
    jb_str(&b, "}");
    r->output_bytes = b.len;
    pb_strcopy(r->content_type, "application/json", sizeof(r->content_type));
    return 0;
}

static long csnd_quarantine_resource(struct pb_resource_request *r) {
    static const char p_pending[] = "/setting/csnd/.shutter-autoload-pending";
    static const char p_quarantine[] = "/setting/csnd/.shutter-autoload-quarantine";
    if (r->action == PB_RESOURCE_READ) {
        if (!r->output || r->output_cap < 256u) return -27;
        const u64 *diag = (const u64 *)(g_csnd_ctx_page + CSND_AUTOLOAD_DIAG_OFFSET);
        int has_diag = (__atomic_load_n(diag, __ATOMIC_ACQUIRE) == CSND_DIAG_MAGIC);
        struct pb_buf b;
        jb_init(&b, (char *)r->output, r->output_cap);
        jb_str(&b, "{\"pending\":"); jb_u64(&b, (u64)csnd_file_exists(p_pending));
        jb_str(&b, ",\"quarantine\":"); jb_u64(&b, (u64)csnd_file_exists(p_quarantine));
        jb_str(&b, ",\"has_diag\":"); jb_u64(&b, (u64)has_diag);
        jb_str(&b, ",\"status\":"); jb_i64(&b, has_diag ? (i64)diag[2] : 0);
        jb_str(&b, ",\"step\":"); jb_u64(&b, has_diag ? diag[3] : 0u);
        jb_str(&b, "}");
        r->output_bytes = b.len;
        pb_strcopy(r->content_type, "application/json", sizeof(r->content_type));
        return 0;
    }
    if (r->action == PB_RESOURCE_DELETE) {
        long rc1 = csnd_remove(p_pending);
        long rc2 = csnd_remove(p_quarantine);
        long dfd = pb_sc(SYS_OPENAT, AT_FDCWD, (long)"/setting/csnd", O_RDONLY | O_DIRECTORY | O_CLOEXEC, 0, 0, 0);
        if (dfd >= 0) {
            (void)pb_sc(SYS_FSYNC, dfd, 0, 0, 0, 0, 0);
            (void)pb_sc(SYS_CLOSE, dfd, 0, 0, 0, 0, 0);
        }
        return rc1 ? rc1 : rc2;
    }
    return -95;
}

static long csnd_syscall(long number, long a, long b, long c) {
    register long x0 __asm__("x0") = a;
    register long x1 __asm__("x1") = b;
    register long x2 __asm__("x2") = c;
    register long x3 __asm__("x3") = 0;
    register long x8 __asm__("x8") = number;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3), "r"(x8) : "memory", "cc");
    return x0;
}

static long csnd_prepare_nonce(u8 nonce[16]) {
    long fd = csnd_syscall(56, -100, (long)"/dev/urandom", 0x80000);
    if (fd < 0) return fd;
    u32 got = 0;
    long failure = 0;
    for (u32 tries = 0; got < 16u && tries < 32u; ++tries) {
        long rc = csnd_syscall(63, fd, (long)(nonce + got), 16u - got);
        if (rc == -4) continue;
        if (rc <= 0 || (u64)rc > 16u - got) { failure = rc < 0 ? rc : -5; break; }
        got += (u32)rc;
    }
    long closed = csnd_syscall(57, fd, 0, 0);
    if (failure) return failure;
    if (closed) return closed;
    u32 nonzero = 0;
    for (u32 i = 0; i < got; ++i) nonzero |= nonce[i];
    return got == 16u && nonzero ? 0 : -5;
}

static void csnd_checkpoint(const struct pb_host_api *host, u32 step) {
    if (!host->service_query) return;
    const struct pb_phase_checkpoint_service *service = host->service_query(PB_PHASE_CHECKPOINT_SERVICE, 1u);
    if (service && service->record) service->record(host, step);
}

__attribute__((visibility("default")))
long pb_app_entry(const struct pb_host_api *host, u32 op, u32 phase_idx, void *arg) {
    if (!host || host->abi_version != PB_ABI_VER || !host->app_state) return PB_ERR_FATAL;
    if (op == PB_OP_RESOURCE) {
        struct pb_resource_request *r=(void *)arg;
#ifdef PB_CSND_WAKE_REPORT
        if (r && r->version==PB_RESOURCE_ABI && r->name && pb_streq(r->name,"wake_status",32u))
            return wake_report_read(r);
#endif
        if (r && r->version == PB_RESOURCE_ABI && !r->slot && r->name &&
            pb_streq(r->name, "autoload_quarantine", 32u))
            return csnd_quarantine_resource(r);
        if (r && r->version == PB_RESOURCE_ABI && r->name &&
            pb_streq(r->name, "boot_diag", 32u))
            return csnd_boot_diag_resource(host, (const struct csnd_app_priv *)host->app_state, r);
        return csnd_resources(r);
    }
    struct csnd_app_priv *priv = (struct csnd_app_priv *)host->app_state;
    struct pb_phase_result *res = (struct pb_phase_result *)arg;

    if (op == PB_OP_PROBE) {
        if (!host->aux_data || host->aux_bytes < 128u || !host->app_bias) {
            if (res) res->detail = 0x43533031ULL; /* CS01 */
            return PB_ERR_FATAL;
        }
        return PB_OK;
    }

    if (op == PB_OP_STATUS) {
        struct pb_app_status *st = (struct pb_app_status *)arg;
        if (st) {
            st->running = priv->published_once ? 1u : 0u;
            st->hot_stop_ready = 0u;
            st->generation = priv->svc.generation;
            st->detail = priv->svc.diag_magic ? priv->svc.diag_magic : priv->svc.last_rc;
        }
        return PB_OK;
    }

    if (op == PB_OP_STOP) {
        return PB_ERR_NOTSUP; /* Native 10-slot menu/playback hooks stay pinned until reboot */
    }

    if (op == PB_OP_PHASE_RUN && phase_idx == 0u) {
        if (priv->published_once) {
            (void)host->service_register(CSND_RUNTIME_SERVICE, 1u, &priv->svc);
            if (res) res->detail = priv->svc.diag_magic;
            return PB_OK_ALREADY;
        }
        if (priv->retained_mapping) {
            if (res) res->detail = 0x43533136ULL; /* CS16: previous attempt retained mapping */
            return PB_ERR_UNCERTAIN;
        }

        csnd_checkpoint(host, 1001u);
        /* Prepare an isolated 4 KiB a1_boot_context page mirroring Stage-0 header */
        memset(g_csnd_ctx_page, 0, sizeof(g_csnd_ctx_page));
        struct csnd_boot_context *ctx = (struct csnd_boot_context *)g_csnd_ctx_page;
        if (host->boot_ctx) {
            memcpy(ctx, host->boot_ctx, sizeof(*ctx));
        }
        ctx->version = 1u;
        ctx->bias = host->app_bias;
        ctx->pid = host->pid;
        ctx->parent_state = 2u;
        ctx->worker_state = 5u;
        ctx->reserved[6] = 0u;
        ctx->reserved[7] = 0u;
        ctx->reserved[10] = 0u;

        long nonce_rc = csnd_prepare_nonce(g_csnd_ctx_page + CSND_SESSION_NONCE_OFFSET);
        if (nonce_rc) {
            if (res) res->detail = (u64)nonce_rc;
            return PB_ERR_FATAL;
        }
        csnd_checkpoint(host, 1002u);
        const struct pb_menu_hub_service *hub = host->service_query ?
            host->service_query("pb.menu_hub", PB_MENU_HUB_VERSION) : 0;
        if (!hub) {
            if (res) { res->detail = 0x43533137ULL; res->retry_hint_ms = 500u; }
            return PB_RETRY_TRANSIENT; /* Native model still constructing; no auxiliary entry yet. */
        }
        if (hub->version != PB_MENU_HUB_VERSION || !hub->register_text_client || !hub->unregister_text_client) {
            if (res) res->detail = 0x43533137ULL; /* CS17: shared native text dispatcher unavailable */
            return PB_ERR_FATAL;
        }
        u64 *handoff = (void *)(g_csnd_ctx_page + CSND_PB_HUB_OFFSET);
        handoff[0] = CSND_PB_HUB_MAGIC;
        handoff[1] = (u64)hub;
#ifdef PB_CSND_WAKE_REPORT
        __atomic_store_n((u64 *)(g_csnd_ctx_page+CSND_WAKE_REPORT_OFFSET),CSND_WAKE_REPORT_MAGIC,__ATOMIC_RELEASE);
#endif
        priv->diagnostic.version = 1u;
        priv->diagnostic.word_count = 38u;
        priv->diagnostic.boot_generation = host->boot_generation;
        priv->diagnostic.words = (const u64 *)(g_csnd_ctx_page + CSND_AUTOLOAD_DIAG_OFFSET);
        if (!host->service_register || host->service_register(PB_CSND_DIAGNOSTIC_SERVICE, 1u, &priv->diagnostic)) {
            if (res) res->detail = 0x43533138ULL; /* CS18: diagnostic registration refused before execution */
            return PB_ERR_FATAL;
        }

        struct pb_a1_loaded mod;
        memset(&mod, 0, sizeof(mod));
        const u8 *pin = pb_csnd_aux_digest_enabled ? pb_csnd_aux_digest : 0;
        long rc = host->load_a1(host->aux_data, host->aux_bytes, pin, &mod);
        if (rc != 0) {
            if (res) res->detail = (u64)rc;
            return PB_ERR_FATAL;
        }

        csnd_checkpoint(host, 1003u);
        typedef long (*csnd_coord_fn)(struct csnd_boot_context *);
        rc = ((csnd_coord_fn)mod.entry)(ctx);
        csnd_checkpoint(host, 1004u);

        u64 *diag = (u64 *)(g_csnd_ctx_page + CSND_AUTOLOAD_DIAG_OFFSET);
        int retained = (diag[0] == CSND_DIAG_MAGIC && diag[18] != 0ULL) ? 1 : 0;
        if (!retained) {
            long urc = host->unmap_a1(&mod);
            if (urc != 0) {
                priv->retained_mapping = mod.mapping;
                priv->retained_bytes = mod.bytes;
                if (res) res->detail = (u64)urc;
                return PB_ERR_UNCERTAIN;
            }
        } else {
            priv->retained_mapping = mod.mapping;
            priv->retained_bytes = mod.bytes;
        }

        priv->svc.last_rc = (u64)rc;
        priv->svc.diag_magic = diag[0];
        if (retained) {
            if (res) res->detail = diag[18];
            return PB_ERR_UNCERTAIN;
        }
        if (rc != 0) {
            if (res) res->detail = diag[0] == CSND_DIAG_MAGIC ? diag[2] : (u64)rc;
            if (rc == -11 || rc == -16 || rc == -110) {
                if (res) res->retry_hint_ms = 500u;
                return PB_RETRY_TRANSIENT;
            }
            return PB_ERR_FATAL;
        }

        priv->svc.generation = host->boot_generation ? host->boot_generation : 1ULL;
        priv->svc.slot_count = 10u;
        csnd_checkpoint(host, 1005u);
        priv->published_once = 1u;
        (void)host->service_register(CSND_RUNTIME_SERVICE, 1u, &priv->svc);
        if (res) res->detail = diag[0];
        return PB_OK;
    }

    return PB_ERR_FATAL;
}
