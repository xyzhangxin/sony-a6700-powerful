/* PowerBox v2 Generic Maintainer-Signed Declarative Flash Sector Transaction Engine.
 *
 * Provides one shared, guarded nflasha transaction core for ALL persistent feature packages
 * (FL23, FTP, Shutter Sound, PixelShift, etc.) and shares the serialized writer lock with
 * pb_factory.h ("清空PowerBox"):
 *   - Strict admission: ONLY maintainer-signed packages with PB_PKG_FLAG_HAS_FLASH_TX +
 *     PB_CAP_FLASH_TX are accepted; dev-signed and ephemeral packages are refused (-13/-22).
 *   - Base protection: refuses ANY overlap with the 13 shared base resident sectors (-16).
 *   - Cross-app protection: refuses ANY (device, dev_offset) overlap with another installed .pb (-16).
 *   - Pre-flight (O_RDONLY for dry_run, O_RDWR for apply/revert): reads every 512B sector,
 *     verifies unmanaged_sha256 + exact before/after managed bytes before touching a single byte.
 *   - Ordered commit: non-gate sectors first -> gate sectors last on apply; gate sectors first
 *     -> non-gate sectors last on revert. Every write is followed by fsync + independent pread64.
 *   - Automatic reverse rollback: on ANY write/sync/readback failure, restores every modified
 *     sector in reverse order back to its exact 512B pre-image + fsync + independent readback.
 */
#ifndef PB_FLASH_TX_H
#define PB_FLASH_TX_H

#include "pb_factory_profile.h"

#define PB_SYS_PWRITE64 68
#define PB_O_RDWR       2L

static const char *const pb_flash_devices[PB_FLASH_DEV_COUNT] = {
    "/dev/nflasha15",
    "/dev/nflasha5",
    "/dev/nflasha8",
};

/* Shared atomic writer lock serializing all nflasha writers (flash_tx + factory_uninstall) */
static u32 g_pb_factory_writer = 0;

static int pb_pread_exact(long fd, u8 *buf, u32 sz, u64 off) {
    u32 done = 0;
    for (u32 tries = 0; done < sz && tries < 64u; ++tries) {
        long n = pb_sc(SYS_PREAD64, fd, (long)(buf + done), (long)(sz - done), (long)(off + done), 0, 0);
        if (n == -4) continue;
        if (n <= 0 || (u32)n > sz - done) return 0;
        done += (u32)n;
    }
    return done == sz;
}

#include "pb_persistent_structure.h"

static int pb_pwrite_exact(long fd, const u8 *buf, u32 sz, u64 off) {
    u32 done = 0;
    for (u32 tries = 0; done < sz && tries < 64u; ++tries) {
        long n = pb_sc(PB_SYS_PWRITE64, fd, (long)(buf + done), (long)(sz - done), (long)(off + done), 0, 0);
        if (n == -4) continue;
        if (n <= 0 || (u32)n > sz - done) return 0;
        done += (u32)n;
    }
    return done == sz;
}

struct pb_flash_tx_view {
    struct pb_flash_tx_hdr hdr;
    const struct pb_flash_sec_rec *recs;
    const u8 *pool;
    u32 persistent, recover, upgrade;
};

struct pb_flash_tx_result {
    u32 block_access_ok;
    u32 sectors_checked;
    u32 sectors_to_write;
    u32 sectors_written;
    u32 sectors_already;
    u32 rollback_attempted;
    u32 rollback_verified;
    u32 failed_sector;
    u32 restart_required;
    i64 err;
};

static u32 pb_mask_popcount(const u8 mask[64]) {
    u32 c = 0;
    for (u32 i = 0; i < 64u; ++i) {
        u8 v = mask[i];
        while (v) { v &= (u8)(v - 1u); ++c; }
    }
    return c;
}

static int pb_flash_collides_base(u8 dev, u64 off) {
    for (u32 i = 0; i < PB_FACTORY_SECTOR_COUNT; ++i) {
        if (pb_factory_sectors[i].device == dev && pb_factory_sectors[i].dev_offset == off) return 1;
    }
    return 0;
}

