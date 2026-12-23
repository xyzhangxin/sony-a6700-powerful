/* PowerBox Custom LUT 3.3.2 Automatic Lever-Wake CP DMM Recovery.
 *
 * On Sony A6700 FW 2.00, turning the power switch OFF -> ON performs a WBI2
 * suspend/resume: AP RAM (PowerBox core, Creative Look menus, bindings, and
 * DMA bindings) stays resident while CP cold-boots and wipes 0x110000 plus
 * CP DMM Look Banks A/B (0x37B80000 / 0x37BC0000).
 *
 * This header adds a zero-flash-write, zero-appFw-hook detached pthread watcher
 * inside com.powerbox.looks (Phase 0) that:
 *   1. Serializes all CP DMA access with an atomic lock (g_looks_dma_lock).
 *   2. Detects wake via CLOCK_BOOTTIME - CLOCK_MONOTONIC divergence, Sony
 *      seq_ready (app_bias + 0x08d22a18) 0 -> 1 transitions, and a low-cadence
 *      idle safety-net check (every 3 s when seq_ready == 1 && movie_rec == 0).
 *   3. Probes CP 0x110000 non-destructively (wait=0 OSAL alloc; transient
 *      not-ready errors never latch g_dma_ctx.uncertain).
 *   4. When CP reports marker "PBDM0001" with zeroed bank state
 *      (cp_publish_seq == 0 && cp_active_bank_va == 0 && cp_bank_bytes == 0 &&
 *       cp_synced_seq == 0), atomically re-assembles & republishes PBLK0001 via
 *      looks_publish_dmm_now_locked(), then arms a one-shot GUI mode resync.
 *   5. Shuts down cleanly and synchronously via pipe2 + ppoll on PB_OP_STOP so
 *      hot-stop, hot-reload, and uninstall remain race-free.
 */
#ifndef PB_LOOKS_WAKE_H
#define PB_LOOKS_WAKE_H

#define LOOKS_SYS_PPOLL           73L
#define LOOKS_O_NONBLOCK          0x800L
#define LOOKS_POLLIN              1
#define LOOKS_CLOCK_MONOTONIC     1L
#define LOOKS_CLOCK_BOOTTIME      7L

#define LOOKS_SEQ_READY_RVA       0x08d22a18ULL
#define LOOKS_MOVIE_REC_RVA       0x08d271d8ULL
#define LOOKS_WAKE_TICK_MS        500u
#define LOOKS_WAKE_IDLE_TICKS     6u    /* 3 s idle safety-net probe cadence */
#define LOOKS_WAKE_BURST_BUDGET   40u   /* 20 s bounded retry window on wake */
#define LOOKS_WAKE_JUMP_NS        200000000ULL /* 200 ms boottime-monotonic shift */

struct looks_pollfd {
    int   fd;
    short events;
    short revents;
};

struct looks_timespec {
    long tv_sec;
    long tv_nsec;
};

struct looks_wake_state {
    const struct pb_host_api *host;
    u32 dma_lock;
    u32 stop_req;
    u32 running;
    u32 spawned;
    int pipe_rd;
    int pipe_wr;
    u32 probes;
    u32 resets_detected;
    u32 republishes;
    u32 errors;
    i64 last_rc;
    u32 boot_jumps;
    u32 seq_edges;
    u32 resync_armed;
    u32 resync_fired;
    u32 have_clock;
    u32 prev_seq_ready;
    u32 idle_ticks;
    u32 probe_budget;
    u64 prev_boot_delta;
};

static struct looks_wake_state g_looks_wake;

static void looks_dma_lock(void) {
    while (__atomic_exchange_n(&g_looks_wake.dma_lock, 1u, __ATOMIC_ACQUIRE)) {
        __asm__ volatile("yield" ::: "memory");
    }
}

static void looks_dma_unlock(void) {
    __atomic_store_n(&g_looks_wake.dma_lock, 0u, __ATOMIC_RELEASE);
}

static u64 looks_clock_ns(long clk_id) {
    struct looks_timespec ts;
    ts.tv_sec = 0;
    ts.tv_nsec = 0;
    if (pb_sc(SYS_CLOCK_GET, clk_id, (long)&ts, 0, 0, 0, 0) != 0) return 0u;
    if (ts.tv_sec < 0 || ts.tv_nsec < 0 || ts.tv_nsec >= 1000000000L) return 0u;
    return (u64)ts.tv_sec * 1000000000ULL + (u64)ts.tv_nsec;
}

