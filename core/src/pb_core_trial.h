/* Shared paired management API, compiled only for the dedicated slot trial.
 * The carrier owns rollback. Never confirm merely because a menu appeared. */
#define PB_CONFIRMED_FILE "/setting/pb/core/confirmed.a1"
#define PB_PENDING_FILE "/setting/pb/core/pending.a1"

static int pb_slot_verified(const char *path,u32 n,const u8 *expected) {
    if (n<1024 || n>1024u*1024u) return 0;
    u64 len=a1_align(n,4096u), got=0;
    long map=pb_sc(SYS_MMAP,0,len,3,0x22,-1,0);
    if ((u64)map>=(u64)-4095LL) return 0;
    int ok=pb_read_all(path,(u8 *)map,n,&got)==0 && got==n;
    if (ok) {
        u8 digest[32];
        pb_sha256_calc((u8 *)map,n,digest);
        ok=pb_memeq(digest,expected,32);
    }
    return pb_sc(SYS_MUNMAP,map,len,0,0,0,0)==0 && ok;
}

static int pb_trial_active(void) {
    return g_core_state_valid && g_core_state.active_source==2u &&
           g_core_state.pending_status==PB_CORE_PENDING_STAGED &&
           g_core_state.pending_tries==1 && g_core_state.pending_ver==PB_CORE_VERSION_CODE;
}
static int pb_trial_clean(void) {
    return !g_boot_in_progress && !g_menu_mount_rc && !g_log.safe_mode &&
           !g_guard_inventory_unknown && !g_unadmitted_prereq_count && !g_log.phases_failed &&
           !(g_cfg.flags & (PB_CFG_MENU_QUARANTINED|PB_CFG_SAFE_NEXT_BOOT));
}
static int pb_trial_state(struct pb_core_slot_state *st) {
    if (!pb_core_state_load(st) || !g_core_state_valid ||
        !pb_memeq((const u8 *)st,(const u8 *)&g_core_state,sizeof(*st)) ||
        !pb_slot_verified(PB_CONFIRMED_FILE,st->confirmed_bytes,st->confirmed_sha256)) return 0;
    if (pb_trial_active())
        return (st->confirmed_ver==10010 || st->confirmed_ver==10013 || st->confirmed_ver==10014 || st->confirmed_ver==10015 || st->confirmed_ver==10016 || st->confirmed_ver==10017 || st->confirmed_ver==10018 || st->confirmed_ver==10019 || st->confirmed_ver==10020 || st->confirmed_ver==10021 || st->confirmed_ver==10022 || st->confirmed_ver==10023 || st->confirmed_ver==10024 || st->confirmed_ver==10100 || st->confirmed_ver==10101) &&
            pb_slot_verified(PB_PENDING_FILE,st->pending_bytes,st->pending_sha256);
    return st->active_source==1 && (st->pending_status==PB_CORE_PENDING_NONE || st->pending_status==PB_CORE_PENDING_ROLLED_BACK) &&
           !st->pending_tries && st->confirmed_ver==PB_CORE_VERSION_CODE;
}

static long pb_trial_status(struct pb_buf *j) {
    PB_GUARD_SCOPE_IF(1);
    struct pb_core_slot_state st;
    if (!pb_trial_state(&st)) return -74;
    jb_str(j,"{\"ok\":true,\"generation\":"); jb_u64(j,g_req.boot_generation);
    jb_str(j,",\"clean\":"); jb_u64(j,pb_trial_clean());
    jb_str(j,",\"active\":"); jb_u64(j,st.active_source);
    jb_str(j,",\"confirmed_version\":"); jb_u64(j,st.confirmed_ver);
    jb_str(j,",\"confirmed_sha256\":\""); jb_hex_bytes(j,st.confirmed_sha256,32);
    jb_str(j,"\",\"pending_version\":"); jb_u64(j,st.pending_ver);
    jb_str(j,",\"pending_sha256\":\""); jb_hex_bytes(j,st.pending_sha256,32);
    jb_str(j,"\",\"recovery_required\":"); jb_u64(j,pb_persistent_pending());
    jb_str(j,",\"native_limit\":"); jb_u64(j,PB_FLASH_TX_MAX_SECTORS);
    jb_str(j,",\"native_protocol\":1}");
    return 0;
}

struct pb_accept_trial { u64 generation,version; u8 previous[32],candidate[32]; };
static long pb_accept_core(const u8 *body,u64 bytes) {
    PB_GUARD_SCOPE_IF(1);
    struct pb_accept_trial a;
    struct pb_core_slot_state st;
    if (bytes!=sizeof(a)) return -22;
    memcpy(&a,body,sizeof(a));
    if (a.generation!=g_req.boot_generation || a.version!=PB_CORE_VERSION_CODE ||
        !pb_trial_active() || !pb_trial_clean() || pb_persistent_pending() ||
        !pb_trial_state(&st) || !pb_memeq(a.previous,st.confirmed_sha256,32) ||
        !pb_memeq(a.candidate,st.pending_sha256,32)) return -16;
    pb_core_confirm_boot();
    if (!g_core_just_confirmed || pb_trial_active() || !pb_trial_state(&st) ||
        !pb_memeq(a.candidate,st.confirmed_sha256,32)) return PB_ERR_UNCERTAIN;
    return 0;
}

/* A one-use, session-bound rehearsal. The actual request repeats all device,
 * package ownership, signature, state, order and sector checks. */
static u32 g_recovery_ready;
static u8 g_recovery_hash[32],g_recovery_session[32];
static long pb_restore_native_api(const u8 *body,u64 bytes,int dry) {
    struct pb_restore_request r;
    struct pb_core_slot_state st;
    if (bytes<=sizeof(r) || bytes>PB_MAX_PKG_BYTES || !pb_trial_clean() ||
        pb_trial_active() || !pb_trial_state(&st)) return -16;
    memcpy(&r,body,sizeof(r));
    if (r.bytes!=bytes-sizeof(r) || r.dry!=0 || r.install>1 || r.boot!=g_req.boot_generation) return -22;
    u8 digest[32],session[32];
    pb_sha256_calc(body,bytes,digest);
    pb_sha256_calc((const u8 *)g_wifi.token,32,session);
    u32 ready=__atomic_exchange_n(&g_recovery_ready,0u,__ATOMIC_ACQ_REL);
    if (!dry && (!ready || !pb_memeq(g_recovery_hash,digest,32) ||
                 !pb_memeq(g_recovery_session,session,32))) return -16;
    u64 size=a1_align(bytes,4096u);
    long map=pb_sc(SYS_MMAP,0,size,3,0x22,-1,0);
    if ((u64)map>=(u64)-4095LL) return -12;
    memcpy((void *)map,body,bytes);
    struct pb_restore_request *req=(struct pb_restore_request *)map;
    req->dry=dry;
    long rc=pb_native_reconcile(req);
    if (pb_sc(SYS_MUNMAP,map,size,0,0,0,0)) return PB_ERR_UNCERTAIN;
    if (dry && !rc) {
        memcpy(g_recovery_hash,digest,32);
        memcpy(g_recovery_session,session,32);
        __atomic_store_n(&g_recovery_ready,1u,__ATOMIC_RELEASE);
    }
    return rc;
}
