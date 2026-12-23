/* Isolated candidate. A durable signed package spans the sector journal and
 * owner rename/unlink. Do not perform recovery as part of startup or retry. */
struct pb_native_tx {
    const u8 *blob;
    u64 bytes;
    int install;
    int upgrade;
};
static const char *pb_native_path(int install) {
    return install ? PB_NATIVE_INSTALL : PB_NATIVE_REMOVE;
}

static int pb_native_equal(const char *path, const u8 *blob, u64 bytes) {
    long fd=pb_sc(SYS_OPENAT,AT_FDCWD,(long)path,O_RDONLY|O_CLOEXEC,0,0,0);
    if (fd<0) return 0;
    int ok=(u64)pb_sc(SYS_LSEEK,fd,0,2,0,0,0)==bytes;
    u8 page[512];
    for (u64 i=0; ok && i<bytes; i+=sizeof(page)) {
        u32 n=bytes-i>sizeof(page) ? sizeof(page) : bytes-i;
        ok=pb_pread_exact(fd,page,n,i) && pb_memeq(page,blob+i,n);
    }
    return pb_sc(SYS_CLOSE,fd,0,0,0,0,0)==0 && ok;
}

static long pb_native_begin(struct pb_native_tx *tx, const struct pb_loaded_app *app,
                            const struct pb_flash_tx_view *v, int install) {
    struct pb_flash_tx_result dry;
    long rc=pb_flash_tx_run(app->man.app_id,v,install,1,0,&dry);
    if (rc) return rc;
    if (pb_persistent_pending()) return PB_ERR_UNCERTAIN;
    const char *path=pb_native_path(install);
    const char *tmp="/setting/pb/native.tmp";
    if (pb_write_sync(tmp,app->pkg_map,app->pkg_bytes) ||
        !pb_native_equal(tmp,app->pkg_map,app->pkg_bytes) ||
        pb_sc(SYS_RENAMEAT,AT_FDCWD,(long)tmp,AT_FDCWD,(long)path,0,0)) return -5;
    if (!pb_native_equal(path,app->pkg_map,app->pkg_bytes)) return PB_ERR_UNCERTAIN;
    *tx=(struct pb_native_tx){app->pkg_map,app->pkg_bytes,install,(int)v->upgrade};
    return 0;
}

static int pb_native_owner_state(const struct pb_loaded_app *app) {
    char path[128];
    if (pb_build_app_path(path,sizeof(path),"/setting/pb/apps/",app->man.app_id,".pb")) return -74;
    long seen=pb_sc(SYS_FACCESSAT,AT_FDCWD,(long)path,0,0,0,0);
    if (seen==-2) return 0;
    if (seen || !pb_native_equal(path,app->pkg_map,app->pkg_bytes)) return -74;
    return 1;
}

/* Re-open media and classify the complete signed transaction from the
 * opposite direction. A successful dry-run requires every target to agree. */
static int pb_native_close(const struct pb_native_tx *tx, int installed) {
    struct pb_loaded_app app;
    struct pb_flash_tx_view v;
    struct pb_flash_tx_result dry;
    u8 digest[32];
    const char *path=pb_native_path(tx->install);
    if (!pb_native_equal(path,tx->blob,tx->bytes) ||
        pb_validate_pkg_buffer(tx->blob,tx->bytes,&app,digest) ||
        pb_persistent_validate(&app,tx->blob,0)) return 0;
    app.pkg_map=(u8 *)tx->blob;
    app.pkg_bytes=tx->bytes;
    if (pb_flash_tx_view_init(tx->blob,tx->bytes,&app.hdr,&app.man,&v)) return 0;
    if (tx->upgrade && !installed) {
        /* Upgrade rolled back: old owner must still be intact and upgrade dry-run must pass. */
        const struct pb_loaded_app *old = pb_persistent_find_old(app.man.app_id);
        if (!old || !pb_persistent_owner(old)) return 0;
        v.upgrade = 1u;
        if (pb_flash_tx_run(app.man.app_id,&v,1,1,0,&dry) ||
            dry.sectors_checked!=v.hdr.sector_count) return 0;
    } else {
        if (pb_native_owner_state(&app)!=installed ||
            pb_flash_tx_run(app.man.app_id,&v,!installed,1,0,&dry) ||
            dry.sectors_checked!=v.hdr.sector_count) return 0;
    }
    return pb_sc(SYS_UNLINKAT,AT_FDCWD,(long)path,0,0,0,0)==0;
}

