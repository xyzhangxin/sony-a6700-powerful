/* Hardware-Aligned A6700 2.00 AP->CP DMM DMA Transport for Custom Creative Looks.
 *
 * Implements pb_cp_dmm_ops (write_cp / read_cp) using the EXACT hardware-verified
 * Sony A6700 2.00 AP<->CP DMA contract proven by Custom Shutter Sound 1.0.7:
 *   - libosal.so  (0x75b8 / 0x67b0 / 0x7e20 / 0x5e60 / 0x6468 / 0x7e08 / 0x6970)
 *   - libGetLog.so (0x51e8 allocate / 0x50b8 transfer(dir, src, dst, bytes))
 *   - Local AP staging unit 0x1a3 via service 0x61003c (0x400000000..0x500000000)
 *   - /dev/stream mmap + AArch64 dc cvac / dc civac + dsb sy; isb
 *   - Direction 1 = AP->CP DMA, Direction 0 = CP->AP DMA with complementary-sentinel readback
 *   - Strict isolation from Shutter Sound's 33-bank pool [0x36900000, 0x37B6F000) & 0x10E000.
 */
#ifndef PB_A6700_CP_DMM_DMA_H
#define PB_A6700_CP_DMM_DMA_H

#include "pb_cp_dmm.h"

/* Hardware-verified A6700 2.00 library function offsets */
#define PB_A6700_OSAL_DYNAMIC_ID    0x75b8u
#define PB_A6700_OSAL_VALLOC        0x67b0u
#define PB_A6700_OSAL_SET_SOURCE    0x7e20u
#define PB_A6700_OSAL_SEND          0x5e60u
#define PB_A6700_OSAL_RECEIVE       0x6468u
#define PB_A6700_OSAL_SIZE          0x7e08u
#define PB_A6700_OSAL_FREE          0x6970u
#define PB_A6700_GETLOG_ALLOCATE    0x51e8u
#define PB_A6700_GETLOG_TRANSFER    0x50b8u

#define PB_A6700_DMM_LOCAL_SVC      0x0061003cu
#define PB_A6700_DMM_STAGING_UNIT   0x01a3u
#define PB_A6700_STAGING_BUS_START  0x400000000ULL
#define PB_A6700_STAGING_BUS_END    0x500000000ULL
#define PB_A6700_DMA_CHUNK_BYTES    16384u /* 16 KiB <= 49568 B proven staging max */

/* Allowed CP target windows for Custom Creative Looks (strictly disjoint from Shutter Sound) */
#define PB_CLOOK_CP_DMM_CTRL_VA     0x37B7F000u /* Optional 4 KiB DMM-resident control mirror */
#define PB_CLOOK_CP_DMM_CTRL_SIZE   0x00001000u
#define PB_CLOOK_SHUTTER_PIN_VA     0x0010E000u
#define PB_CLOOK_SHUTTER_PIN_SIZE   0x00001000u

struct pb_a6700_osal_api {
    int  (*dynamic_id)(uint32_t op, uint32_t kind, uintptr_t arg);
    int  (*allocate_message)(uint32_t dst, void **msg, uint32_t bytes, uint32_t wait);
    void (*set_reply_queue)(void *msg, uint32_t queue);
    int  (*send_message)(uint32_t dst, void *msg);
    int  (*receive_message)(uint32_t queue, void **msg, uint32_t timeout_ms);
    int  (*message_size)(const void *msg);
    int  (*free_message)(uint32_t queue, void *msg);
};

struct pb_a6700_dma_mapping {
    uintptr_t base;
    size_t    extent;
    volatile uint8_t *data;
    int       fd;
};

struct pb_a6700_dma_platform_ops {
    int  (*map_bus)(void *pctx, uint64_t bus, size_t bytes, int writable, struct pb_a6700_dma_mapping *m);
    int  (*unmap_bus)(void *pctx, const struct pb_a6700_dma_mapping *m);
    void (*cache_sync)(void *pctx, const struct pb_a6700_dma_mapping *m, size_t bytes, int invalidate);
};

