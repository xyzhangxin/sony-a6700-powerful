/* PowerBox Native PIC App: 10-Slot Independent Custom Creative Looks (com.powerbox.looks).
 *
 * Aligned with PowerBox 1.0.8 + FL23 1.6.5 + Custom Shutter Sound 1.0.7:
 *   - Decoupled PB_OP_RESOURCE handler (DESCRIBE/LIST/READ/WRITE/DELETE/CLEANUP) via
 *     pb_looks_assets.h + live named resources ("preview_slot", "cp_telemetry").
 *   - Emits pb.phase.checkpoint steps (2001..2007) for crash-safe boot observability.
 *   - Discovers and validates /setting/pb/assets/com.powerbox.looks/slot01..10.pblook
 *     via pb_look_validate() (CRC-32, s7 grid, 129x u32 Gamma monotonicity, ILCE-6700/2.00).
 *   - Registers active independent slots 19..28 (CP modes 240..249) on PowerBox's shared
 *     "pb.clook.registry" v1 bus without touching stock Custom 1..6 (10..15) or FL23 (17..18).
 *   - On real A6700 2.00 hardware (/proc/self/maps discovers /usr/lib/libosal_uipc.so and
 *     /usr/lib/libGetLog.so), assembles the axis-major PBLK0001 CP DMM bank, publishes it
 *     to CP DMM Bank A/B (0x37B80000 / 0x37BC0000) via hardware-aligned AP->CP DMA with
 *     independent readback, and commits cache-line-isolated state @ 0x110000.
 *   - Gracefully skips CP DMA in offline Unicorn environments where Sony libs are absent.
 */
#define PB_LOOK_CATALOG_READER 1
#include "pb_app.h"
#include "pb_menu_hub.h"
#include "pb_look_format.h"
#include "pb_cp_dmm.h"
#include "pb_a6700_cp_dmm_dma.h"
#include "pb_clook_registry.h"
#include "pb_clook_ap_publisher.h"

__attribute__((visibility("hidden")))
void *memset(void *dst, int v, unsigned long n) {
    volatile u8 *d = (volatile u8 *)dst;
    for (unsigned long i = 0; i < n; ++i) d[i] = (u8)v;
    return dst;
}

__attribute__((visibility("hidden")))
void *memcpy(void *dst, const void *src, unsigned long n) {
    volatile u8 *d = (volatile u8 *)dst;
    const volatile u8 *s = (const volatile u8 *)src;
    for (unsigned long i = 0; i < n; ++i) d[i] = s[i];
    return dst;
}

#include "pb_looks_assets.h"
#include "pb_looks_caption_hub.h"

struct looks_app_priv {
    u32 running;
    u32 loaded_count;
    u32 active_mask;
    u32 hub_registered;
    u32 total_leaves;
    u32 active_selector;
    u32 dma_bound;
    u32 dma_published;
    i64 dma_last_rc;
    u32 preview_slot;
    u32 active_bank_va;
    u32 publish_seq;
    u64 osal_base;
    u64 getlog_base;
    u64 generation;
    struct pb_look_persist_state persist;
};

/* Static BSS buffers (safe inside A1 mapping, zero stack bloat) */
static u8 g_look_buf[LOOKS_MAX_FILE_BYTES];
static u8 g_dmm_bank_img[PB_CP_DMM_LOOK_BANK_BYTES];
static u8 g_scratch_4k[4096];
static char g_maps_buf[262144];
static struct pb_a6700_cp_dma_ctx g_dma_ctx;
static struct pb_cp_dmm_channel g_dmm_ch;
static struct looks_app_priv *g_priv_ptr = 0;

static void looks_put32(u8 *p, size_t off, u32 v) {
    p[off + 0u] = (u8)(v & 0xFFu);
    p[off + 1u] = (u8)((v >> 8) & 0xFFu);
    p[off + 2u] = (u8)((v >> 16) & 0xFFu);
    p[off + 3u] = (u8)((v >> 24) & 0xFFu);
}

static u32 looks_get32(const u8 *p, size_t off) {
    return (u32)p[off] | ((u32)p[off + 1u] << 8) |
           ((u32)p[off + 2u] << 16) | ((u32)p[off + 3u] << 24);
}

static void looks_checkpoint(const struct pb_host_api *host, u32 step) {
    if (!host || !host->service_query) return;
    const struct pb_phase_checkpoint_service *svc =
        (const struct pb_phase_checkpoint_service *)host->service_query(PB_PHASE_CHECKPOINT_SERVICE, 1u);
    if (svc && svc->record) svc->record(host, step);
}

static long looks_read_slot_file(u32 slot_1_to_10, u8 *dst, size_t cap, size_t *out_len) {
    char path[160];
    looks_asset_path(path, slot_1_to_10, ".pblook");
    u64 got = 0;
    long rc = pb_read_all(path, dst, (u64)cap, &got);
    if (out_len) *out_len = (size_t)got;
    return (rc == 0 && got >= 64u) ? 0L : -2L;
}

#if defined(PB_NC_INNER_TRIAL) || defined(PB_NC_PREVIEW_TRIAL)
/* A malformed or inaccessible preview selection must not become an implicit
 * "off". In the NC trial, only a missing file or exact ASCII zero is idle. */