static long pb_native_finish(const struct pb_native_tx *tx,long rc,struct pb_flash_tx_result *out) {
    if (!tx->blob) return rc;
    if (rc!=PB_ERR_UNCERTAIN && !g_guard_inventory_unknown &&
        pb_native_close(tx,rc ? !tx->install : tx->install)) return rc;
    if (out) {
        out->rollback_verified=0;
        out->err=PB_ERR_UNCERTAIN;
    }
    return PB_ERR_UNCERTAIN;
}

/* Test harness only. No HTTP route. A fresh caller supplies the independently
 * pinned, complete package, not a location or a list of sectors to modify. */
struct pb_restore_request {
    u64 boot,bytes;
    u32 install,dry;
    u8 blob[];
};
__attribute__((used,noinline))
long pb_sim_reconcile(const struct pb_restore_request *req) {
    PB_GUARD_SCOPE_IF(1);
    if (!req || req->boot!=g_req.boot_generation || req->install>1 || req->dry>1 ||
        !req->bytes || req->bytes>PB_MAX_PKG_BYTES || g_guard_inventory_unknown ||
        pb_sc(SYS_FACCESSAT,AT_FDCWD,(long)"/setting/pb/uninstall_tx.bin",0,0,0,0)!=-2 ||
        pb_sc(SYS_FACCESSAT,AT_FDCWD,(long)pb_native_path(!req->install),0,0,0,0)!=-2 ||
        !pb_native_equal(pb_native_path(req->install),req->blob,req->bytes)) return -74;
    struct pb_native_tx tx={req->blob,req->bytes,req->install};
    struct pb_loaded_app app;
    struct pb_flash_tx_view v;
    u8 digest[32];
    if (pb_validate_pkg_buffer(req->blob,req->bytes,&app,digest) ||
        pb_persistent_validate(&app,req->blob,0) ||
        (g_req.base_caps_mask & app.man.requires_base_mask)!=app.man.requires_base_mask ||
        pb_flash_tx_view_init(req->blob,req->bytes,&app.hdr,&app.man,&v) ||
        pb_flash_tx_check_app_conflicts(&v,app.man.app_id)) return -74;
    app.pkg_map=(u8 *)req->blob;
    app.pkg_bytes=req->bytes;
    int present=pb_native_owner_state(&app), owners=0;
    if (present<0) return -74;
    for (u32 i=0;i<g_app_count;i++) {
        struct pb_loaded_app *a=&g_apps[i];
        if (!a->used || !pb_streq(a->man.app_id,app.man.app_id,32)) continue;
        if (a->running || a->execution_busy || a->pkg_bytes!=req->bytes ||
            !pb_memeq(a->pkg_map,req->blob,req->bytes) || pb_guard_in_use(a,1)) return -16;
        owners++;
    }
    if (owners!=present || pb_guard_candidate(&app)) return -16;
    struct pb_flash_tx_result check;
    if (present==tx.install) {
        /* Owner already changed. Only a fully completed update can be acknowledged. */
        if (pb_flash_tx_run(app.man.app_id,&v,!present,1,0,&check)) return -74;
    } else {
        /* Before committing owner metadata, undo only a proven ordered prefix.
         * The outer record remains through interrupted recovery, too. */
        const char *journal="/setting/pb/flash_tx.bin";
        long state=pb_sc(SYS_FACCESSAT,AT_FDCWD,(long)journal,0,0,0,0);
        if (!state) {
            struct { u8 magic[8]; char app_id[32]; u32 apply,count,state,pad; } j;
            u64 size=0;
            if (pb_read_all(journal,(u8 *)&j,sizeof(j),&size) || size!=sizeof(j) ||
                !pb_memeq(j.magic,(const u8 *)"PBFTXJL1",8) || j.apply>1 ||
                !pb_streq(j.app_id,app.man.app_id,32) || j.pad || j.state!=1 ||
                j.count!=v.hdr.sector_count) return -74;
        } else if (state!=-2) return -74;
        v.recover=1;
        if (pb_flash_tx_run(app.man.app_id,&v,present,1,0,&check)) return -74;
        if (req->dry) return 0;
        if (!state && pb_sc(SYS_UNLINKAT,AT_FDCWD,(long)journal,0,0,0,0)) return PB_ERR_UNCERTAIN;
        if (pb_flash_tx_run(app.man.app_id,&v,present,0,0,&check)) return PB_ERR_UNCERTAIN;
    }
    if (req->dry) return 0;
    return pb_native_close(&tx,present) ? 0 : PB_ERR_UNCERTAIN;
}