struct pb_a6700_cp_dma_ctx {
    struct pb_a6700_osal_api osal;
    long (*transfer)(int direction, uint64_t src, uint64_t dst, uint32_t bytes);
    struct pb_a6700_dma_platform_ops plat;
    void    *pctx;
    uint32_t bound;
    uint32_t uncertain;
    uint16_t release_seq;
    uint16_t reserved;
    uint64_t bytes_written;
    uint64_t bytes_read;
    uint32_t dma_writes;
    uint32_t dma_reads;
};

static inline int pb_a6700_span_overlaps(uint64_t a_start, uint64_t a_len,
                                         uint64_t b_start, uint64_t b_len) {
    if (!a_len || !b_len) return 0;
    if (a_start > UINT64_MAX - a_len || b_start > UINT64_MAX - b_len) return 1;
    return (a_start < b_start + b_len) && (b_start < a_start + a_len);
}

static inline int pb_a6700_span_inside(uint64_t addr, uint64_t len,
                                       uint64_t win_start, uint64_t win_len) {
    if (!len || addr > UINT64_MAX - len) return 0;
    return addr >= win_start && (addr + len) <= (win_start + win_len);
}

/* Strict whitelist for Custom Creative Look CP DMA writes:
 *   - Bank A [0x37B80000, 0x37BC0000)
 *   - Bank B [0x37BC0000, 0x37C00000)
 *   - DMM Control [0x37B7F000, 0x37B80000)
 *   - CP Router State [0x110000, 0x111000)
 * Strictly rejects Shutter Sound 33-bank ring [0x36900000, 0x37B6F000) and 0x10E000. */
static inline int pb_a6700_cp_write_allowed(uint32_t cp_va, size_t len) {
    if (!len || (cp_va & 3u) || (len & 3u)) return 0;
    if (pb_a6700_span_overlaps(cp_va, len, PB_CP_DMM_POOL_BASE,
                               PB_CP_DMM_CSND_RESERVED_END - PB_CP_DMM_POOL_BASE)) return 0;
    if (pb_a6700_span_overlaps(cp_va, len, PB_CLOOK_SHUTTER_PIN_VA, PB_CLOOK_SHUTTER_PIN_SIZE)) return 0;
    if (pb_a6700_span_inside(cp_va, len, PB_CP_DMM_LOOK_BANK_A, PB_CP_DMM_LOOK_BANK_BYTES)) return 1;
    if (pb_a6700_span_inside(cp_va, len, PB_CP_DMM_LOOK_BANK_B, PB_CP_DMM_LOOK_BANK_BYTES)) return 1;
    if (pb_a6700_span_inside(cp_va, len, PB_CLOOK_CP_DMM_CTRL_VA, PB_CLOOK_CP_DMM_CTRL_SIZE)) return 1;
    if (pb_a6700_span_inside(cp_va, len, PB_CP_DMM_STATE_VA, 0x1000u)) return 1;
    return 0;
}

static inline int pb_a6700_staging_bus_valid(uint64_t bus, size_t bytes) {
    return bytes != 0u &&
           bus >= PB_A6700_STAGING_BUS_START &&
           bus < PB_A6700_STAGING_BUS_END &&
           bytes <= PB_A6700_STAGING_BUS_END - bus;
}

static inline uint32_t pb_a6700_get32_le(const uint8_t *p, size_t off) {
    return (uint32_t)p[off] | ((uint32_t)p[off + 1u] << 8) |
           ((uint32_t)p[off + 2u] << 16) | ((uint32_t)p[off + 3u] << 24);
}

static inline uint64_t pb_a6700_get64_le(const uint8_t *p, size_t off) {
    return (uint64_t)pb_a6700_get32_le(p, off) |
           ((uint64_t)pb_a6700_get32_le(p, off + 4u) << 32);
}