static int looks_read_host_u8(const struct pb_host_api *host, u64 rva, u8 *out) {
    if (!host || !host->app_bias || !host->mem_read_safe || !out) return -22;
    return host->mem_read_safe(host->app_bias + rva, out, 1u) == 0 ? 0 : -5;
}

static int looks_read_host_u32(const struct pb_host_api *host, u64 rva, u32 *out) {
    if (!host || !host->app_bias || !host->mem_read_safe || !out) return -22;
    return host->mem_read_safe(host->app_bias + rva, out, 4u) == 0 ? 0 : -5;
}

/* Non-destructive CP 0x110000 snapshot probe.
 * Uses wait=0 OSAL message allocation and never latches g_dma_ctx.uncertain on
 * pre-send busy or CP-not-yet-awake DMA errors. Caller holds looks_dma_lock(). */
static long looks_cp_probe_state_locked(u8 snap[144]) {
    struct pb_a6700_cp_dma_ctx *ctx = &g_dma_ctx;
    if (!ctx->bound || ctx->uncertain || !snap) return -22;
    const struct pb_a6700_osal_api *o = &ctx->osal;
    const u32 alloc_sz = 160u; /* >= 144, 32B aligned */
    u32 queue = 0u;
    void *req = 0, *rep = 0;
    u32 handle = 0u;
    u64 bus = 0u;

    if (o->dynamic_id(0x2au, 0x3du, (uintptr_t)&queue) != 0 || !queue) {
        return -11; /* Transient OSAL queue exhaustion; nothing sent */
    }
    if (o->allocate_message(PB_A6700_DMM_LOCAL_SVC, &req, 0x28u, 0u /* non-blocking */) != 0 ||
        !req || o->message_size(req) != 0x28) {
        if (req && o->free_message(PB_A6700_DMM_LOCAL_SVC, req) != 0) ctx->uncertain = 1u;
        if (o->dynamic_id(0x4au, 0u, queue) != 0) ctx->uncertain = 1u;
        return -11;
    }

    u8 *b = (u8 *)req;
    for (u32 i = 0; i < 0x28u; ++i) b[i] = 0u;
    b[0] = 0x20u;
    b[4] = (u8)(PB_A6700_DMM_STAGING_UNIT & 0xFFu);
    b[5] = (u8)((PB_A6700_DMM_STAGING_UNIT >> 8) & 0xFFu);
    b[12] = 0x10u; b[13] = 0x27u; /* 10000 */
    b[20] = (u8)(alloc_sz & 0xFFu);
    b[21] = (u8)((alloc_sz >> 8) & 0xFFu);
    b[22] = 1u;
    o->set_reply_queue(req, queue);

    if (o->send_message(PB_A6700_DMM_LOCAL_SVC, req) != 0) {
        if (o->free_message(PB_A6700_DMM_LOCAL_SVC, req) != 0) ctx->uncertain = 1u;
        if (o->dynamic_id(0x4au, 0u, queue) != 0) ctx->uncertain = 1u;
        return -11;
    }
    req = 0;

    long rc = -11;
    if (o->receive_message(queue, &rep, 2000u) != 0 || !rep || o->message_size(rep) < 36) {
        ctx->uncertain = 1u;
        rc = -5;
    } else {
        const u8 *r = (const u8 *)rep;
        if (r[2] != 0u || r[3] != 0u) {
            /* Clean negative reply from local DMM allocator (transient busy) */
            rc = -11;
        } else {
            handle = pb_a6700_get32_le(r, 12u);
            bus = pb_a6700_get64_le(r, 24u);
            u32 cap = pb_a6700_get32_le(r, 32u);
            if (!handle || cap < alloc_sz || !pb_a6700_staging_bus_valid(bus, alloc_sz)) {
                ctx->uncertain = 1u;
                rc = -5;
            } else {
                rc = 0;
            }
        }
    }
    if (rep && o->free_message(queue, rep) != 0) { ctx->uncertain = 1u; rc = -5; }
    if (o->dynamic_id(0x4au, 0u, queue) != 0) { ctx->uncertain = 1u; rc = -5; }
    if (rc != 0) return rc;

    struct pb_a6700_dma_mapping m;
    if (ctx->plat.map_bus(ctx->pctx, bus, alloc_sz, 1, &m) != 0) {
        (void)pb_a6700_release_staging(ctx, handle);
        return -11;
    }
    for (size_t i = 0; i < 144u; ++i) m.data[i] = 0xA5u;
    ctx->plat.cache_sync(ctx->pctx, &m, 144u, 0);
    long trc = ctx->transfer(0 /* CP->AP */, (u64)PB_CP_DMM_STATE_VA, bus, 144u);
    if (trc != 0) {
        /* CP may still be booting during lever ON; release cleanly without latching uncertain */
        rc = -11;
    } else {
        ctx->plat.cache_sync(ctx->pctx, &m, 144u, 1);
        for (size_t i = 0; i < 144u; ++i) snap[i] = m.data[i];
        ctx->dma_reads += 1u;
        ctx->bytes_read += 144u;
        rc = 0;
    }
    if (ctx->plat.unmap_bus(ctx->pctx, &m) != 0) { ctx->uncertain = 1u; rc = -5; }
    if (pb_a6700_release_staging(ctx, handle) != 0) { ctx->uncertain = 1u; rc = -5; }
    return rc;
}