static int looks_nc_preview_idle(void) {
    u8 raw[4]={0};
    u64 size=0;
    long rc=pb_read_all("/setting/pb/assets/" LOOKS_ASSET_APP_ID "/preview_slot",
                        raw,sizeof(raw),&size);
    return rc==-2 || (!rc && size==1u && raw[0]=='0');
}
#endif
#ifdef PB_NC_PREVIEW_TRIAL
#include "pb_looks_nc_client.h"
#endif
#ifdef PB_NC_INNER_TRIAL
#ifdef PB_NC_PREVIEW_TRIAL
#error "Native choice trial cannot be combined with an overlay"
#endif
#include "pb_clook_nc_store.h"
static u8 g_inner_sha[32];
static void looks_inner_hash(const u8 *data,u32 size,u8 out[32]) {
    SHA256 ctx;
    sha_init(&ctx);
    sha_add(&ctx,data,size);
    sha_end(&ctx,out);
}
/* Explicit registration only. Merely starting the app never opts in. */
static long looks_inner_resource(struct pb_resource_request *r,
        struct pb_clook_registry *reg,struct looks_app_priv *priv,u64 generation) {
    r->output_bytes=0;
    if (!reg || reg->version!=PB_CLOOK_REG_SERVICE_VER) return -95;
    if (r->action==PB_RESOURCE_DELETE) return pb_nc_inner_set(reg,1,0,NULL);
    if (r->action==PB_RESOURCE_READ) {
        if (!r->output || r->output_cap<128) return -27;
        struct pb_buf b;
        jb_init(&b,(char *)r->output,r->output_cap);
        jb_str(&b,"{\"pb_user\":1,\"pb_nc_registered\":");
        jb_u64(&b,pb_nc_inner_choice(reg,1)!=NULL);
        jb_str(&b,",\"revision\":"); jb_u64(&b,reg->revision);
        jb_str(&b,",\"native_verified\":false}");
        r->output_bytes=b.len;
        pb_strcopy(r->content_type,"application/json",sizeof(r->content_type));
        return 0;
    }
    if (r->action!=PB_RESOURCE_WRITE || !r->input || r->input_bytes!=2 ||
        !pb_nc_equal(r->input,"NC",2)) return -22;
    if (!priv->running || !generation || generation!=priv->generation ||
        !(priv->active_mask&8u) || priv->preview_slot || !priv->dma_published ||
        priv->dma_last_rc || !priv->publish_seq || g_dma_ctx.uncertain ||
        !pb_nc_trial(g_inner_sha) || !looks_nc_preview_idle()) return -11;
    size_t n=0;
    u8 actual[32];
    if (looks_read_slot_file(4,g_look_buf,sizeof(g_look_buf),&n) || n!=11246u) return -11;
    looks_inner_hash(g_look_buf,(u32)n,actual);
    return pb_nc_inner_set(reg,1,1,actual);
}
#endif

static void looks_load_persist_ab(struct pb_look_persist_state *out) {
    struct pb_look_persist_state sa, sb;
    u64 la = 0, lb = 0;
    int a_ok = (pb_read_all("/setting/pb/assets/" LOOKS_ASSET_APP_ID "/state.a",
                            (u8 *)&sa, sizeof(sa), &la) == 0 && la == sizeof(sa));
    int b_ok = (pb_read_all("/setting/pb/assets/" LOOKS_ASSET_APP_ID "/state.b",
                            (u8 *)&sb, sizeof(sb), &lb) == 0 && lb == sizeof(sb));
    (void)pb_look_state_pick_ab(&sa, a_ok, &sb, b_ok, out);
}

static u32 looks_parse_preview_slot(const u8 *buf, size_t len) {
    if (!buf || !len) return 0u;
    size_t i = 0u;
    while (i < len && (buf[i] == ' ' || buf[i] == '\t' || buf[i] == '\r' || buf[i] == '\n')) ++i;
    if (i >= len) return 0u;
    if (len == 1u && buf[0] <= 10u) return (u32)buf[0];
    u32 val = 0u, digits = 0u;
    while (i < len && buf[i] >= '0' && buf[i] <= '9') {
        val = val * 10u + (u32)(buf[i] - '0');
        ++digits;
        ++i;
        if (val > 10u) return 99u;
    }
    return digits ? val : 99u;
}

static u32 looks_load_preview_slot_file(void) {
    u8 buf[16];
    u64 got = 0;
    if (pb_read_all("/setting/pb/assets/" LOOKS_ASSET_APP_ID "/preview_slot",
                    buf, sizeof(buf), &got) != 0 || !got) {
        return 0u;
    }
    u32 v = looks_parse_preview_slot(buf, (size_t)got);
    return (v <= 10u) ? v : 0u;
}

/* Discover /usr/lib/libosal_uipc.so and /usr/lib/libGetLog.so r-xp offset-0 bases via /proc/self/maps */
static int looks_hex_parse(const char **p, const char *end, u64 *out) {
    u32 n = 0u;
    u64 v = 0u;
    while (*p < end) {
        unsigned char c = (unsigned char)**p;
        u32 d = (c >= '0' && c <= '9') ? (u32)(c - '0')
              : (c >= 'a' && c <= 'f') ? (u32)(c - 'a' + 10)
              : (c >= 'A' && c <= 'F') ? (u32)(c - 'A' + 10) : 16u;
        if (d == 16u) break;
        if (++n > 16u) return -1;
        v = (v << 4) | d;
        ++(*p);
    }
    *out = v;
    return n ? 0 : -1;
}

