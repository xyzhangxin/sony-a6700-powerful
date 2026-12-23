/* PowerBox v2 3-Stage Atomic Factory Uninstall Engine with Failure Rollback.
 *
 * Shared by BOTH Web Console (POST /api/system/factory-uninstall) & Camera Menu (0x23F5):
 *   Stage 1 (Pre-flight & Snapshot): Verify O_RDWR & all 13 resident sectors (unmanaged_sha256
 *            + enabled/disabled hash) BEFORE any write; persist /setting/pb/uninstall_tx.bin.
 *   Stage 2 (Reverse-Dependency Feature Removal): Remove installed .pb modules in reverse
 *            dependency order with independent readback; on failure, roll back removed .pb files
 *            and re-verify without touching the 13 base sectors!
 *   Stage 3 (Base Restore -> Final File Cleanup): Restore 2 boot_entry 4B hooks FIRST + fsync
 *            + readback, zero 11 padding sectors + fsync + readback (stock_boot_restored=1),
 *            then remove /setting/fl23 & remaining /setting/pb/ files. Once stock boot path is
 *            restored, NEVER roll back to PowerBox if final file cleanup fails — preserve bootable
 *            stock state and report remaining files explicitly!
 */
#ifndef PB_FACTORY_H
#define PB_FACTORY_H

#define PB_AT_REMOVEDIR 0x200L

struct pb_factory_result {
    u32 block_access_ok;
    u32 sectors_checked;
    u32 sectors_restored;
    u32 sectors_already_stock;
    u32 feature_sectors_restored;
    u32 apps_removed;
    u32 files_removed;
    u32 remaining_files;
    u32 stock_boot_restored;
    u32 rollback_attempted;
    u32 rollback_verified;
    u32 failed_stage;   /* 0=none, 1=preflight, 2=feature_remove, 3=base_or_cleanup */
    u32 failed_sector;
    i64 err;
};

enum pb_factory_step {
    PB_FACTORY_CHECK,
    PB_FACTORY_REMOVE_FEATURES,
    PB_FACTORY_RESTORE_BOOT,
    PB_FACTORY_CLEAN_FILES,
    PB_FACTORY_ROLLBACK_FEATURES
};
typedef void (*pb_factory_progress)(void *, enum pb_factory_step);

static u32 g_pb_factory_uninstalled = 0;

struct pb_fac_dirent64 {
    u64 d_ino;
    i64 d_off;
    u16 d_reclen;
    u8  d_type;
    char d_name[];
};

static u32 pb_unlink_dir_children(const char *dir_path, u32 *fail_cnt) {
    u32 removed = 0;
    long dfd = pb_sc(SYS_OPENAT, AT_FDCWD, (long)dir_path, O_RDONLY | O_DIRECTORY | O_CLOEXEC, 0, 0, 0);
    if (dfd < 0) return 0;
    u8 dbuf[1024];
    char child[192];
    for (u32 iter = 0; iter < 64u; ++iter) {
        long n = pb_sc(SYS_GETDENTS64, dfd, (long)dbuf, sizeof(dbuf), 0, 0, 0);
        if (n <= 0) break;
        u32 pos = 0;
        while (pos < (u32)n) {
            const struct pb_fac_dirent64 *de = (const struct pb_fac_dirent64 *)(dbuf + pos);
            if (!de->d_reclen || pos + de->d_reclen > (u32)n) break;
            if (!(de->d_name[0] == '.' && (de->d_name[1] == 0 || (de->d_name[1] == '.' && de->d_name[2] == 0)))) {
                u32 at = 0;
                for (u32 k = 0; dir_path[k] && at + 2u < sizeof(child); ++k) child[at++] = dir_path[k];
                child[at++] = '/';
                for (u32 k = 0; de->d_name[k] && at + 1u < sizeof(child); ++k) child[at++] = de->d_name[k];
                child[at] = 0;
                long urc = pb_sc(35 /* SYS_UNLINKAT */, AT_FDCWD, (long)child, 0, 0, 0, 0);
                if (urc == 0) {
                    removed++;
                } else {
                    removed += pb_unlink_dir_children(child, fail_cnt);
                    long rrc = pb_sc(35, AT_FDCWD, (long)child, PB_AT_REMOVEDIR, 0, 0, 0);
                    if (rrc != 0 && rrc != -2 && fail_cnt) (*fail_cnt)++;
                }
            }
            pos += de->d_reclen;
        }
    }
    pb_sc(SYS_CLOSE, dfd, 0, 0, 0, 0, 0);
    return removed;
}