/* Parse and strictly validate the PBFTX01 section inside a package buffer. */
static long pb_flash_tx_view_init(const u8 *pkg_buf, u64 pkg_len,
                                  const struct pb_pkg_header *hdr,
                                  const struct pb_manifest_hdr *man,
                                  struct pb_flash_tx_view *out) {
    if (!pkg_buf || !hdr || !man || !out) return -22;
    memset(out, 0, sizeof(*out));
    if (!(hdr->flags & PB_PKG_FLAG_HAS_FLASH_TX)) return -2;
    /* Strict security boundary: ONLY maintainer-signed packages may declare flash writes */
    if (hdr->flags & PB_PKG_FLAG_DEV_SIGNED) return -13;
    if (!(man->capabilities_mask & PB_CAP_FLASH_TX)) return -13;
    if (hdr->kind != PB_KIND_PATCH && hdr->kind != PB_KIND_NATIVE_PIC) return -22;

    u64 ftx_off_in_man = sizeof(struct pb_manifest_hdr) +
                         (u64)man->phase_count * sizeof(struct pb_phase_desc) +
                         (u64)man->dep_count * sizeof(struct pb_dep_desc) +
                         (u64)man->claim_count * sizeof(struct pb_addr_claim);
    if (man->flash_tx_bytes < sizeof(struct pb_flash_tx_hdr) ||
        man->flash_tx_bytes > PB_FLASH_TX_MAX_BYTES ||
        ftx_off_in_man > hdr->manifest_bytes ||
        man->flash_tx_bytes > hdr->manifest_bytes - ftx_off_in_man) {
        return -22;
    }
    u64 abs_off = (u64)hdr->manifest_off + ftx_off_in_man;
    if (!a1_span(abs_off, man->flash_tx_bytes, pkg_len)) return -22;

    const u8 *base = pkg_buf + abs_off;
    memcpy(&out->hdr, base, sizeof(out->hdr));
    static const u8 magic[8] = {'P','B','F','T','X','0','1',0};
    if (!pb_memeq(out->hdr.magic, magic, 8u) ||
        out->hdr.version != 1u ||
        !out->hdr.sector_count ||
        out->hdr.sector_count > PB_FLASH_TX_MAX_SECTORS) {
        return -22;
    }
    out->persistent = !!(man->requires_base_mask & PB_BASE_PERSISTENT_NATIVE);
    if (out->hdr.grants_base_mask & PB_BASE_PERSISTENT_NATIVE) return -95;
    if (out->persistent) {
        if (out->hdr.flags != PB_FLASH_TX_F_REBOOT || out->hdr.grants_base_mask ||
            out->hdr.reserved || (u64)out->hdr.data_off + out->hdr.data_bytes != man->flash_tx_bytes)
            return -95;
    } else if (out->hdr.sector_count > 128u || man->flash_tx_bytes > 128u * 1024u) return -22;
    u32 changes = 0;
    u64 recs_bytes = (u64)out->hdr.sector_count * sizeof(struct pb_flash_sec_rec);
    u64 expect_data_off = sizeof(struct pb_flash_tx_hdr) + recs_bytes;
    if ((u64)out->hdr.data_off != expect_data_off ||
        (u64)out->hdr.data_off > man->flash_tx_bytes ||
        (u64)out->hdr.data_bytes > man->flash_tx_bytes - out->hdr.data_off) {
        return -22;
    }

    const struct pb_flash_sec_rec *recs = (const struct pb_flash_sec_rec *)(base + sizeof(struct pb_flash_tx_hdr));
    for (u32 i = 0; i < out->hdr.sector_count; ++i) {
        const struct pb_flash_sec_rec *r = &recs[i];
        if (r->device >= PB_FLASH_DEV_COUNT || (r->dev_offset & 511ULL) != 0ULL) return -22;
        if (!r->managed_len || r->managed_len > 512u) return -22;
        if (pb_mask_popcount(r->mask) != r->managed_len) return -22;
        if ((u64)r->before_off + r->managed_len > out->hdr.data_bytes ||
            (u64)r->after_off + r->managed_len > out->hdr.data_bytes) {
            return -22;
        }
        if (out->persistent) {
            if (r->flags & ~PB_FLASH_SEC_F_GATE) return -95;
            for (u32 k=0; k<sizeof(pb_native_guards)/sizeof(*pb_native_guards); k++)
                if (r->device==pb_native_guards[k].dev && r->dev_offset==pb_native_guards[k].offset)
                    return -16;
            const u8 *pool = base + out->hdr.data_off;
            if (!pb_memeq(pool+r->before_off,pool+r->after_off,r->managed_len)) ++changes;
        }
        /* Never permit any feature package to touch PowerBox's 13 shared base resident sectors */
        if (pb_flash_collides_base(r->device, r->dev_offset)) return -16;
        /* Validate optional volatile byte stride (e.g., ext2 inode timestamps [8, 20) @ stride 256) */
        if (r->flags & PB_FLASH_SEC_F_VOLATILE) {
            u32 v_off = r->reserved & 0xFFu;
            u32 v_len = (r->reserved >> 8) & 0xFFu;
            u32 v_stride = (r->reserved >> 16) & 0xFFFFu;
            if (v_stride == 0u) v_stride = 512u;
            if (!v_len || v_stride > 512u || (512u % v_stride) != 0u || v_off + v_len > v_stride) return -22;
            for (u32 base_off = 0u; base_off < 512u; base_off += v_stride) {
                for (u32 k = 0u; k < v_len; ++k) {
                    u32 pos = base_off + v_off + k;
                    if ((r->mask[pos >> 3] >> (pos & 7u)) & 1u) return -22;
                }
            }
        } else if (r->reserved != 0u) {
            return -22;
        }
        /* Refuse duplicate (device, dev_offset) within the same transaction */
        for (u32 j = 0; j < i; ++j) {
            if (recs[j].device == r->device && recs[j].dev_offset == r->dev_offset) return -22;
        }
    }

    if (out->persistent && !changes) return -22;
    out->recs = recs;
    out->pool = base + out->hdr.data_off;
    return 0;
}