static inline long pb_a6700_dma_sc6(long nr, long a0, long a1, long a2, long a3, long a4, long a5) {
    register long x8 __asm__("x8") = nr;
    register long x0 __asm__("x0") = a0;
    register long x1 __asm__("x1") = a1;
    register long x2 __asm__("x2") = a2;
    register long x3 __asm__("x3") = a3;
    register long x4 __asm__("x4") = a4;
    register long x5 __asm__("x5") = a5;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5) : "memory", "cc");
    return x0;
}

static inline int pb_a6700_default_map_bus(void *pctx, uint64_t bus, size_t bytes,
                                           int writable, struct pb_a6700_dma_mapping *m) {
    (void)pctx;
    size_t delta = (size_t)(bus & 4095u);
    m->extent = (delta + bytes + 4095u) & ~(size_t)4095u;
    long fd = pb_a6700_dma_sc6(56, -100, (long)"/dev/stream", 0x80000L | (writable ? 2L : 0L), 0, 0, 0);
    if (fd < 0) return -1;
    long base = pb_a6700_dma_sc6(222, 0, (long)m->extent, writable ? 3L : 1L, 1L, fd, (long)(bus - delta));
    if (!base || (uint64_t)base >= (uint64_t)-4095L) {
        if (!base) (void)pb_a6700_dma_sc6(215, 0, (long)m->extent, 0, 0, 0, 0);
        (void)pb_a6700_dma_sc6(57, fd, 0, 0, 0, 0, 0);
        return -1;
    }
    m->fd = (int)fd;
    m->base = (uintptr_t)base;
    m->data = (volatile uint8_t *)(m->base + delta);
    return 0;
}

static inline int pb_a6700_default_unmap_bus(void *pctx, const struct pb_a6700_dma_mapping *m) {
    (void)pctx;
    long u = pb_a6700_dma_sc6(215, (long)m->base, (long)m->extent, 0, 0, 0, 0);
    long c = pb_a6700_dma_sc6(57, (long)m->fd, 0, 0, 0, 0, 0);
    return (u || c) ? -1 : 0;
}

static inline void pb_a6700_default_cache_sync(void *pctx, const struct pb_a6700_dma_mapping *m,
                                               size_t bytes, int invalidate) {
    (void)pctx;
    uint64_t ctr = 0;
    __asm__ volatile("mrs %0, ctr_el0" : "=r"(ctr));
    uintptr_t line = (uintptr_t)4u << ((ctr >> 16) & 15u);
    if (line < 16u) line = 64u;
    uintptr_t pos = (uintptr_t)m->data;
    for (uintptr_t p = pos & ~(line - 1u); p < pos + bytes; p += line) {
        if (invalidate) __asm__ volatile("dc civac, %0" :: "r"(p) : "memory");
        else __asm__ volatile("dc cvac, %0" :: "r"(p) : "memory");
    }
    __asm__ volatile("dsb sy\nisb" ::: "memory");
}