static int looks_cp_marker_ok(const u8 snap[144]) {
    static const u8 expected[8] = {'P','B','D','M','0','0','0','1'};
    return pb_memeq(snap + 0x80u, expected, 8u);
}

static int looks_cp_bank_is_reset(const u8 snap[144]) {
    return looks_cp_marker_ok(snap) &&
           looks_get32(snap, 0x00u) == 0u && /* cp_publish_seq */
           looks_get32(snap, 0x04u) == 0u && /* cp_active_bank_va */
           looks_get32(snap, 0x14u) == 0u && /* cp_bank_bytes */
           looks_get32(snap, 0x50u) == 0u;   /* cp_synced_seq */
}

static int looks_cp_bank_is_populated(const u8 snap[144]) {
    return looks_cp_marker_ok(snap) &&
           looks_get32(snap, 0x00u) != 0u &&
           looks_get32(snap, 0x04u) != 0u &&
           looks_get32(snap, 0x14u) != 0u;
}

/* Forward declaration: defined in pb_app_looks.c (wrapped with looks_dma_lock). */
static long looks_publish_dmm_now_locked(struct looks_app_priv *priv, u64 boot_gen, u32 preview_slot);

/* Execute one bounded wake-check tick. Exposed so offline ARM64 Unicorn tests
 * can drive the exact compiled machine code deterministically. */
__attribute__((used, noinline))
static long looks_wake_poll_once(int force_probe) {
    struct looks_wake_state *w = &g_looks_wake;
    if (__atomic_load_n(&w->stop_req, __ATOMIC_ACQUIRE)) return 0;
    const struct pb_host_api *host = w->host;
    struct looks_app_priv *priv = g_priv_ptr;
    if (!host || !priv) return 0;

    /* 1. Detect Linux suspend/resume via CLOCK_BOOTTIME - CLOCK_MONOTONIC jump */
    u64 mono = looks_clock_ns(LOOKS_CLOCK_MONOTONIC);
    u64 boot = looks_clock_ns(LOOKS_CLOCK_BOOTTIME);
    if (mono && boot && boot >= mono) {
        u64 delta = boot - mono;
        if (w->have_clock) {
            u64 diff = delta >= w->prev_boot_delta ? (delta - w->prev_boot_delta)
                                                   : (w->prev_boot_delta - delta);
            if (diff >= LOOKS_WAKE_JUMP_NS) {
                ++w->boot_jumps;
                w->probe_budget = LOOKS_WAKE_BURST_BUDGET;
            }
        }
        w->prev_boot_delta = delta;
        w->have_clock = 1u;
    }

    /* 2. Detect Sony sequence engine OFF -> ON (seq_ready: 0 -> 1) */
    u8 seq_ready = 1u;
    int have_seq = (looks_read_host_u8(host, LOOKS_SEQ_READY_RVA, &seq_ready) == 0);
    if (have_seq) {
        if (w->prev_seq_ready == 0u && seq_ready != 0u) {
            ++w->seq_edges;
            w->probe_budget = LOOKS_WAKE_BURST_BUDGET;
        }
        w->prev_seq_ready = seq_ready ? 1u : 0u;
    }

    if (force_probe && w->probe_budget == 0u) {
        w->probe_budget = 1u;
    }

    /* 3. Low-cadence idle safety-net probe (catches fast WBI2 resume even if
     *    boottime stayed linear and seq_ready toggled inside one 500 ms sleep). */
    if (w->probe_budget == 0u) {
        if (++w->idle_ticks >= LOOKS_WAKE_IDLE_TICKS) {
            w->idle_ticks = 0u;
            w->probe_budget = 1u;
        }
    } else {
        w->idle_ticks = 0u;
    }

    if (w->probe_budget == 0u) return 0;
    if (have_seq && !seq_ready) return 0; /* Powering off / not ready: never touch CP */

    u32 movie_rec = 0u;
    if (looks_read_host_u32(host, LOOKS_MOVIE_REC_RVA, &movie_rec) == 0 && movie_rec != 0u) {
        return 0; /* Recording movie: defer probe until idle */
    }

    looks_dma_lock();
    long rc = 0;
    if (!__atomic_load_n(&w->stop_req, __ATOMIC_ACQUIRE) &&
        priv->running && priv->dma_published && priv->loaded_count > 0u &&
        g_dma_ctx.bound && !g_dma_ctx.uncertain) {
        u8 snap[144];
        memset(snap, 0, sizeof(snap));
        ++w->probes;
        rc = looks_cp_probe_state_locked(snap);
        w->last_rc = rc;
        if (rc != 0) {
            ++w->errors;
            if (w->probe_budget > 0u) --w->probe_budget;
        } else if (looks_cp_bank_is_reset(snap)) {
            ++w->resets_detected;
            u32 prev_ov = looks_load_preview_slot_file();
            rc = looks_publish_dmm_now_locked(priv, host->boot_generation, prev_ov);
            w->last_rc = rc;
            if (rc == 0) {
                ++w->republishes;
                w->probe_budget = 0u;
                __atomic_store_n(&w->resync_armed, 1u, __ATOMIC_RELEASE);
            } else {
                ++w->errors;
                if (w->probe_budget > 0u) --w->probe_budget;
            }
        } else if (looks_cp_bank_is_populated(snap)) {
            /* CP LUT bank is intact */
            w->probe_budget = 0u;
        } else {
            /* CP marker not ready yet (still booting) -> retry */
            if (w->probe_budget > 0u) --w->probe_budget;
        }
    } else {
        w->probe_budget = 0u;
    }
    looks_dma_unlock();
    return rc;
}