static int pb_flash_sec_identical(const struct pb_flash_sec_rec *a, const u8 *pool_a,
                                  const struct pb_flash_sec_rec *b, const u8 *pool_b) {
    if (a->device != b->device || a->dev_offset != b->dev_offset) return 0;
    if (a->managed_len != b->managed_len) return 0;
    if ((a->flags & PB_FLASH_SEC_F_VOLATILE) != (b->flags & PB_FLASH_SEC_F_VOLATILE)) return 0;
    if (a->reserved != b->reserved) return 0;
    if (!pb_memeq(a->mask, b->mask, 64u)) return 0;
    if (!pb_memeq(a->unmanaged_sha256, b->unmanaged_sha256, 32u)) return 0;
    if (!pb_memeq(pool_a + a->before_off, pool_b + b->before_off, a->managed_len)) return 0;
    if (!pb_memeq(pool_a + a->after_off, pool_b + b->after_off, a->managed_len)) return 0;
    return 1;
}

static int pb_flash_masks_disjoint(const u8 a[64], const u8 b[64]) {
    for (u32 i = 0; i < 64u; ++i) if (a[i] & b[i]) return 0;
    return 1;
}

static int pb_flash_sector_held_by_other(const char *self_app_id, const struct pb_flash_sec_rec *rec) {
    for (u32 a = 0; a < g_app_count; ++a) {
        if (!g_apps[a].used) continue;
        if (self_app_id && pb_streq(g_apps[a].man.app_id, self_app_id, 32)) continue;
        if (!(g_apps[a].hdr.flags & PB_PKG_FLAG_HAS_FLASH_TX)) continue;
        struct pb_flash_tx_view other;
        if (pb_flash_tx_view_init(g_apps[a].pkg_map, g_apps[a].pkg_bytes, &g_apps[a].hdr, &g_apps[a].man, &other) != 0)
            continue;
        for (u32 j = 0; j < other.hdr.sector_count; ++j) {
            if (other.recs[j].device == rec->device && other.recs[j].dev_offset == rec->dev_offset) {
                if (!(rec->flags & PB_FLASH_SEC_F_VOLATILE) && !(other.recs[j].flags & PB_FLASH_SEC_F_VOLATILE) &&
                    pb_flash_masks_disjoint(rec->mask, other.recs[j].mask)) continue;
                return 1;
            }
        }
    }
    return 0;
}

static int pb_flash_view_contains_sec(const struct pb_flash_tx_view *v, const struct pb_flash_sec_rec *r,
                                      const u8 *r_pool) {
    if (!v || !v->recs || !r || !r_pool) return 0;
    for (u32 i = 0; i < v->hdr.sector_count; ++i) {
        if (pb_flash_sec_identical(&v->recs[i], v->pool, r, r_pool)) return 1;
    }
    return 0;
}