static int looks_line_ends_with(const char *start, const char *end, const char *suf, size_t n) {
    if ((size_t)(end - start) <= n) return 0;
    if (end[-(long)n - 1] != ' ') return 0;
    return pb_memeq((const u8 *)(end - n), (const u8 *)suf, (u32)n);
}

static int looks_discover_sony_libs(u64 *out_osal, u64 *out_getlog) {
    *out_osal = 0u;
    *out_getlog = 0u;
    long fd = pb_sc(SYS_OPENAT, AT_FDCWD, (long)"/proc/self/maps", O_RDONLY | O_CLOEXEC, 0, 0, 0);
    if (fd < 0) return -101;
    size_t sz = 0u;
    int eof = 0;
    while (sz < sizeof(g_maps_buf)) {
        long n = pb_sc(SYS_READ, fd, (long)(g_maps_buf + sz), (long)(sizeof(g_maps_buf) - sz), 0, 0, 0);
        if (n == -4) continue;
        if (n < 0) break;
        if (n == 0) { eof = 1; break; }
        sz += (size_t)n;
    }
    (void)pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
    if (!eof || !sz) return -102;

    u32 osal_hits = 0u, getlog_hits = 0u;
    const char *p = g_maps_buf, *end = g_maps_buf + sz;
    while (p < end) {
        const char *line = p;
        while (p < end && *p != '\n') ++p;
        const char *at = line;
        u64 first = 0u, last = 0u, off = 0u;
        if (looks_hex_parse(&at, p, &first) == 0 && at < p && *at++ == '-' &&
            looks_hex_parse(&at, p, &last) == 0 && last > first && at + 6 < p && *at++ == ' ') {
            int rx = pb_memeq((const u8 *)at, (const u8 *)"r-xp ", 5u);
            at += 5;
            if (rx && looks_hex_parse(&at, p, &off) == 0 && off == 0u) {
                if (looks_line_ends_with(line, p, "/usr/lib/libosal_uipc.so", 24u)) {
                    *out_osal = first;
                    ++osal_hits;
                } else if (looks_line_ends_with(line, p, "/usr/lib/libGetLog.so", 21u)) {
                    *out_getlog = first;
                    ++getlog_hits;
                }
            }
        }
        if (p < end) ++p;
    }
    if (osal_hits != 1u) return -103;
    if (getlog_hits != 1u) return -104;
    return 0;
}

/* Transpose 576B matrix from .pblook bank-major (3x16x12B) -> Sony CP axis-major (16x3x12B) */
static void looks_transpose_matrix_bank_to_axis(const u8 *src576, u8 *dst576) {
    for (u32 bank = 0u; bank < 3u; ++bank) {
        for (u32 axis = 0u; axis < 16u; ++axis) {
            const u8 *s = src576 + bank * 192u + axis * 12u;
            u8 *d = dst576 + axis * 36u + bank * 12u;
            for (u32 k = 0u; k < 12u; ++k) d[k] = s[k];
        }
    }
}

/* Assemble axis-major PBLK0001 bank for `dst_bank_va` from on-disk slot01..10.pblook files.
 * Returns active image size (4 KiB aligned, <= PB_CP_DMM_LOOK_BANK_BYTES), or 0 if no slots loaded. */