/* Bind A6700 2.00 libosal + libGetLog base addresses (caller validates mapped images first). */
static inline long pb_a6700_cp_dma_init(struct pb_a6700_cp_dma_ctx *ctx,
                                        uintptr_t osal_base, uintptr_t getlog_base,
                                        const struct pb_a6700_dma_platform_ops *plat_override,
                                        void *pctx) {
    if (!ctx || !osal_base || !getlog_base) return -22;
    uint8_t *raw = (uint8_t *)ctx;
    for (size_t i = 0; i < sizeof(*ctx); ++i) raw[i] = 0u;

    ctx->osal.dynamic_id       = (int  (*)(uint32_t, uint32_t, uintptr_t))(osal_base + PB_A6700_OSAL_DYNAMIC_ID);
    ctx->osal.allocate_message = (int  (*)(uint32_t, void **, uint32_t, uint32_t))(osal_base + PB_A6700_OSAL_VALLOC);
    ctx->osal.set_reply_queue  = (void (*)(void *, uint32_t))(osal_base + PB_A6700_OSAL_SET_SOURCE);
    ctx->osal.send_message     = (int  (*)(uint32_t, void *))(osal_base + PB_A6700_OSAL_SEND);
    ctx->osal.receive_message  = (int  (*)(uint32_t, void **, uint32_t))(osal_base + PB_A6700_OSAL_RECEIVE);
    ctx->osal.message_size     = (int  (*)(const void *))(osal_base + PB_A6700_OSAL_SIZE);
    ctx->osal.free_message     = (int  (*)(uint32_t, void *))(osal_base + PB_A6700_OSAL_FREE);
    ctx->transfer              = (long (*)(int, uint64_t, uint64_t, uint32_t))(getlog_base + PB_A6700_GETLOG_TRANSFER);

    if (plat_override) {
        ctx->plat = *plat_override;
    } else {
        ctx->plat.map_bus    = pb_a6700_default_map_bus;
        ctx->plat.unmap_bus  = pb_a6700_default_unmap_bus;
        ctx->plat.cache_sync = pb_a6700_default_cache_sync;
    }
    ctx->pctx = pctx;
    ctx->bound = 1u;
    return 0;
}

static inline long pb_a6700_alloc_staging(struct pb_a6700_cp_dma_ctx *ctx, uint32_t bytes,
                                          uint32_t *out_handle, uint64_t *out_bus) {
    if (!ctx || !ctx->bound || ctx->uncertain || !bytes || bytes > PB_A6700_DMA_CHUNK_BYTES) return -22;
    const struct pb_a6700_osal_api *o = &ctx->osal;
    uint32_t queue = 0u;
    void *req = 0, *rep = 0;
    long rc = -5;

    if (o->dynamic_id(0x2au, 0x3du, (uintptr_t)&queue) != 0 || !queue) {
        ctx->uncertain = 1u;
        return -5;
    }
    if (o->allocate_message(PB_A6700_DMM_LOCAL_SVC, &req, 0x28u, 1u) != 0 || !req ||
        o->message_size(req) != 0x28) {
        ctx->uncertain = 1u;
        goto cleanup;
    }
    uint8_t *b = (uint8_t *)req;
    for (uint32_t i = 0; i < 0x28u; ++i) b[i] = 0u;
    b[0] = 0x20u;
    b[4] = (uint8_t)(PB_A6700_DMM_STAGING_UNIT & 0xFFu);
    b[5] = (uint8_t)((PB_A6700_DMM_STAGING_UNIT >> 8) & 0xFFu);
    b[12] = 0x10u; b[13] = 0x27u; /* 10000 */
    b[20] = (uint8_t)(bytes & 0xFFu);
    b[21] = (uint8_t)((bytes >> 8) & 0xFFu);
    b[22] = 1u;
    o->set_reply_queue(req, queue);
    if (o->send_message(PB_A6700_DMM_LOCAL_SVC, req) != 0) {
        ctx->uncertain = 1u;
        goto cleanup;
    }
    req = 0;
    if (o->receive_message(queue, &rep, 10000u) != 0 || !rep || o->message_size(rep) < 36) {
        ctx->uncertain = 1u;
        goto cleanup;
    }
    const uint8_t *r = (const uint8_t *)rep;
    if (r[2] != 0u || r[3] != 0u) {
        ctx->uncertain = 1u;
        goto cleanup;
    }
    uint32_t handle = pb_a6700_get32_le(r, 12u);
    uint64_t bus    = pb_a6700_get64_le(r, 24u);
    uint32_t cap    = pb_a6700_get32_le(r, 32u);
    if (!handle || cap < bytes || !pb_a6700_staging_bus_valid(bus, bytes)) {
        ctx->uncertain = 1u;
        goto cleanup;
    }
    *out_handle = handle;
    *out_bus = bus;
    rc = 0;

cleanup:
    if (req && o->free_message(PB_A6700_DMM_LOCAL_SVC, req) != 0) ctx->uncertain = 1u;
    if (rep && o->free_message(queue, rep) != 0) ctx->uncertain = 1u;
    if (o->dynamic_id(0x4au, 0u, queue) != 0) ctx->uncertain = 1u;
    return rc;
}