/* True iff every sector in `old_v` appears identically in `new_v` (no orphaned sectors). */
static int pb_flash_tx_is_superset(const struct pb_flash_tx_view *old_v, const struct pb_flash_tx_view *new_v) {
    if (!old_v || !new_v || !old_v->recs || !new_v->recs) return 0;
    if (new_v->hdr.sector_count < old_v->hdr.sector_count) return 0;
    for (u32 j = 0; j < old_v->hdr.sector_count; ++j) {
        if (!pb_flash_view_contains_sec(new_v, &old_v->recs[j], old_v->pool)) return 0;
    }
    return 1;
}

/* Refuse incompatible sector overlaps between candidate flash_tx and already-installed apps.
 * Co-owned PB_FLASH_SEC_F_SHARED sectors with byte-identical guard/before/after are allowed. */
static long pb_flash_tx_check_app_conflicts(const struct pb_flash_tx_view *cand, const char *cand_app_id) {
    if (!cand || !cand->recs) return 0;
    for (u32 a = 0; a < g_app_count; ++a) {
        if (!g_apps[a].used) continue;
        if (cand_app_id && pb_streq(g_apps[a].man.app_id, cand_app_id, 32)) continue;
        if (!(g_apps[a].hdr.flags & PB_PKG_FLAG_HAS_FLASH_TX)) continue;
        struct pb_flash_tx_view other;
        if (pb_flash_tx_view_init(g_apps[a].pkg_map, g_apps[a].pkg_bytes, &g_apps[a].hdr, &g_apps[a].man, &other) != 0)
            continue;
        for (u32 i = 0; i < cand->hdr.sector_count; ++i) {
            for (u32 j = 0; j < other.hdr.sector_count; ++j) {
                if (cand->recs[i].device == other.recs[j].device &&
                    cand->recs[i].dev_offset == other.recs[j].dev_offset) {
                    if (!(cand->recs[i].flags & PB_FLASH_SEC_F_VOLATILE) &&
                        !(other.recs[j].flags & PB_FLASH_SEC_F_VOLATILE) &&
                        pb_flash_masks_disjoint(cand->recs[i].mask, other.recs[j].mask)) continue;
                    if (cand->persistent || other.persistent) return -16;
                    int shared_ok = ((cand->recs[i].flags & PB_FLASH_SEC_F_SHARED) ||
                                     (other.recs[j].flags & PB_FLASH_SEC_F_SHARED)) &&
                                    pb_flash_sec_identical(&cand->recs[i], cand->pool, &other.recs[j], other.pool);
                    if (!shared_ok) return -16;
                }
            }
        }
    }
    return 0;
}

/* Classify one 512B sector: 0=exact stock(before), 1=exact enabled(after), -74=mismatch. */
static int pb_flash_classify_sector(const char *self_app_id, const struct pb_flash_sec_rec *r,
                                    const u8 *pool, const u8 sec[512]) {
    u8 base[512], norm[512], cur[512], dig[32];
    memcpy(base, sec, 512u);
    if (!(r->flags & PB_FLASH_SEC_F_VOLATILE)) {
        for (u32 a = 0; a < g_app_count; ++a) {
            if (!g_apps[a].used) continue;
            if (self_app_id && pb_streq(g_apps[a].man.app_id, self_app_id, 32)) continue;
            if (!(g_apps[a].hdr.flags & PB_PKG_FLAG_HAS_FLASH_TX)) continue;
            struct pb_flash_tx_view other;
            if (pb_flash_tx_view_init(g_apps[a].pkg_map, g_apps[a].pkg_bytes, &g_apps[a].hdr, &g_apps[a].man, &other) != 0)
                continue;
            for (u32 j = 0; j < other.hdr.sector_count; ++j) {
                const struct pb_flash_sec_rec *o = &other.recs[j];
                if (o->device != r->device || o->dev_offset != r->dev_offset) continue;
                if ((o->flags & PB_FLASH_SEC_F_VOLATILE) || !pb_flash_masks_disjoint(r->mask, o->mask)) continue;
                u8 ocur[512];
                u32 om = 0;
                for (u32 k = 0; k < 512u; ++k)
                    if ((o->mask[k >> 3] >> (k & 7u)) & 1u) ocur[om++] = base[k];
                if (om != o->managed_len) return -74;
                if (pb_memeq(ocur, other.pool + o->after_off, om)) {
                    u32 pm = 0;
                    for (u32 k = 0; k < 512u; ++k)
                        if ((o->mask[k >> 3] >> (k & 7u)) & 1u) base[k] = other.pool[o->before_off + pm++];
                } else if (!pb_memeq(ocur, other.pool + o->before_off, om)) {
                    return -74;
                }
            }
        }
    }
    u32 m = 0;
    for (u32 k = 0; k < 512u; ++k) {
        if ((r->mask[k >> 3] >> (k & 7u)) & 1u) {
            norm[k] = 0u;
            cur[m++] = base[k];
        } else {
            norm[k] = base[k];
        }
    }
    if (m != r->managed_len) return -74;
    if (r->flags & PB_FLASH_SEC_F_VOLATILE) {
        u32 v_off = r->reserved & 0xFFu;
        u32 v_len = (r->reserved >> 8) & 0xFFu;
        u32 v_stride = (r->reserved >> 16) & 0xFFFFu;
        if (v_stride == 0u) v_stride = 512u;
        for (u32 base_off = 0u; base_off < 512u; base_off += v_stride) {
            for (u32 k = 0u; k < v_len && base_off + v_off + k < 512u; ++k) {
                norm[base_off + v_off + k] = 0u;
            }
        }
    }
    pb_sha256_calc(norm, 512u, dig);
    if (!pb_memeq(dig, r->unmanaged_sha256, 32u)) return -74;
    if (pb_memeq(cur, pool + r->after_off, r->managed_len)) return 1;
    if (pb_memeq(cur, pool + r->before_off, r->managed_len)) return 0;
    return -74;
}