static size_t looks_assemble_dmm_bank(u32 dst_bank_va, u32 next_gen, u32 *out_mask) {
#ifdef PB_NC_PREVIEW_TRIAL
    memset(g_looks_nc.slot_digest,0,sizeof(g_looks_nc.slot_digest));
#endif
#ifdef PB_NC_INNER_TRIAL
    memset(g_inner_sha,0,sizeof(g_inner_sha));
#endif
    memset(g_dmm_bank_img, 0, sizeof(g_dmm_bank_img));
    u32 mask = 0u;
    u32 max_slot_idx = 0u;
    for (u32 s = 0u; s < PB_CLOOK_CUSTOM_SLOTS; ++s) {
        size_t flen = 0u;
        if (looks_read_slot_file(s + 1u, g_look_buf, sizeof(g_look_buf), &flen) != 0) continue;
        const struct pb_look_file_hdr *lhdr = 0;
        const struct pb_look_meta *lmeta = 0;
        const struct pb_look_payload *pl = 0;
        if (pb_look_validate(g_look_buf, flen, &lhdr, &lmeta, 0, &pl) != 0 || !pl) continue;

#ifdef PB_NC_PREVIEW_TRIAL
        /* Digest the validated bytes consumed by this image, not an earlier file scan. */
        if (s==3u) looks_nc_digest(g_look_buf,flen);
#endif
#ifdef PB_NC_INNER_TRIAL
        if (s==3u) looks_inner_hash(g_look_buf,(u32)flen,g_inner_sha);
#endif
        u32 slot_off = PB_LOOK_BANK_SLOTS_OFF + s * PB_LOOK_BANK_SLOT_STRIDE;
        u32 slot_va = dst_bank_va + slot_off;
        u8 *dst = g_dmm_bank_img + slot_off;

        memcpy(dst + 0x0000u, pl->grid_5x9x9, PB_LOOK_GRID_BYTES);
        looks_transpose_matrix_bank_to_axis((const u8 *)pl->matrix_still, dst + 0x0500u);
        looks_transpose_matrix_bank_to_axis((const u8 *)pl->matrix_movie, dst + 0x0740u);
        memcpy(dst + 0x0980u, pl->chroma_still, PB_LOOK_CHROMA_BYTES);
        memcpy(dst + 0x09C0u, pl->chroma_movie, PB_LOOK_CHROMA_BYTES);
        memcpy(dst + 0x0A00u, pl->gamma_still, PB_LOOK_GAMMA_ROW_BYTES);
        memcpy(dst + 0x19C0u, pl->gamma_movie, PB_LOOK_GAMMA_ROW_BYTES);

        /* Populate Gamma pointer table rows 52..71 (row = 52 + s*2 still, 53 + s*2 movie) */
        u32 g_s_row = 52u + s * 2u;
        u32 g_m_row = 53u + s * 2u;
        for (u32 c = 0u; c < PB_LOOK_GAMMA_COLS; ++c) {
            looks_put32(g_dmm_bank_img, PB_LOOK_BANK_GAMMA_OFF + g_s_row * 28u + c * 4u,
                        slot_va + 0x0A00u + c * PB_LOOK_GAMMA_COL_BYTES);
            looks_put32(g_dmm_bank_img, PB_LOOK_BANK_GAMMA_OFF + g_m_row * 28u + c * 4u,
                        slot_va + 0x19C0u + c * PB_LOOK_GAMMA_COL_BYTES);
        }

        /* Populate 32-byte slot directory entry @ 0x840 + s*32 (honor lhdr->flags) */
        u32 dir_off = PB_LOOK_BANK_DIR_OFF + s * 32u;
        u32 lflags = lhdr->flags;
        u32 has_grid = (lflags & PB_LOOK_F_HAS_GRID) ? 1u : 0u;
        u32 has_mat  = (lflags & PB_LOOK_F_HAS_MATRIX) ? 1u : 0u;
        u32 has_chr  = (lflags & PB_LOOK_F_HAS_CHROMA) ? 1u : 0u;
        u32 has_gam  = (lflags & PB_LOOK_F_HAS_GAMMA) ? 1u : 0u;
        u32 dflags = 1u | (has_grid << 1) | (has_mat << 2) | (has_chr << 3) | (has_gam << 4);
        looks_put32(g_dmm_bank_img, dir_off + 0x00u, dflags);
        looks_put32(g_dmm_bank_img, dir_off + 0x04u, has_grid ? (slot_va + 0x0000u) : 0u);
        looks_put32(g_dmm_bank_img, dir_off + 0x08u, has_mat  ? (slot_va + 0x0500u) : 0u);
        looks_put32(g_dmm_bank_img, dir_off + 0x0Cu, has_mat  ? (slot_va + 0x0740u) : 0u);
        looks_put32(g_dmm_bank_img, dir_off + 0x10u, has_chr  ? (slot_va + 0x0980u) : 0u);
        looks_put32(g_dmm_bank_img, dir_off + 0x14u, has_chr  ? (slot_va + 0x09C0u) : 0u);
        looks_put32(g_dmm_bank_img, dir_off + 0x18u, g_s_row);
        looks_put32(g_dmm_bank_img, dir_off + 0x1Cu, g_m_row);

        mask |= (1u << s);
        max_slot_idx = s;
    }
    if (out_mask) *out_mask = mask;
    if (!mask) return 0u;

    /* Fill 64-byte PBLK0001 header */
    static const u8 magic[8] = {'P','B','L','K','0','0','0','1'};
    memcpy(g_dmm_bank_img, magic, 8u);
    looks_put32(g_dmm_bank_img, 0x08u, 1u);
    looks_put32(g_dmm_bank_img, 0x0Cu, PB_CLOOK_CUSTOM_SLOTS);
    looks_put32(g_dmm_bank_img, 0x10u, mask);
    looks_put32(g_dmm_bank_img, 0x14u, next_gen);

    size_t img_bytes = PB_LOOK_BANK_SLOTS_OFF + (size_t)(max_slot_idx + 1u) * PB_LOOK_BANK_SLOT_STRIDE;
    img_bytes = (img_bytes + 4095u) & ~(size_t)4095u;
    if (img_bytes > PB_CP_DMM_LOOK_BANK_BYTES) img_bytes = PB_CP_DMM_LOOK_BANK_BYTES;
    u32 crc = pb_look_crc32(g_dmm_bank_img + 0x40u, img_bytes - 0x40u);
    looks_put32(g_dmm_bank_img, 0x18u, crc);
    return img_bytes;
}