static void pb_fac_make_app_path(char out[128], const char *pfx, const char *aid, const char *sfx) {
    u32 at = 0;
    for (u32 k = 0; pfx[k] && at + 1u < 128u; ++k) out[at++] = pfx[k];
    for (u32 k = 0; aid[k] && at + 1u < 128u; ++k) out[at++] = aid[k];
    for (u32 k = 0; sfx[k] && at + 1u < 128u; ++k) out[at++] = sfx[k];
    out[at] = 0;
}

static long pb_factory_run(int dry_run, int keep_assets, u32 inject_fail_stage,
                           struct pb_factory_result *out, pb_factory_progress progress, void *context) {
    struct pb_factory_result res;
    memset(&res, 0, sizeof(res));

    if (progress) progress(context, PB_FACTORY_CHECK);
#if PB_GUARDED_LIFECYCLE
    long guard_rc = pb_guard_all_removable();
    if (guard_rc) {
        if (out) *out = (struct pb_factory_result){.failed_stage = 1, .err = guard_rc};
        return guard_rc;
    }
#endif
    long open_flags = (dry_run ? O_RDONLY : PB_O_RDWR) | O_CLOEXEC;
    long fds[2] = {-1, -1};
    for (u32 d = 0; d < 2u; ++d) {
        fds[d] = pb_sc(SYS_OPENAT, AT_FDCWD, (long)pb_factory_devices[d], open_flags, 0, 0, 0);
        if (fds[d] < 0) {
            res.failed_stage = 1;
            res.err = fds[d];
            if (fds[0] >= 0) pb_sc(SYS_CLOSE, fds[0], 0, 0, 0, 0, 0);
            if (out) *out = res;
            return res.err;
        }
    }
    res.block_access_ok = 1;

    /* Stage 1: Pre-flight verify ALL 13 resident sectors BEFORE a single byte is written */
    static u8 sec_pre[PB_FACTORY_SECTOR_COUNT][512];
    u8 sec_is_enabled[PB_FACTORY_SECTOR_COUNT];
    u8 norm[512], dig[32];

    for (u32 i = 0; i < PB_FACTORY_SECTOR_COUNT; ++i) {
        const struct pb_factory_sector *s = &pb_factory_sectors[i];
        if (!pb_pread_exact(fds[s->device], sec_pre[i], 512u, s->dev_offset)) {
            res.failed_stage = 1;
            res.failed_sector = i;
            res.err = -5;
            goto cleanup;
        }
        memcpy(norm, sec_pre[i], 512u);
        for (u32 k = 0; k < s->edit_len; ++k) norm[s->edit_offset + k] = 0;
        pb_sha256_calc(norm, 512u, dig);
        if (!pb_memeq(dig, s->unmanaged_sha256, 32u)) {
            res.failed_stage = 1;
            res.failed_sector = i;
            res.err = -74;
            goto cleanup;
        }
        pb_sha256_calc(sec_pre[i] + s->edit_offset, s->edit_len, dig);
        if (pb_memeq(dig, s->enabled_sha256, 32u)) {
            sec_is_enabled[i] = 1;
        } else if (pb_memeq(dig, s->disabled_sha256, 32u)) {
            sec_is_enabled[i] = 0;
        } else {
            res.failed_stage = 1;
            res.failed_sector = i;
            res.err = -74;
            goto cleanup;
        }
        res.sectors_checked++;
    }

    {
        /* Also preflight any installed feature package with declarative flash_tx sectors */
        for (u32 i = 0; i < g_app_count; ++i) {
            if (!g_apps[i].used || !(g_apps[i].hdr.flags & PB_PKG_FLAG_HAS_FLASH_TX)) continue;
            struct pb_flash_tx_view fv;
            struct pb_flash_tx_result fres_i;
            long vrc = pb_flash_tx_view_init(g_apps[i].pkg_map, g_apps[i].pkg_bytes, &g_apps[i].hdr, &g_apps[i].man, &fv);
            if (!vrc) vrc = pb_flash_tx_check_app_conflicts(&fv,g_apps[i].man.app_id);
            if (vrc != 0 || pb_flash_tx_run_locked(g_apps[i].man.app_id, &fv, 0, 1, 0, &fres_i) != 0) {
                res.failed_stage = 1;
                res.err = vrc ? vrc : fres_i.err;
                goto cleanup;
            }
        }
    }
    if (dry_run) {
        for (u32 i = 0; i < PB_FACTORY_SECTOR_COUNT; ++i) {
            if (!sec_is_enabled[i]) res.sectors_already_stock++;
        }
        res.err = 0;
        goto cleanup;
    }

    /* Persist pre-state journal before mutating anything */
    {
        u64 tx_hdr[4] = { 0x3130585446425000ULL /* PBFXT01 */, g_app_count, PB_FACTORY_SECTOR_COUNT, (u64)keep_assets };
        (void)pb_sc(34, AT_FDCWD, (long)"/setting/pb", 0755, 0, 0, 0);
        (void)pb_sc(34, AT_FDCWD, (long)"/setting/pb/staging", 0755, 0, 0, 0);
        res.err = pb_write_sync("/setting/pb/uninstall_tx.bin", (const u8 *)tx_hdr, sizeof(tx_hdr));
        if (res.err) {
            res.failed_stage = 1;
            goto cleanup;
        }
    }

    /* Stage 2: Reverse-dependency feature removal with undo backup + independent readback */
    if (progress) progress(context, PB_FACTORY_REMOVE_FEATURES);
    u32 rem_order[PB_MAX_APPS];
    u8 picked[PB_MAX_APPS];
    u32 rem_n = 0;
    memset(picked, 0, sizeof(picked));
    for (u32 pass = 0; pass < g_app_count; ++pass) {
        int chosen = -1;
        for (u32 i = 0; i < g_app_count; ++i) {
            if (!g_apps[i].used || picked[i]) continue;
            /* Only remove app `i` if no remaining unpicked app depends on `i` */
            int has_dependent = 0;
            for (u32 j = 0; j < g_app_count; ++j) {
                if (!g_apps[j].used || picked[j] || j == i) continue;
                const struct pb_dep_desc *deps = app_deps(&g_apps[j]);
                for (u32 d = 0; d < g_apps[j].man.dep_count; ++d) {
                    if (deps[d].kind == PB_DEP_REQUIRES &&
                        pb_streq(deps[d].target_app_id, g_apps[i].man.app_id, 32)) {
                        has_dependent = 1;
                        break;
                    }
                }
                if (has_dependent) break;
            }
            if (!has_dependent) { chosen = (int)i; break; }
        }
        if (chosen < 0) {
            for (u32 i = 0; i < g_app_count; ++i) {
                if (g_apps[i].used && !picked[i]) { chosen = (int)i; break; }
            }
        }
        if (chosen < 0) break;
        picked[chosen] = 1;
        rem_order[rem_n++] = (u32)chosen;
    }

    char apath[128], bpath[128];
    u8 reverted_flash[PB_MAX_APPS];
    memset(reverted_flash, 0, sizeof(reverted_flash));
    for (u32 k = 0; k < rem_n; ++k) {
        u32 idx = rem_order[k];
        /* If this feature owns declarative flash sectors (e.g. FL23 55 sectors), revert them FIRST! */
        long ftx_rc = 0;
        if (g_apps[idx].hdr.flags & PB_PKG_FLAG_HAS_FLASH_TX) {
            struct pb_flash_tx_view fv;
            struct pb_flash_tx_result fres_i;
            ftx_rc = pb_flash_tx_view_init(g_apps[idx].pkg_map, g_apps[idx].pkg_bytes,
                                           &g_apps[idx].hdr, &g_apps[idx].man, &fv);
            if (ftx_rc == 0) {
                ftx_rc = pb_flash_tx_run_locked_ext(g_apps[idx].man.app_id, &fv, 0 /* revert */, 0, 0, 1 /* force_revert_shared */, &fres_i);
                if (ftx_rc == 0 && fres_i.sectors_written > 0u) {
                    reverted_flash[k] = 1u;
                    res.feature_sectors_restored += fres_i.sectors_written;
                }
            }
        }

        pb_fac_make_app_path(apath, "/setting/pb/apps/", g_apps[idx].man.app_id, ".pb");
        pb_fac_make_app_path(bpath, "/setting/pb/staging/undo_", g_apps[idx].man.app_id, ".pb");
        int had_file = pb_file_exists(apath);
        long mrc = 0;
        if (ftx_rc == 0 && had_file) {
            /* Move to staging undo slot first (atomic preimage preservation) */
            mrc = pb_sc(SYS_RENAMEAT, AT_FDCWD, (long)apath, AT_FDCWD, (long)bpath, 0, 0);
        }
        int sim_fail = (inject_fail_stage == 2u && k == rem_n - 1u);
#if PB_GUARDED_LIFECYCLE
        /* Keep the existing undo chain reachable through the last cleanup.
         * A plugin can reject a now-stale observation in its final callback. */
        long cleanup_rc = 0;
        if (k + 1u == rem_n && !keep_assets && !ftx_rc && !mrc && !sim_fail &&
            (!had_file || !pb_file_exists(apath))) {
            for (u32 j = 0; j < rem_n; j++) {
                struct pb_loaded_app *a = &g_apps[rem_order[j]];
                if (!(a->hdr.flags & PB_PKG_FLAG_RESOURCE_OPS)) continue;
                struct pb_resource_request r = {.version=PB_RESOURCE_ABI, .action=PB_RESOURCE_CLEANUP};
                cleanup_rc = pb_resource_call(a, &r);
                if (cleanup_rc) break;
            }
        }
        if (cleanup_rc) sim_fail = 1;
#endif
        if (ftx_rc != 0 || (had_file && (mrc != 0 || pb_file_exists(apath))) || sim_fail) {
            /* Stage 2 failure -> roll back all moved apps & reverted flash sectors and re-verify! */
            if (progress) progress(context, PB_FACTORY_ROLLBACK_FEATURES);
            res.failed_stage = 2;
            res.rollback_attempted = 1;
            int all_ok = 1;
            u32 limit = (ftx_rc == 0) ? (k + 1u) : k;
            for (u32 r = limit; r > 0u; --r) {
                u32 rk = r - 1u;
                u32 ridx = rem_order[rk];
                pb_fac_make_app_path(apath, "/setting/pb/apps/", g_apps[ridx].man.app_id, ".pb");
                pb_fac_make_app_path(bpath, "/setting/pb/staging/undo_", g_apps[ridx].man.app_id, ".pb");
                if (!(rk == k && mrc) && pb_file_exists(bpath)) {
                    if (pb_sc(SYS_RENAMEAT, AT_FDCWD, (long)bpath, AT_FDCWD, (long)apath, 0, 0) != 0 ||
                        !pb_file_exists(apath)) {
                        all_ok = 0;
                    }
                }
                if (pb_persistent(&g_apps[ridx]) && !pb_persistent_owner(&g_apps[ridx])) {
                    all_ok = 0;
                    continue;
                }
                if (reverted_flash[rk]) {
                    struct pb_flash_tx_view rfv;
                    struct pb_flash_tx_result rfres;
                    if (pb_flash_tx_view_init(g_apps[ridx].pkg_map, g_apps[ridx].pkg_bytes,
                                              &g_apps[ridx].hdr, &g_apps[ridx].man, &rfv) != 0 ||
                        pb_flash_tx_run_locked(g_apps[ridx].man.app_id, &rfv, 1 /* re-apply */, 0, 0, &rfres) != 0) {
                        all_ok = 0;
                    }
                }
            }
            if (pb_sc(SYS_FACCESSAT,AT_FDCWD,(long)"/setting/pb/flash_tx.bin",0,0,0,0) != -2) all_ok = 0;
            if (all_ok && pb_sc(35,AT_FDCWD,(long)"/setting/pb/uninstall_tx.bin",0,0,0,0)) all_ok = 0;
            if (!all_ok) g_guard_inventory_unknown = 1;
            res.rollback_verified = all_ok ? 1u : 0u;
            res.feature_sectors_restored = 0u;
            res.err = ftx_rc ? ftx_rc : -5;
#if PB_GUARDED_LIFECYCLE
            if (cleanup_rc) res.err = cleanup_rc < 0 ? cleanup_rc : -71;
#endif
            if (!all_ok) res.err = PB_ERR_UNCERTAIN;
            else res.apps_removed = res.files_removed = 0;
            goto cleanup;
        }
        if (had_file) {
            res.apps_removed++;
            res.files_removed++;
        }
    }

#if !PB_GUARDED_LIFECYCLE
    /* Package-owned legacy/private resources are cleaned before core removal. */
    if(!keep_assets){
        for(u32 k=0;k<rem_n;k++){
            struct pb_loaded_app *a=&g_apps[rem_order[k]];
            if(!(a->hdr.flags&PB_PKG_FLAG_RESOURCE_OPS))continue;
            struct pb_resource_request r={.version=PB_RESOURCE_ABI,.action=PB_RESOURCE_CLEANUP};
            long rc=pb_resource_call(a,&r);
            if(rc){res.failed_stage=2u;res.err=rc;res.remaining_files++;goto cleanup;}
        }
    }

#endif
    /* Stage 2 succeeded: purge undo backups & optional assets (keep core/ + fl23 until Stage 3 verified) */
    for (u32 k = 0; k < rem_n; ++k) {
        pb_fac_make_app_path(bpath, "/setting/pb/staging/undo_", g_apps[rem_order[k]].man.app_id, ".pb");
        (void)pb_sc(35, AT_FDCWD, (long)bpath, 0, 0, 0, 0);
    }
    if (!keep_assets) {
        res.files_removed += pb_unlink_dir_children("/setting/pb/assets", &res.remaining_files);
    }

    /* Stage 3a: Restore 2 boot_entry 4B hooks FIRST (i=0,1), then zero 11 padding sectors (i=2..12) */
    if (progress) progress(context, PB_FACTORY_RESTORE_BOOT);
    u8 target[512], verify[512];
    for (u32 i = 0; i < PB_FACTORY_SECTOR_COUNT; ++i) {
        const struct pb_factory_sector *s = &pb_factory_sectors[i];
        if (!sec_is_enabled[i]) {
            res.sectors_already_stock++;
            continue;
        }
        memcpy(target, sec_pre[i], 512u);
        if (s->is_boot_entry) {
            for (u32 k = 0; k < 4u; ++k) target[s->edit_offset + k] = s->stock4[k];
        } else {
            for (u32 k = 0; k < s->edit_len; ++k) target[s->edit_offset + k] = 0;
        }
        if (!pb_pwrite_exact(fds[s->device], target, 512u, s->dev_offset) ||
            pb_sc(SYS_FSYNC, fds[s->device], 0, 0, 0, 0, 0) != 0 ||
            !pb_pread_exact(fds[s->device], verify, 512u, s->dev_offset) ||
            !pb_memeq(verify, target, 512u)) {
            res.failed_stage = 3;
            res.failed_sector = i;
            res.err = -5;
            goto cleanup;
        }
        res.sectors_restored++;
    }
    /* Stock boot path is now 100% restored & independently verified -> NEVER roll back from here! */
    res.stock_boot_restored = 1;

    /* Stage 3b: Final cleanup of /setting/fl23 and remaining /setting/pb/ components */
    if (progress) progress(context, PB_FACTORY_CLEAN_FILES);
    if (inject_fail_stage == 3u) {
        /* Simulated file-cleanup failure AFTER stock boot path is already restored */
        res.remaining_files++;
        res.failed_stage = 3;
        g_pb_factory_uninstalled = 1;
        res.err = -5;
        goto cleanup;
    }

    static const char *const pb_final_files[] = {
        PB_OWNER_PATH,
        "/setting/fl23.tmp", "/setting/fl23",
        "/setting/pb/config.a", "/setting/pb/config.b", "/setting/pb/schedule.pbs",
        "/setting/pb/pending.log", "/setting/pb/l1_streak", "/setting/pb/boot.log",
        "/setting/pb/wifi_session.txt", "/setting/pb/uninstall_tx.bin",
    };
    for (u32 k = 0; k < sizeof(pb_final_files) / sizeof(pb_final_files[0]); ++k) {
        long urc = pb_sc(35, AT_FDCWD, (long)pb_final_files[k], 0, 0, 0, 0);
        if (urc == 0) res.files_removed++;
        else if (urc != -2) res.remaining_files++;
    }
    res.files_removed += pb_unlink_dir_children("/setting/pb/core", &res.remaining_files);
    res.files_removed += pb_unlink_dir_children("/setting/pb/staging", &res.remaining_files);
    res.files_removed += pb_unlink_dir_children("/setting/pb/apps", &res.remaining_files);

    g_pb_factory_uninstalled = 1;
    res.err = res.remaining_files ? -5 : 0;
    if (res.remaining_files) res.failed_stage = 3;

cleanup:
    if (fds[0] >= 0) pb_sc(SYS_CLOSE, fds[0], 0, 0, 0, 0, 0);
    if (fds[1] >= 0) pb_sc(SYS_CLOSE, fds[1], 0, 0, 0, 0, 0);
    if (out) *out = res;
    return res.err;
}