static void *looks_wake_thread_main(void *arg) {
    (void)arg;
    struct looks_wake_state *w = &g_looks_wake;
    while (!__atomic_load_n(&w->stop_req, __ATOMIC_ACQUIRE)) {
        struct looks_pollfd pfd;
        pfd.fd = w->pipe_rd;
        pfd.events = LOOKS_POLLIN;
        pfd.revents = 0;
        struct looks_timespec ts;
        ts.tv_sec = 0;
        ts.tv_nsec = (long)LOOKS_WAKE_TICK_MS * 1000000L;
        if (pfd.fd >= 0) {
            (void)pb_sc(LOOKS_SYS_PPOLL, (long)&pfd, 1L, (long)&ts, 0L, 0L, 0L);
        } else {
            pb_sleep_ms(LOOKS_WAKE_TICK_MS);
        }
        if (__atomic_load_n(&w->stop_req, __ATOMIC_ACQUIRE)) break;
        (void)looks_wake_poll_once(0);
    }
    __atomic_store_n(&w->running, 0u, __ATOMIC_RELEASE);
    return 0;
}

/* Spawn detached pthread reusing verified A6700 2.00 libpthread guards
 * (identical to pb_loader_core.c::pb_spawn_detached_pthread). */
static long looks_spawn_detached_pthread(const struct pb_host_api *host, void *(*entry)(void *)) {
    static const u8 plt_g[16]    = {176,189,1,144,17,90,68,249,16,194,34,145,32,2,31,214};
    static const u8 self_g[16]   = {64,208,59,213,0,192,27,209,192,3,95,214,0,0,0,0};
    static const u8 create_g[16] = {253,123,177,169,253,3,0,145,247,99,3,169,248,3,2,170};
    static const u8 detach_g[16] = {2,208,64,185,162,3,248,55,253,123,190,169,225,3,0,170};
    if (!host || !host->app_bias || !host->mem_read_safe) return -22;
    u64 bias = host->app_bias;
    u8 rb[16];
    u64 target = 0;
    if (host->mem_read_safe(bias + 0x176cf70ULL, rb, 16u) != 0 || !pb_memeq(rb, plt_g, 16u)) return -3;
    if (host->mem_read_safe(bias + 0x4f208b0ULL, &target, 8u) != 0 || target < 0x8440ULL || target >= 0x8000000000ULL) return -5;
    u64 lib = target - 0x8440ULL;
    if (lib & 4095u) return -5;
    if (host->mem_read_safe(target, rb, 16u) != 0 || !pb_memeq(rb, self_g, 16u)) return -6;
    if (host->mem_read_safe(lib + 0x7320ULL, rb, 16u) != 0 || !pb_memeq(rb, create_g, 16u)) return -6;
    if (host->mem_read_safe(lib + 0x7fc0ULL, rb, 16u) != 0 || !pb_memeq(rb, detach_g, 16u)) return -6;
    typedef int (*create_fn)(u64 *, const void *, void *(*)(void *), void *);
    typedef int (*detach_fn)(u64);
    u64 tid = 0;
    if (((create_fn)(lib + 0x7320ULL))(&tid, 0, entry, 0) != 0) return -8;
    (void)((detach_fn)(lib + 0x7fc0ULL))(tid);
    return 0;
}