static inline long pb_a6700_release_staging(struct pb_a6700_cp_dma_ctx *ctx, uint32_t handle) {
    if (!ctx || !ctx->bound || !handle) return -22;
    const struct pb_a6700_osal_api *o = &ctx->osal;
    uint32_t queue = 0u;
    void *req = 0, *rep = 0;
    long rc = -5;
    uint16_t seq = ++ctx->release_seq;

    if (o->dynamic_id(0x2au, 0x3du, (uintptr_t)&queue) != 0 || !queue) {
        ctx->uncertain = 1u;
        return -5;
    }
    if (o->allocate_message(PB_A6700_DMM_LOCAL_SVC, &req, 0x28u, 1u) != 0 || !req ||
        o->message_size(req) != 0x28) {
        ctx->uncertain = 1u;
        goto cleanup;
    }
    uint8_t *b = (uint8_t *)req;
    for (uint32_t i = 0; i < 0x28u; ++i) b[i] = 0u;
    b[0] = 0x23u;
    b[8]  = (uint8_t)(handle & 0xFFu);
    b[9]  = (uint8_t)((handle >> 8) & 0xFFu);
    b[10] = (uint8_t)((handle >> 16) & 0xFFu);
    b[11] = (uint8_t)((handle >> 24) & 0xFFu);
    b[0x14] = (uint8_t)(seq & 0xFFu);
    b[0x15] = (uint8_t)((seq >> 8) & 0xFFu);
    b[0x16] = 2u;
    o->set_reply_queue(req, queue);
    if (o->send_message(PB_A6700_DMM_LOCAL_SVC, req) != 0) {
        ctx->uncertain = 1u;
        goto cleanup;
    }
    req = 0;
    if (o->receive_message(queue, &rep, 10000u) != 0 || !rep || o->message_size(rep) < 16) {
        ctx->uncertain = 1u;
        goto cleanup;
    }
    const uint8_t *r = (const uint8_t *)rep;
    if (r[0] != 0x23u || r[1] != 0x80u || r[2] != 0u || r[3] != 0u ||
        (uint16_t)(r[6] | ((uint16_t)r[7] << 8)) != seq ||
        pb_a6700_get32_le(r, 12u) != handle) {
        ctx->uncertain = 1u;
        goto cleanup;
    }
    rc = 0;

cleanup:
    if (req && o->free_message(PB_A6700_DMM_LOCAL_SVC, req) != 0) ctx->uncertain = 1u;
    if (rep && o->free_message(queue, rep) != 0) ctx->uncertain = 1u;
    if (o->dynamic_id(0x4au, 0u, queue) != 0) ctx->uncertain = 1u;
    return rc;
}