static void pb_flash_build_sector(const struct pb_flash_sec_rec *r, const u8 *pool,
                                  const u8 pre[512], int apply, u8 out[512]) {
    const u8 *want = pool + (apply ? r->after_off : r->before_off);
    u32 m = 0;
    for (u32 k = 0; k < 512u; ++k) {
        if ((r->mask[k >> 3] >> (k & 7u)) & 1u) out[k] = want[m++];
        else out[k] = pre[k];
    }
}

/* Boot-time read-only check: returns 1 iff EVERY sector in `v` is currently in exact enabled state. */
static int pb_flash_tx_probe_all_enabled(const struct pb_flash_tx_view *v, const char *self_app_id) {
    if (!v || !v->recs || !v->hdr.sector_count) return 0;
    u8 dev_used[PB_FLASH_DEV_COUNT] = {0, 0, 0};
    long fds[PB_FLASH_DEV_COUNT] = {-1, -1, -1};
    for (u32 i = 0; i < v->hdr.sector_count; ++i) dev_used[v->recs[i].device] = 1u;
    int ok = 1;
    for (u32 d = 0; d < PB_FLASH_DEV_COUNT; ++d) {
        if (!dev_used[d]) continue;
        fds[d] = pb_sc(SYS_OPENAT, AT_FDCWD, (long)pb_flash_devices[d], O_RDONLY | O_CLOEXEC, 0, 0, 0);
        if (fds[d] < 0) { ok = 0; break; }
    }
    u8 sec[512];
    for (u32 i = 0; ok && i < v->hdr.sector_count; ++i) {
        const struct pb_flash_sec_rec *r = &v->recs[i];
        if (!pb_pread_exact(fds[r->device], sec, 512u, r->dev_offset) ||
            pb_flash_classify_sector(self_app_id, r, v->pool, sec) != 1) {
            ok = 0;
        }
    }
    for (u32 d = 0; d < PB_FLASH_DEV_COUNT; ++d) {
        if (fds[d] >= 0) pb_sc(SYS_CLOSE, fds[d], 0, 0, 0, 0, 0);
    }
    return ok;
}

/* Static 128 KiB pre-image scratch buffer (only accessed while g_pb_factory_writer == 1) */
static u8 g_ftx_pre[PB_FLASH_TX_MAX_SECTORS][512];