static void looks_wake_start(const struct pb_host_api *host, const struct looks_app_priv *priv) {
    struct looks_wake_state *w = &g_looks_wake;
    w->host = host;
    if (!priv || !priv->dma_published || !priv->loaded_count || !g_dma_ctx.bound) return;
    if (__atomic_load_n(&w->running, __ATOMIC_ACQUIRE)) return;

    __atomic_store_n(&w->stop_req, 0u, __ATOMIC_RELEASE);
    w->have_clock = 0u;
    w->prev_seq_ready = 1u;
    w->idle_ticks = 0u;
    w->probe_budget = 0u;
    w->pipe_rd = -1;
    w->pipe_wr = -1;

    int fds[2] = {-1, -1};
    if (pb_sc(SYS_PIPE2, (long)fds, O_CLOEXEC | LOOKS_O_NONBLOCK, 0, 0, 0, 0) == 0) {
        w->pipe_rd = fds[0];
        w->pipe_wr = fds[1];
    }

    __atomic_store_n(&w->running, 1u, __ATOMIC_RELEASE);
    long rc = looks_spawn_detached_pthread(host, looks_wake_thread_main);
    if (rc != 0) {
        __atomic_store_n(&w->running, 0u, __ATOMIC_RELEASE);
        if (w->pipe_rd >= 0) { (void)pb_sc(SYS_CLOSE, w->pipe_rd, 0, 0, 0, 0, 0); w->pipe_rd = -1; }
        if (w->pipe_wr >= 0) { (void)pb_sc(SYS_CLOSE, w->pipe_wr, 0, 0, 0, 0, 0); w->pipe_wr = -1; }
        return;
    }
    w->spawned = 1u;
}

static int looks_wake_stop(void) {
    struct looks_wake_state *w = &g_looks_wake;
    __atomic_store_n(&w->stop_req, 1u, __ATOMIC_RELEASE);
    __atomic_store_n(&w->resync_armed, 0u, __ATOMIC_RELEASE);
    if (w->pipe_wr >= 0) {
        u8 b = 1u;
        (void)pb_sc(SYS_WRITE, w->pipe_wr, (long)&b, 1L, 0, 0, 0);
    }
    for (u32 i = 0; i < 350u && __atomic_load_n(&w->running, __ATOMIC_ACQUIRE); ++i) {
        pb_sleep_ms(10u);
    }
    if (__atomic_load_n(&w->running, __ATOMIC_ACQUIRE)) {
        return -16; /* Thread did not exit in time; refuse unmap */
    }
    if (w->spawned) {
        pb_sleep_ms(20u);
        w->spawned = 0u;
    }
    if (w->pipe_rd >= 0) { (void)pb_sc(SYS_CLOSE, w->pipe_rd, 0, 0, 0, 0, 0); w->pipe_rd = -1; }
    if (w->pipe_wr >= 0) { (void)pb_sc(SYS_CLOSE, w->pipe_wr, 0, 0, 0, 0, 0); w->pipe_wr = -1; }
    return 0;
}

static void looks_wake_append_telemetry(struct pb_buf *j) {
    const struct looks_wake_state *w = &g_looks_wake;
    jb_str(j, ",\"wake_running\":");     jb_u64(j, __atomic_load_n(&w->running, __ATOMIC_ACQUIRE));
    jb_str(j, ",\"wake_probes\":");      jb_u64(j, w->probes);
    jb_str(j, ",\"wake_resets\":");      jb_u64(j, w->resets_detected);
    jb_str(j, ",\"wake_republishes\":"); jb_u64(j, w->republishes);
    jb_str(j, ",\"wake_errors\":");      jb_u64(j, w->errors);
    jb_str(j, ",\"wake_last_rc\":");     jb_i64(j, w->last_rc);
    jb_str(j, ",\"wake_boot_jumps\":");  jb_u64(j, w->boot_jumps);
    jb_str(j, ",\"wake_seq_edges\":");   jb_u64(j, w->seq_edges);
    jb_str(j, ",\"wake_resyncs\":");     jb_u64(j, __atomic_load_n(&w->resync_fired, __ATOMIC_ACQUIRE));
}

#endif /* PB_LOOKS_WAKE_H */