/* pb_cp_dmm_ops.write_cp callback: chunked AP->CP DMA via local staging unit 0x1a3 */
static inline long pb_a6700_cp_dma_write(void *vctx, uint32_t cp_va, const void *src, size_t len) {
    struct pb_a6700_cp_dma_ctx *ctx = (struct pb_a6700_cp_dma_ctx *)vctx;
    if (!ctx || !ctx->bound || ctx->uncertain || !src || !len) return -22;
    if (!pb_a6700_cp_write_allowed(cp_va, len)) return -16; /* EBUSY / guard violation */

    uint32_t alloc_sz = len < PB_A6700_DMA_CHUNK_BYTES ? (uint32_t)len : PB_A6700_DMA_CHUNK_BYTES;
    if (alloc_sz < 32u) alloc_sz = 32u;
    alloc_sz = (alloc_sz + 31u) & ~31u;

    uint32_t handle = 0u;
    uint64_t bus = 0u;
    long rc = pb_a6700_alloc_staging(ctx, alloc_sz, &handle, &bus);
    if (rc != 0) return rc;

    struct pb_a6700_dma_mapping m;
    if (ctx->plat.map_bus(ctx->pctx, bus, alloc_sz, 1, &m) != 0) {
        (void)pb_a6700_release_staging(ctx, handle);
        return -5;
    }

    const uint8_t *in = (const uint8_t *)src;
    size_t off = 0u;
    while (off < len) {
        size_t chunk = len - off;
        if (chunk > alloc_sz) chunk = alloc_sz;
        for (size_t i = 0; i < chunk; ++i) m.data[i] = in[off + i];
        ctx->plat.cache_sync(ctx->pctx, &m, chunk, 0);
        long trc = ctx->transfer(1 /* AP->CP */, bus, (uint64_t)(cp_va + (uint32_t)off), (uint32_t)chunk);
        if (trc != 0) {
            ctx->uncertain = 1u;
            rc = -5;
            break;
        }
        ctx->dma_writes += 1u;
        ctx->bytes_written += chunk;
        off += chunk;
    }

    if (ctx->plat.unmap_bus(ctx->pctx, &m) != 0) {
        ctx->uncertain = 1u;
        rc = -5;
    }
    if (pb_a6700_release_staging(ctx, handle) != 0) {
        ctx->uncertain = 1u;
        rc = -5;
    }
    return rc;
}

/* pb_cp_dmm_ops.read_cp callback: chunked CP->AP DMA with complementary-sentinel guard */
static inline long pb_a6700_cp_dma_read(void *vctx, uint32_t cp_va, void *dst, size_t len) {
    struct pb_a6700_cp_dma_ctx *ctx = (struct pb_a6700_cp_dma_ctx *)vctx;
    if (!ctx || !ctx->bound || ctx->uncertain || !dst || !len) return -22;
    if ((cp_va & 3u) || (len & 3u)) return -22;

    uint32_t alloc_sz = len < PB_A6700_DMA_CHUNK_BYTES ? (uint32_t)len : PB_A6700_DMA_CHUNK_BYTES;
    if (alloc_sz < 32u) alloc_sz = 32u;
    alloc_sz = (alloc_sz + 31u) & ~31u;

    uint32_t handle = 0u;
    uint64_t bus = 0u;
    long rc = pb_a6700_alloc_staging(ctx, alloc_sz, &handle, &bus);
    if (rc != 0) return rc;

    struct pb_a6700_dma_mapping m;
    if (ctx->plat.map_bus(ctx->pctx, bus, alloc_sz, 1, &m) != 0) {
        (void)pb_a6700_release_staging(ctx, handle);
        return -5;
    }

    uint8_t *out = (uint8_t *)dst;
    size_t off = 0u;
    while (off < len) {
        size_t chunk = len - off;
        if (chunk > alloc_sz) chunk = alloc_sz;
        /* Poison staging with 0xA5 before DMA so stale staging data cannot spoof a pass */
        for (size_t i = 0; i < chunk; ++i) m.data[i] = 0xA5u;
        ctx->plat.cache_sync(ctx->pctx, &m, chunk, 0);
        long trc = ctx->transfer(0 /* CP->AP */, (uint64_t)(cp_va + (uint32_t)off), bus, (uint32_t)chunk);
        if (trc != 0) {
            ctx->uncertain = 1u;
            rc = -5;
            break;
        }
        ctx->plat.cache_sync(ctx->pctx, &m, chunk, 1);
        int saw_sentinel = 0;
        for (size_t i = 0; i < chunk; ++i) {
            out[off + i] = m.data[i];
            if (out[off + i] == 0xA5u) saw_sentinel = 1;
        }
        if (saw_sentinel) {
            /* Complementary 0x5A re-read to prove every 0xA5 byte genuinely came from CP */
            for (size_t i = 0; i < chunk; ++i) m.data[i] = 0x5Au;
            ctx->plat.cache_sync(ctx->pctx, &m, chunk, 0);
            trc = ctx->transfer(0, (uint64_t)(cp_va + (uint32_t)off), bus, (uint32_t)chunk);
            if (trc != 0) {
                ctx->uncertain = 1u;
                rc = -5;
                break;
            }
            ctx->plat.cache_sync(ctx->pctx, &m, chunk, 1);
            int mismatch = 0;
            for (size_t i = 0; i < chunk; ++i) {
                if (out[off + i] != m.data[i]) mismatch = 1;
            }
            if (mismatch) {
                ctx->uncertain = 1u;
                rc = -5;
                break;
            }
        }
        ctx->dma_reads += 1u;
        ctx->bytes_read += chunk;
        off += chunk;
    }

    if (ctx->plat.unmap_bus(ctx->pctx, &m) != 0) {
        ctx->uncertain = 1u;
        rc = -5;
    }
    if (pb_a6700_release_staging(ctx, handle) != 0) {
        ctx->uncertain = 1u;
        rc = -5;
    }
    return rc;
}