static long looks_ensure_dma_bound(struct looks_app_priv *priv, u64 boot_gen) {
    if (g_dma_ctx.bound && g_dmm_ch.initialized) return 0;
    u64 osal = 0u, getlog = 0u;
    int drc = looks_discover_sony_libs(&osal, &getlog);
    if (drc != 0) {
        if (priv) { priv->dma_bound = 0u; priv->dma_last_rc = (i64)drc; }
        return (long)drc;
    }
    long rc = pb_a6700_cp_dma_init(&g_dma_ctx, (uintptr_t)osal, (uintptr_t)getlog, 0, 0);
    if (rc != 0) {
        if (priv) { priv->dma_bound = 0u; priv->dma_last_rc = (i64)rc; }
        return rc;
    }
    struct pb_cp_dmm_transport xfer = pb_a6700_cp_dma_transport(&g_dma_ctx);
    rc = pb_cp_dmm_init(&g_dmm_ch, PB_CP_DMM_LOOK_BANK_A, PB_CP_DMM_LOOK_BANK_B,
                        PB_CP_DMM_LOOK_BANK_BYTES, PB_CP_DMM_STATE_VA,
                        boot_gen ? boot_gen : 1ULL, &xfer);
    if (rc != 0) {
        if (priv) { priv->dma_bound = 0u; priv->dma_last_rc = (i64)rc; }
        return rc;
    }
    if (priv) {
        priv->osal_base = osal;
        priv->getlog_base = getlog;
        priv->dma_bound = 1u;
        priv->dma_last_rc = 0;
    }
    return 0;
}

static long looks_publish_dmm_now_locked(struct looks_app_priv *priv, u64 boot_gen, u32 preview_slot) {
    long brc = looks_ensure_dma_bound(priv, boot_gen);
    if (brc != 0) return brc;

    u32 dst_va = pb_cp_dmm_inactive_va(&g_dmm_ch);
    u32 next_gen = g_dmm_ch.generation + 1u;
    u32 mask = 0u;
    size_t img_bytes = looks_assemble_dmm_bank(dst_va, next_gen, &mask);
    if (!img_bytes) {
        /* No valid slots: clear CP Line 0 so CP reverts cleanly to ST */
        u8 z[24];
        memset(z, 0, sizeof(z));
        long rc = pb_a6700_cp_dma_write(&g_dma_ctx, PB_CP_DMM_STATE_VA, z, sizeof(z));
        if (priv) {
            priv->dma_published = 0u;
            priv->active_bank_va = 0u;
            priv->publish_seq = 0u;
            priv->dma_last_rc = (i64)rc;
        }
        return rc;
    }

    /* Write preview_override_slot (+0x10) & bank_bytes (+0x14) before seqlock flip */
    u32 aux[2] = { preview_slot, (u32)img_bytes };
    long rc = pb_a6700_cp_dma_write(&g_dma_ctx, PB_CP_DMM_STATE_VA + 0x10u, aux, sizeof(aux));
    if (rc != 0) {
        if (priv) priv->dma_last_rc = (i64)rc;
        return rc;
    }

    u32 pub_va = 0u, pub_gen = 0u;
    rc = pb_cp_dmm_publish(&g_dmm_ch, g_dmm_bank_img, img_bytes, g_scratch_4k, &pub_va, &pub_gen);
    if (priv) {
        priv->dma_last_rc = (i64)rc;
        if (rc == 0) {
            priv->dma_published = 1u;
            priv->active_bank_va = pub_va;
            priv->publish_seq = g_dmm_ch.publish_seq;
            priv->preview_slot = preview_slot;
        }
    }
    return rc;
}

#include "pb_looks_wake.h"

static long looks_publish_dmm_now(struct looks_app_priv *priv, u64 boot_gen, u32 preview_slot) {
    looks_dma_lock();
    long rc = looks_publish_dmm_now_locked(priv, boot_gen, preview_slot);
    looks_dma_unlock();
    return rc;
}

