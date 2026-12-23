#ifndef PB_PERSISTENT_NATIVE_H
#define PB_PERSISTENT_NATIVE_H
/* Only included by the isolated 1.0.12 simulation build. The signed package
 * is the owner record. It never participates in runtime scheduling. */
static int pb_persistent(const struct pb_loaded_app *a) {
    return !!(a->man.requires_base_mask & PB_BASE_PERSISTENT_NATIVE);
}

/* A missing intent record is the only clean input. Access errors cannot
 * be treated as the absence of an unfinished transaction. */
#define PB_NATIVE_INSTALL "/setting/pb/native_install.bin"
#define PB_NATIVE_REMOVE "/setting/pb/native_remove.bin"
static int pb_persistent_pending(void) {
    return pb_sc(SYS_FACCESSAT,AT_FDCWD,(long)PB_NATIVE_INSTALL,0,0,0,0) != -2 ||
           pb_sc(SYS_FACCESSAT,AT_FDCWD,(long)PB_NATIVE_REMOVE,0,0,0,0) != -2 ||
           pb_sc(SYS_FACCESSAT,AT_FDCWD,(long)"/setting/pb/flash_tx.bin",0,0,0,0) != -2 ||
           pb_sc(SYS_FACCESSAT,AT_FDCWD,(long)"/setting/pb/uninstall_tx.bin",0,0,0,0) != -2;
}

static long pb_persistent_validate(const struct pb_loaded_app *a, const u8 *buf, int ephemeral) {
    const u64 required = PB_BASE_PERSISTENT_NATIVE | PB_BASE_RESOURCE_OPS | PB_BASE_GUARDED_LIFECYCLE;
    const u64 caps = PB_CAP_FS_DATA | PB_CAP_FLASH_TX;
    if (ephemeral || a->hdr.kind != PB_KIND_NATIVE_PIC || a->hdr.version_code < 20000u ||
        a->hdr.flags != (PB_PKG_FLAG_HAS_FLASH_TX | PB_PKG_FLAG_RESOURCE_OPS) ||
        !pb_memeq(a->hdr.key_id, (const u8 *)"PBMAIN01", 8) ||
        a->man.requires_base_mask != required || a->man.capabilities_mask != caps ||
        a->man.phase_count != 1u || a->man.claim_count || a->man.dep_count || !a->man.flash_tx_bytes ||
        a->hdr.aux_bytes || a->hdr.manifest_bytes != sizeof(struct pb_manifest_hdr) +
        sizeof(struct pb_phase_desc) + a->man.flash_tx_bytes) return -95;
    const struct pb_phase_desc *ph = (const struct pb_phase_desc *)
        (buf + a->hdr.manifest_off + sizeof(struct pb_manifest_hdr));
    return ph->triggers ? -95 : PB_OK;
}

static const struct pb_loaded_app *pb_persistent_find_old(const char *app_id) {
    if (!app_id) return 0;
    for (u32 i = 0; i < g_app_count; ++i) {
        if (!g_apps[i].used || !pb_persistent(&g_apps[i])) continue;
        if (pb_streq(g_apps[i].man.app_id, app_id, 32)) return &g_apps[i];
    }
    return 0;
}

/* Compare the complete file against the admitted, signature-verified
 * package before using it as an ownership witness. No input from the UI. */
static int pb_persistent_owner(const struct pb_loaded_app *a) {
    if (!a->used || !a->pkg_map || !a->pkg_bytes) return 0;
    char path[64] = "/setting/pb/apps/";
    const u32 prefix = sizeof("/setting/pb/apps/")-1;
    u32 n = pb_strlen(a->man.app_id,32);
    if (!n || n>=32) return 0;
    memcpy(path+prefix,a->man.app_id,n);
    memcpy(path+prefix+n,".pb",4);
    long fd = pb_sc(SYS_OPENAT,AT_FDCWD,(long)path,O_RDONLY|O_CLOEXEC,0,0,0);
    if (fd<0) return 0;
    int ok = (u64)pb_sc(SYS_LSEEK,fd,0,2,0,0,0)==a->pkg_bytes;
    u8 buf[512];
    for (u64 off=0; ok && off<a->pkg_bytes; off+=sizeof(buf)) {
        u32 count=(u32)(a->pkg_bytes-off);
        if (count>sizeof(buf)) count=sizeof(buf);
        ok=pb_pread_exact(fd,buf,count,off) && pb_memeq(a->pkg_map+off,buf,count);
    }
    return pb_sc(SYS_CLOSE,fd,0,0,0,0,0)==0 && ok;
}

/* Return the authenticated currently installed persistent app when `cand` is a
 * strictly forward same-app_id upgrade; otherwise NULL. */
static const struct pb_loaded_app *pb_persistent_upgrade_old(const struct pb_loaded_app *cand) {
    if (!cand || !pb_persistent(cand)) return 0;
    const struct pb_loaded_app *old = pb_persistent_find_old(cand->man.app_id);
    if (!old || cand->hdr.version_code <= old->hdr.version_code) return 0;
    if (!pb_persistent_owner(old)) return 0;
    return old;
}

/* Compensation uses the same exclusive writer, byte guards, fsync and
 * independent readback as the forward transaction. Retain any uncertainty. */
static long pb_persistent_compensate(const char *id,const struct pb_flash_tx_view *v,
                                     int apply,long cause,struct pb_flash_tx_result *out) {
    struct pb_flash_tx_result back;
    long rc=pb_flash_tx_run(id,v,apply,0,0,&back);
    if (out) {
        out->rollback_attempted=1u;
        out->rollback_verified=!rc && back.sectors_written==out->sectors_written;
        if (out->rollback_verified) out->sectors_written=out->restart_required=0;
        else rc=PB_ERR_UNCERTAIN;
        out->err=rc ? PB_ERR_UNCERTAIN : cause;
    }
    if (rc) g_guard_inventory_unknown=1;
    return rc ? PB_ERR_UNCERTAIN : cause;
}

static long pb_persistent_restore(const struct pb_loaded_app *a,const struct pb_flash_tx_view *v,
                                  long cause,struct pb_flash_tx_result *out) {
    if (!pb_persistent_owner(a)) {
        g_guard_inventory_unknown = 1;
        if (out) out->err=PB_ERR_UNCERTAIN;
        return PB_ERR_UNCERTAIN;
    }
    return pb_persistent_compensate(a->man.app_id,v,1,cause,out);
}
#endif