static long pb_factory_uninstall_observed(int dry_run, int keep_assets, u32 inject_fail_stage,
                                          struct pb_factory_result *out, pb_factory_progress progress,
                                          void *context) {
#if PB_GUARDED_LIFECYCLE
    if (out) *out = (struct pb_factory_result){.failed_stage = 1, .err = -16};
    PB_GUARD_SCOPE_IF(1);
#endif
    u32 expected = 0;
    if (!__atomic_compare_exchange_n(&g_pb_factory_writer, &expected, 1u, 0,
                                     __ATOMIC_ACQUIRE, __ATOMIC_RELAXED)) {
        if (out) *out = (struct pb_factory_result){.failed_stage = 1, .err = -16};
        return -16;
    }
    long rc = pb_factory_run(dry_run, keep_assets, inject_fail_stage, out, progress, context);
    __atomic_store_n(&g_pb_factory_writer, 0u, __ATOMIC_RELEASE);
    return rc;
}

static long pb_factory_uninstall_ext(int dry_run, int keep_assets, u32 inject_fail_stage,
                                     struct pb_factory_result *out) {
    return pb_factory_uninstall_observed(dry_run, keep_assets, inject_fail_stage, out, 0, 0);
}

static long pb_factory_uninstall(int dry_run, int keep_assets, struct pb_factory_result *out) {
    return pb_factory_uninstall_ext(dry_run, keep_assets, 0u, out);
}

#endif