static long looks_named_resource_hook(struct pb_resource_request *r) {
    if (pb_streq(r->name, "preview_slot", 32u)) {
#ifndef PB_NC_INNER_TRIAL
        if (r->action == PB_RESOURCE_WRITE) {
            u32 ov = looks_parse_preview_slot(r->input, (size_t)r->input_bytes);
            if (ov > 10u) return -22;
            static const char *const dirs[3] = {
                "/setting/pb",
                "/setting/pb/assets",
                "/setting/pb/assets/" LOOKS_ASSET_APP_ID,
            };
            for (u32 i = 0; i < 3u; ++i) (void)pb_sc(SYS_MKDIRAT, AT_FDCWD, (long)dirs[i], 0755, 0, 0, 0);
            char txt[4];
            struct pb_buf tb;
            jb_init(&tb, txt, sizeof(txt));
            jb_u64(&tb, ov);
            long rc = pb_write_sync("/setting/pb/assets/" LOOKS_ASSET_APP_ID "/preview_slot",
                                    (const u8 *)tb.data, tb.len);
            if (rc != 0) return rc;
            if (g_priv_ptr) g_priv_ptr->preview_slot = ov;
            /* Live instant CP switch if DMA is already bound & published! */
            looks_dma_lock();
            long drc = 0;
            if (g_dma_ctx.bound && !g_dma_ctx.uncertain) {
                drc = pb_a6700_cp_dma_write(&g_dma_ctx, PB_CP_DMM_STATE_VA + 0x10u, &ov, 4u);
                if (g_priv_ptr) g_priv_ptr->dma_last_rc = (i64)drc;
            }
            looks_dma_unlock();
            if (drc != 0) return drc;
            return 0;
        }
        if (r->action == PB_RESOURCE_DELETE) {
            long rc = looks_remove("/setting/pb/assets/" LOOKS_ASSET_APP_ID "/preview_slot");
            u32 zero = 0u;
            if (g_priv_ptr) g_priv_ptr->preview_slot = 0u;
            looks_dma_lock();
            if (g_dma_ctx.bound && !g_dma_ctx.uncertain) {
                (void)pb_a6700_cp_dma_write(&g_dma_ctx, PB_CP_DMM_STATE_VA + 0x10u, &zero, 4u);
            }
            looks_dma_unlock();
            return rc;
        }
#else
        if (!looks_nc_preview_idle()) return -11;
#endif
        if (r->action == PB_RESOURCE_READ) {
            if (!r->output || r->output_cap < 64u) return -27;
#ifdef PB_NC_INNER_TRIAL
            u32 ov = 0u;
#else
            u32 ov = looks_load_preview_slot_file();
#endif
            struct pb_buf j;
            jb_init(&j, (char *)r->output, r->output_cap);
            jb_str(&j, "{\"preview_slot\":"); jb_u64(&j, ov); jb_str(&j, "}");
            r->output_bytes = j.len;
            pb_strcopy(r->content_type, "application/json", sizeof(r->content_type));
            return 0;
        }
        return -95;
    }

    if (pb_streq(r->name, "cp_telemetry", 32u) && r->action == PB_RESOURCE_READ) {
        if (!r->output || r->output_cap < 1024u) return -27;
        u8 snap[144];
        memset(snap, 0, sizeof(snap));
        long read_rc = -2;
        looks_dma_lock();
        if (g_dma_ctx.bound && !g_dma_ctx.uncertain) {
            read_rc = pb_a6700_cp_dma_read_live(&g_dma_ctx, PB_CP_DMM_STATE_VA, snap, sizeof(snap));
        }
        looks_dma_unlock();
        char marker[9];
        for (u32 i = 0; i < 8u; ++i) {
            u8 c = snap[0x80u + i];
            marker[i] = (c >= 32u && c <= 126u) ? (char)c : '.';
        }
        marker[8] = 0;

        struct pb_buf j;
        jb_init(&j, (char *)r->output, r->output_cap);
        jb_str(&j, "{");
#ifdef PB_NC_PREVIEW_TRIAL
        jb_str(&j, "\"nc_field_bound\":"); jb_u64(&j, g_looks_nc.owner ? 1u : 0u);
        jb_str(&j, ",\"nc_trial_asset_ok\":"); jb_u64(&j, pb_nc_trial(g_looks_nc.slot_digest));
        jb_str(&j, ",");
#endif
        jb_str(&j, "\"dma_bound\":"); jb_u64(&j, g_dma_ctx.bound);
        jb_str(&j, ",\"dma_uncertain\":"); jb_u64(&j, g_dma_ctx.uncertain);
        jb_str(&j, ",\"read_rc\":"); jb_i64(&j, read_rc);
        jb_str(&j, ",\"dma_writes\":"); jb_u64(&j, g_dma_ctx.dma_writes);
        jb_str(&j, ",\"dma_reads\":"); jb_u64(&j, g_dma_ctx.dma_reads);
        if (g_priv_ptr) {
            jb_str(&j, ",\"dma_published\":"); jb_u64(&j, g_priv_ptr->dma_published);
            jb_str(&j, ",\"dma_last_rc\":"); jb_i64(&j, g_priv_ptr->dma_last_rc);
            jb_str(&j, ",\"osal_base\":"); jb_u64(&j, g_priv_ptr->osal_base);
            jb_str(&j, ",\"getlog_base\":"); jb_u64(&j, g_priv_ptr->getlog_base);
        }
        jb_str(&j, ",\"cp_publish_seq\":"); jb_u64(&j, looks_get32(snap, 0x00u));
        jb_str(&j, ",\"cp_active_bank_va\":"); jb_u64(&j, looks_get32(snap, 0x04u));
        jb_str(&j, ",\"cp_preview_override_slot\":"); jb_u64(&j, looks_get32(snap, 0x10u));
        jb_str(&j, ",\"cp_bank_bytes\":"); jb_u64(&j, looks_get32(snap, 0x14u));
        jb_str(&j, ",\"cp_magic\":"); jb_u64(&j, looks_get32(snap, 0x40u));
        jb_str(&j, ",\"cp_frame_bank_va\":"); jb_u64(&j, looks_get32(snap, 0x44u));
        jb_str(&j, ",\"cp_frame_bank_gen\":"); jb_u64(&j, looks_get32(snap, 0x48u));
        jb_str(&j, ",\"cp_last_applied_gen\":"); jb_u64(&j, looks_get32(snap, 0x4Cu));
        jb_str(&j, ",\"cp_synced_seq\":"); jb_u64(&j, looks_get32(snap, 0x50u));
        jb_str(&j, ",\"cp_frame_override_slot\":"); jb_u64(&j, looks_get32(snap, 0x54u));
        jb_str(&j, ",\"cp_latch_count\":"); jb_u64(&j, looks_get32(snap, 0x58u));
        jb_str(&j, ",\"cp_cc_hits\":"); jb_u64(&j, looks_get32(snap, 0x5Cu));
        jb_str(&j, ",\"cp_matrix_hits\":"); jb_u64(&j, looks_get32(snap, 0x60u));
        jb_str(&j, ",\"cp_chroma_hits\":"); jb_u64(&j, looks_get32(snap, 0x64u));
        jb_str(&j, ",\"cp_gamma_syncs\":"); jb_u64(&j, looks_get32(snap, 0x68u));
        jb_str(&j, ",\"cp_grid_hits\":"); jb_u64(&j, looks_get32(snap, 0x6Cu));
        jb_str(&j, ",\"cp_marker\":"); jb_qstr(&j, marker);
        looks_wake_append_telemetry(&j);
        jb_str(&j, "}");
        r->output_bytes = j.len;
        pb_strcopy(r->content_type, "application/json", sizeof(r->content_type));
        return 0;
    }

    return -22;
}