/* Core locked transaction runner (caller MUST hold g_pb_factory_writer). */
static long pb_flash_tx_run_locked_ext(const char *app_id, const struct pb_flash_tx_view *v,
                                       int apply, int dry_run, u32 inject_fail_at,
                                       int force_revert_shared,
                                       struct pb_flash_tx_result *out) {
    struct pb_flash_tx_result res;
    memset(&res, 0, sizeof(res));
    if (!v || !v->recs || !v->hdr.sector_count || v->hdr.sector_count > PB_FLASH_TX_MAX_SECTORS) {
        res.err = -22;
        if (out) *out = res;
        return res.err;
    }

    if (v->persistent && !pb_persistent_structure()) {
        res.err = -74;
        if (out) *out = res;
        return res.err;
    }
    if (!(v->recover && dry_run) && pb_sc(SYS_FACCESSAT,AT_FDCWD,(long)"/setting/pb/flash_tx.bin",0,0,0,0) != -2) {
        res.err = PB_ERR_UNCERTAIN;
        if (out) *out = res;
        return res.err;
    }
    u32 cnt = v->hdr.sector_count;
    u8 dev_used[PB_FLASH_DEV_COUNT] = {0, 0, 0};
    long fds[PB_FLASH_DEV_COUNT] = {-1, -1, -1};
    for (u32 i = 0; i < cnt; ++i) dev_used[v->recs[i].device] = 1u;

    long open_flags = (dry_run ? O_RDONLY : PB_O_RDWR) | O_CLOEXEC;
    for (u32 d = 0; d < PB_FLASH_DEV_COUNT; ++d) {
        if (!dev_used[d]) continue;
        fds[d] = pb_sc(SYS_OPENAT, AT_FDCWD, (long)pb_flash_devices[d], open_flags, 0, 0, 0);
        if (fds[d] < 0) {
            res.err = fds[d];
            goto cleanup;
        }
    }
    res.block_access_ok = 1;

    struct pb_flash_tx_view old_v;
    memset(&old_v, 0, sizeof(old_v));
    int have_old = 0;
    if (v->upgrade) {
        if (!v->persistent || v->recover || force_revert_shared) {
            res.err = -22;
            goto cleanup;
        }
        for (u32 a = 0; a < g_app_count; ++a) {
            if (!g_apps[a].used || !(g_apps[a].hdr.flags & PB_PKG_FLAG_HAS_FLASH_TX)) continue;
            if (!app_id || !pb_streq(g_apps[a].man.app_id, app_id, 32)) continue;
            if (pb_flash_tx_view_init(g_apps[a].pkg_map, g_apps[a].pkg_bytes,
                                      &g_apps[a].hdr, &g_apps[a].man, &old_v) == 0 &&
                pb_flash_tx_is_superset(&old_v, v)) {
                have_old = 1;
            }
            break;
        }
        if (!have_old) {
            res.err = -16;
            goto cleanup;
        }
    }

    /* Phase 1: Fresh read & full guard check BEFORE any write */
    static u8 cur_state[PB_FLASH_TX_MAX_SECTORS];
    static u8 held_other[PB_FLASH_TX_MAX_SECTORS];
    u32 n_enabled = 0, n_disabled = 0, n_excl_enabled = 0, n_revert_target = 0;
    u32 n_old_disabled = 0, n_new_enabled = 0;
    for (u32 i = 0; i < cnt; ++i) {
        const struct pb_flash_sec_rec *r = &v->recs[i];
        if (!pb_pread_exact(fds[r->device], g_ftx_pre[i], 512u, r->dev_offset)) {
            res.failed_sector = i;
            res.err = -5;
            goto cleanup;
        }
        int cls = pb_flash_classify_sector(app_id, r, v->pool, g_ftx_pre[i]);
        if (cls < 0) {
            res.failed_sector = i;
            res.err = cls;
            goto cleanup;
        }
        /* A read-only record must pass classification, including the entire
         * unmanaged hash. It is neither enabled nor disabled for ownership. */
        if (v->persistent && pb_memeq(v->pool+r->before_off,v->pool+r->after_off,r->managed_len)) {
            cur_state[i] = apply ? 1u : 0u;
            held_other[i] = 0;
            n_enabled++;
            res.sectors_checked++;
            continue;
        }
        cur_state[i] = (u8)cls;
        int in_old = have_old && pb_flash_view_contains_sec(&old_v, r, v->pool);
        held_other[i] = (!force_revert_shared && (pb_flash_sector_held_by_other(app_id, r) || (!apply && in_old))) ? 1u : 0u;
        if (have_old) {
            if (in_old) { if (!cls) n_old_disabled++; }
            else if (cls && !held_other[i]) { n_new_enabled++; }
        }
        if (cls) {
            n_enabled++;
            if (!held_other[i]) n_excl_enabled++;
            if (!held_other[i]) n_revert_target++;
        } else {
            n_disabled++;
        }
        res.sectors_checked++;
    }

    if (v->recover) {
        /* Only the signed original operation's ordered prefix can be undone.
         * Inverse order also makes interruption of recovery resumable. */
        int gap=0;
        if (!v->persistent || force_revert_shared) { res.err=-74; goto cleanup; }
        for (u32 pass=0; pass<2; pass++) {
            for (u32 i=0; i<cnt; i++) {
                const struct pb_flash_sec_rec *r=&v->recs[i];
                if (!!(r->flags & PB_FLASH_SEC_F_GATE)!=(apply ? pass==0 : pass==1)) continue;
                if (pb_memeq(v->pool+r->before_off,v->pool+r->after_off,r->managed_len)) continue;
                if (held_other[i] || (gap && cur_state[i]!=apply)) { res.err=-74; goto cleanup; }
                if (cur_state[i]==apply) gap=1;
            }
        }
    } else if (v->upgrade) {
        /* In-place upgrade: every old sector must already be enabled, and on apply
         * every newly added exclusive sector must be stock (0). */
        if (n_old_disabled > 0u || (apply && n_new_enabled > 0u)) {
            res.err = -16;
            goto cleanup;
        }
    } else if (v->persistent && ((apply && n_excl_enabled) || (!apply && n_disabled))) {
        res.err = -16;
        goto cleanup;
    }
    if (apply) {
        res.sectors_already = n_enabled;
        res.sectors_to_write = n_disabled;
        /* On apply, refuse half-applied mixed state on exclusive sectors (shared sectors already
         * enabled by another co-installed app are expected and safely skipped; in-place
         * superset upgrades are validated above). */
        if (!v->recover && !v->upgrade && n_excl_enabled > 0u && n_disabled > 0u) {
            res.err = -16;
            goto cleanup;
        }
    } else {
        /* On revert/uninstall, restore enabled sectors NOT still held by another installed app! */
        res.sectors_already = cnt - n_revert_target;
        res.sectors_to_write = n_revert_target;
    }

    if (dry_run || res.sectors_to_write == 0u) {
        res.restart_required = (!dry_run && res.sectors_written > 0u && (v->hdr.flags & PB_FLASH_TX_F_REBOOT)) ? 1u : 0u;
        res.err = 0;
        goto cleanup;
    }

    /* Phase 2: Persist transaction intent journal before mutating any sector */
    {
        struct {
            u8 magic[8];
            char app_id[32];
            u32 apply;
            u32 sector_count;
            u32 state; /* 1=WRITING, 2=ROLLED_BACK, 3=UNCERTAIN */
            u32 pad;
        } jl;
        memset(&jl, 0, sizeof(jl));
        memcpy(jl.magic, "PBFTXJL1", 8u);
        if (app_id) pb_strcopy(jl.app_id, app_id, sizeof(jl.app_id));
        jl.apply = (u32)(apply ? 1u : 0u);
        jl.sector_count = cnt;
        jl.state = 1u;
        (void)pb_sc(34 /* SYS_MKDIRAT */, AT_FDCWD, (long)"/setting/pb", 0755, 0, 0, 0);
        res.err = pb_write_sync("/setting/pb/flash_tx.bin", (const u8 *)&jl, sizeof(jl));
        if (res.err != 0) goto cleanup;
    }

    /* Phase 3: Compute safe write order (apply: non-gate first, gate last; revert: gate first, non-gate last) */
    static u32 order[PB_FLASH_TX_MAX_SECTORS];
    u32 ord_n = 0;
    for (u32 pass = 0; pass < 2u; ++pass) {
        int want_gate = apply ? (pass == 1u) : (pass == 0u);
        for (u32 index=0; index<cnt; ++index) {
            u32 i=v->recover ? cnt-1-index : index;
            int is_gate = (v->recs[i].flags & PB_FLASH_SEC_F_GATE) != 0;
            if (is_gate != want_gate) continue;
            if (apply && cur_state[i] == 1u) continue;
            if (!apply && (cur_state[i] == 0u || held_other[i])) continue;
            order[ord_n++] = i;
        }
    }

    static u32 written_indices[PB_FLASH_TX_MAX_SECTORS];
    u32 written_n = 0;
    u8 target[512], verify[512];

    for (u32 step = 0; step < ord_n; ++step) {
        u32 idx = order[step];
        const struct pb_flash_sec_rec *r = &v->recs[idx];
        pb_flash_build_sector(r, v->pool, g_ftx_pre[idx], apply, target);

        int sim_fail = (inject_fail_at > 0u && (step + 1u) == inject_fail_at);
        int ok = 0;
        if (!sim_fail) {
            ok = pb_pwrite_exact(fds[r->device], target, 512u, r->dev_offset) &&
                 pb_sc(SYS_FSYNC, fds[r->device], 0, 0, 0, 0, 0) == 0 &&
                 pb_pread_exact(fds[r->device], verify, 512u, r->dev_offset) &&
                 pb_memeq(verify, target, 512u);
        }
        if (!ok) {
            /* Phase 4: Automatic reverse rollback of EVERY written sector + independent readback! */
            res.failed_sector = idx;
            res.rollback_attempted = 1u;
            int rb_ok = 1;
            /* Also restore current sector `idx` in case pwrite partially succeeded before fsync/readback */
            if (!sim_fail) {
                if (!pb_pwrite_exact(fds[r->device], g_ftx_pre[idx], 512u, r->dev_offset) ||
                    pb_sc(SYS_FSYNC, fds[r->device], 0, 0, 0, 0, 0) != 0 ||
                    !pb_pread_exact(fds[r->device], verify, 512u, r->dev_offset) ||
                    !pb_memeq(verify, g_ftx_pre[idx], 512u)) {
                    rb_ok = 0;
                }
            }
            for (u32 rb = written_n; rb > 0u; --rb) {
                u32 ridx = written_indices[rb - 1u];
                const struct pb_flash_sec_rec *rr = &v->recs[ridx];
                if (!pb_pwrite_exact(fds[rr->device], g_ftx_pre[ridx], 512u, rr->dev_offset) ||
                    pb_sc(SYS_FSYNC, fds[rr->device], 0, 0, 0, 0, 0) != 0 ||
                    !pb_pread_exact(fds[rr->device], verify, 512u, rr->dev_offset) ||
                    !pb_memeq(verify, g_ftx_pre[ridx], 512u)) {
                    rb_ok = 0;
                }
            }
            res.rollback_verified = rb_ok ? 1u : 0u;
            res.sectors_written = 0u;
            res.err = -5;
            if (!rb_ok) res.err = PB_ERR_UNCERTAIN;
            if (rb_ok) {
                if (pb_sc(35 /* SYS_UNLINKAT */, AT_FDCWD, (long)"/setting/pb/flash_tx.bin", 0, 0, 0, 0)) {
        res.err = PB_ERR_UNCERTAIN;
        res.rollback_verified = 0;
        goto cleanup;
    }
            }
            goto cleanup;
        }
        written_indices[written_n++] = idx;
        res.sectors_written++;
    }

    /* Transaction cleanly completed & independently verified -> close journal */
    if (pb_sc(35 /* SYS_UNLINKAT */, AT_FDCWD, (long)"/setting/pb/flash_tx.bin", 0, 0, 0, 0)) {
        res.err = PB_ERR_UNCERTAIN;
        res.rollback_verified = 0;
        goto cleanup;
    }
    res.restart_required = (res.sectors_written > 0u && (v->hdr.flags & PB_FLASH_TX_F_REBOOT)) ? 1u : 0u;
    res.err = 0;

cleanup:
    for (u32 d = 0; d < PB_FLASH_DEV_COUNT; ++d) {
        if (fds[d] >= 0) pb_sc(SYS_CLOSE, fds[d], 0, 0, 0, 0, 0);
    }
    if (out) *out = res;
    return res.err;
}

static long pb_flash_tx_run_locked(const char *app_id, const struct pb_flash_tx_view *v,
                                   int apply, int dry_run, u32 inject_fail_at,
                                   struct pb_flash_tx_result *out) {
    return pb_flash_tx_run_locked_ext(app_id, v, apply, dry_run, inject_fail_at, 0, out);
}

static long pb_flash_tx_run(const char *app_id, const struct pb_flash_tx_view *v,
                            int apply, int dry_run, u32 inject_fail_at,
                            struct pb_flash_tx_result *out) {
    u32 expected = 0;
    if (!__atomic_compare_exchange_n(&g_pb_factory_writer, &expected, 1u, 0,
                                     __ATOMIC_ACQUIRE, __ATOMIC_RELAXED)) {
        if (out) *out = (struct pb_flash_tx_result){.err = -16};
        return -16;
    }
    long rc = pb_flash_tx_run_locked(app_id, v, apply, dry_run, inject_fail_at, out);
    __atomic_store_n(&g_pb_factory_writer, 0u, __ATOMIC_RELEASE);
    return rc;
}

#endif /* PB_FLASH_TX_H */