/* Live CP->AP DMA snapshot reader for changing CP telemetry counters (does not fail on counter increment). */
static inline long pb_a6700_cp_dma_read_live(struct pb_a6700_cp_dma_ctx *ctx, uint32_t cp_va,
                                             void *dst, size_t len) {
    if (!ctx || !ctx->bound || ctx->uncertain || !dst || !len || len > PB_A6700_DMA_CHUNK_BYTES) return -22;
    if ((cp_va & 3u) || (len & 3u)) return -22;
    uint32_t alloc_sz = (len < 32u) ? 32u : (((uint32_t)len + 31u) & ~31u);
    uint32_t handle = 0u;
    uint64_t bus = 0u;
    long rc = pb_a6700_alloc_staging(ctx, alloc_sz, &handle, &bus);
    if (rc != 0) return rc;
    struct pb_a6700_dma_mapping m;
    if (ctx->plat.map_bus(ctx->pctx, bus, alloc_sz, 1, &m) != 0) {
        (void)pb_a6700_release_staging(ctx, handle);
        return -5;
    }
    for (size_t i = 0; i < len; ++i) m.data[i] = 0xA5u;
    ctx->plat.cache_sync(ctx->pctx, &m, len, 0);
    long trc = ctx->transfer(0 /* CP->AP */, (uint64_t)cp_va, bus, (uint32_t)len);
    if (trc != 0) {
        ctx->uncertain = 1u;
        rc = -5;
    } else {
        ctx->plat.cache_sync(ctx->pctx, &m, len, 1);
        uint8_t *out = (uint8_t *)dst;
        for (size_t i = 0; i < len; ++i) out[i] = m.data[i];
        ctx->dma_reads += 1u;
        ctx->bytes_read += len;
    }
    if (ctx->plat.unmap_bus(ctx->pctx, &m) != 0) { ctx->uncertain = 1u; rc = -5; }
    if (pb_a6700_release_staging(ctx, handle) != 0) { ctx->uncertain = 1u; rc = -5; }
    return rc;
}

static inline struct pb_cp_dmm_transport pb_a6700_cp_dma_transport(struct pb_a6700_cp_dma_ctx *ctx) {
    struct pb_cp_dmm_transport xfer;
    xfer.ctx = ctx;
    xfer.write_cp = pb_a6700_cp_dma_write;
    xfer.read_cp = pb_a6700_cp_dma_read;
    return xfer;
}

#endif /* PB_A6700_CP_DMM_DMA_H */