__attribute__((visibility("default")))
long lut_library_entry(const struct pb_host_api *host, u32 op, u32 phase_idx, void *arg) {
    (void)phase_idx;
    if (!host || host->abi_version != PB_ABI_VER || !host->app_state) return PB_ERR_FATAL;
    struct looks_app_priv *priv = (struct looks_app_priv *)host->app_state;
    g_priv_ptr = priv;
#ifdef PB_NC_INNER_TRIAL
    if ((op==PB_OP_PROBE || op==PB_OP_PHASE_RUN) && !looks_nc_preview_idle())
        return PB_ERR_NOTSUP;
    if (op==PB_OP_RESOURCE || op==PB_OP_PHASE_RUN || op==PB_OP_STOP) {
        if (!host->service_query) return PB_ERR_NOTSUP;
        struct pb_clook_registry *inner=host->service_query(
            PB_CLOOK_REG_SERVICE_NAME,PB_CLOOK_REG_SERVICE_VER);
        if (!inner || inner->version!=PB_CLOOK_REG_SERVICE_VER) return PB_ERR_NOTSUP;
        if (op==PB_OP_RESOURCE) {
            struct pb_resource_request *r=arg;
            if (!r || r->version!=PB_RESOURCE_ABI) return -95;
            if (!r->slot && r->name && pb_streq(r->name,"nc_inner_one",32u))
                return looks_inner_resource(r,inner,priv,host->boot_generation);
            if (r->action==PB_RESOURCE_WRITE || r->action==PB_RESOURCE_DELETE ||
                r->action==PB_RESOURCE_CLEANUP) return -16;
        } else {
            (void)pb_nc_inner_set(inner,1,0,NULL);
        }
    }
#endif

#ifdef PB_NC_PREVIEW_TRIAL
    if (op == PB_OP_RESOURCE && arg) {
        struct pb_resource_request *r = (struct pb_resource_request *)arg;
        if (r->action==PB_RESOURCE_WRITE || r->action==PB_RESOURCE_DELETE ||
            (r->action==PB_RESOURCE_CLEANUP && (priv->running || g_looks_nc.owner))) return -16;
    }
    /* A probe may be cached across wake, so check again on phase entry. */
    if ((op==PB_OP_PROBE || op==PB_OP_PHASE_RUN) && !looks_nc_preflight(host))
        return PB_ERR_NOTSUP;
    if ((op==PB_OP_STOP || op==PB_OP_PHASE_RUN) && looks_nc_detach())
        return PB_ERR_UNCERTAIN;
#endif
    if (op == PB_OP_RESOURCE) {
        struct pb_resource_request *rr = (struct pb_resource_request *)arg;
        int lock_slot = (rr && rr->version == PB_RESOURCE_ABI && rr->slot &&
                         (rr->action == PB_RESOURCE_WRITE || rr->action == PB_RESOURCE_DELETE));
        if (lock_slot) looks_dma_lock();
        long rrc = looks_resources(rr);
        if (lock_slot) looks_dma_unlock();
        return rrc;
    }

    struct pb_phase_result *res = (struct pb_phase_result *)arg;
    struct pb_clook_registry *reg = (struct pb_clook_registry *)host->service_query(
        PB_CLOOK_REG_SERVICE_NAME, PB_CLOOK_REG_SERVICE_VER);

    if (op == PB_OP_PROBE) {
        if (!reg || !host->boot_generation) {
            if (res) res->detail = 0x4C4B3031ULL; /* LK01 */
            return PB_ERR_FATAL;
        }
        return PB_OK;
    }

    if (op == PB_OP_STATUS) {
        struct pb_app_status *st = (struct pb_app_status *)arg;
        if (!st) return PB_ERR_FATAL;
        st->running = priv->running;
        st->hot_stop_ready = 1u;
#ifdef PB_NC_PREVIEW_TRIAL
        if (g_looks_nc.session.active) st->hot_stop_ready=0;
#endif
        st->generation = priv->generation;
        st->detail = ((u64)priv->active_mask << 16) | (u64)priv->loaded_count;
        return PB_OK;
    }

    if (op == PB_OP_STOP) {
#ifdef PB_NC_PREVIEW_TRIAL
        if (!priv->running) return PB_OK_ALREADY;
#endif
        if (looks_wake_stop() != 0) return PB_ERR_UNCERTAIN;
        /* Immediately clear CP DMM Line 0 so CP reverts to 100% stock ST on next frame */
        looks_dma_lock();
        if (g_dma_ctx.bound && !g_dma_ctx.uncertain) {
            u8 z[24];
            memset(z, 0, sizeof(z));
            (void)pb_a6700_cp_dma_write(&g_dma_ctx, PB_CP_DMM_STATE_VA, z, sizeof(z));
        }
        looks_dma_unlock();
        priv->dma_published = 0u;
        priv->active_bank_va = 0u;
        priv->publish_seq = 0u;

        if (priv->hub_registered && host->service_query) {
            const struct pb_menu_hub_service *hub = (const struct pb_menu_hub_service *)host->service_query(
                "pb.menu_hub", PB_MENU_HUB_VERSION);
            if (hub && hub->version == PB_MENU_HUB_VERSION && hub->unregister_text_client) {
                (void)hub->unregister_text_client(PB_CLOOK_MENU_ROW_ID);
            }
            priv->hub_registered = 0u;
        }
        if (reg) {
            for (u32 s = 0; s < PB_CLOOK_CUSTOM_SLOTS; ++s) {
                (void)pb_clook_reg_unregister(reg, (u8)(PB_CLOOK_CUSTOM_FIRST + s), PB_CLOOK_OWNER_CUSTOM);
            }
        }
        priv->running = 0u;
        priv->loaded_count = 0u;
        priv->active_mask = 0u;
        priv->total_leaves = PB_CLOOK_STOCK_COUNT;
        if (res) res->detail = 0u;
        return PB_OK;
    }

    if (op == PB_OP_PHASE_RUN) {
        if (!reg) {
            if (res) res->detail = 0x4C4B3032ULL; /* LK02 */
            return PB_ERR_FATAL;
        }
        looks_checkpoint(host, 2001u);

        u32 loaded = 0u;
        u32 mask = 0u;
        for (u32 s = 0; s < PB_CLOOK_CUSTOM_SLOTS; ++s) {
            u8 sel = (u8)(PB_CLOOK_CUSTOM_FIRST + s);
            u8 mode = (u8)(PB_CLOOK_CP_MODE_BASE + s);
            size_t flen = 0;
            if (looks_read_slot_file(s + 1u, g_look_buf, sizeof(g_look_buf), &flen) != 0) {
                (void)pb_clook_reg_unregister(reg, sel, PB_CLOOK_OWNER_CUSTOM);
                continue;
            }
            const struct pb_look_file_hdr *lhdr = 0;
            const struct pb_look_meta *lmeta = 0;
            const u8 *licon = 0;
            if (pb_look_validate(g_look_buf, flen, &lhdr, &lmeta, &licon, 0) != 0) {
                (void)pb_clook_reg_unregister(reg, sel, PB_CLOOK_OWNER_CUSTOM);
                continue;
            }
            u8 flags = PB_CLOOK_SLOT_F_VISIBLE | (licon ? PB_CLOOK_SLOT_F_CUSTOM_ICON : 0u);
            if (pb_clook_reg_register(reg, sel, mode, PB_CLOOK_OWNER_CUSTOM, flags,
                                      PB_CLOOK_TITLE_RES_BASE + s, lmeta->name_utf8, lmeta->short_label,
                                      lmeta->makernote_tag, licon) == 0) {
                looks_record_caption(host,s,lmeta,g_look_buf,(u32)flen);
                ++loaded;
                mask |= (1u << s);
            }
        }
        looks_checkpoint(host, 2002u);

#ifdef PB_NC_INNER_TRIAL
        /* An inner candidate must not replay a persisted main selection. */
        pb_look_state_init_default(&priv->persist);
#else
        looks_load_persist_ab(&priv->persist);
        pb_look_state_apply_to_registry(&priv->persist, reg);
#endif
        priv->active_selector = priv->persist.active_selector;
        looks_checkpoint(host, 2003u);

        struct pb_clook_ap_plan plan;
        if (pb_clook_ap_build_plan(reg, priv->active_selector, &plan) != 0) {
            if (res) res->detail = 0x4C4B3033ULL; /* LK03 */
            return PB_ERR_FATAL;
        }
        priv->total_leaves = plan.total_leaves;
        looks_checkpoint(host, 2004u);

        if (host->service_query && !priv->hub_registered) {
            const struct pb_menu_hub_service *hub = (const struct pb_menu_hub_service *)host->service_query(
                "pb.menu_hub", PB_MENU_HUB_VERSION);
            if (hub && hub->version == PB_MENU_HUB_VERSION && hub->register_text_client) {
                if (hub->register_text_client(PB_CLOOK_MENU_ROW_ID, PB_CLOOK_TITLE_RES_BASE,
                                              PB_CLOOK_VALUE_RES_BASE, looks_radio_text,
                                              looks_main_text, reg) == 0) {
                    priv->hub_registered = 1u;
                }
            }
        }
        looks_checkpoint(host, 2005u);

        /* Publish active slots to CP DMM Bank A/B if Sony hardware libs are present */
#if defined(PB_NC_PREVIEW_TRIAL) || defined(PB_NC_INNER_TRIAL)
        u32 prev_ov = 0u;
#else
        u32 prev_ov = looks_load_preview_slot_file();
#endif
        priv->preview_slot = prev_ov;
        (void)looks_publish_dmm_now(priv, host->boot_generation, prev_ov);
        looks_checkpoint(host, 2006u);

        priv->running = 1u;
        priv->loaded_count = loaded;
        priv->active_mask = mask;
        priv->generation = host->boot_generation;
        looks_wake_start(host, priv);
#ifdef PB_NC_PREVIEW_TRIAL
        looks_nc_attach(host,reg);
#endif
        looks_checkpoint(host, 2007u);
        if (res) res->detail = ((u64)mask << 16) | (u64)loaded;
        return PB_OK;
    }

    return PB_ERR_NOTSUP;
}
