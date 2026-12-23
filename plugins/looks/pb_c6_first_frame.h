/* 3.2.24: use the existing UI notification on the first matching shooting
 * view. Never call the UI from module startup, polling or a timer. */
static int c6_claim_initial(u32 u) {
    u32 expected=u+1u;
    return __atomic_compare_exchange_n(&g_c6.initial_list_user,&expected,0u,0,
                                       __ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE);
}

__attribute__((used, noinline))
static void c6_first_view(u32 u, u32 slot) {
    int wake_resync = __atomic_load_n(&g_looks_wake.resync_armed, __ATOMIC_ACQUIRE) ? 1 : 0;
    if (u>=C_USER_COUNT ||
        (!wake_resync && __atomic_load_n(&g_c6.initial_list_user,__ATOMIC_ACQUIRE)!=u+1u) ||
        !__atomic_load_n(&g_c6.hooks_installed,__ATOMIC_ACQUIRE) ||
        __atomic_load_n(&g_c6.editor_open,__ATOMIC_ACQUIRE) ||
        g_c6.model_errors || g_c6.persist_errors ||
        !slot || slot!=g_c6.committed_slot[u] ||
        !c6_looks_slot_cp_ready(slot) || c6_main_user()!=(int)u) return;
    /* Preserve a recalled native preset. Do not write or reconcile from a draw. */
    if (g_c6.saved.tuned & (1u<<u)) {
        if (!(g_c6.applied & (1u<<u))) return;
        struct c6_row live;
        if (!c6_row_exchange(u,&live,0,0) ||
            !pb_memeq((const u8 *)&live,(const u8 *)&g_c6.saved.rows[u],8)) return;
    }
    if (g_c6.editor_open || slot!=g_c6.committed_slot[u] || c6_main_user()!=(int)u) return;
    if (wake_resync) {
        u32 exp = 1u;
        if (!__atomic_compare_exchange_n(&g_looks_wake.resync_armed, &exp, 0u, 0,
                                         __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) return;
        __atomic_fetch_add(&g_looks_wake.resync_fired, 1u, __ATOMIC_RELAXED);
        c6_sync_user(u, 1);
        return;
    }
    if (!c6_claim_initial(u)) return;
    /* An earlier native conversion or menu update wins. Consume first so
     * recursive redraws, and a later list paint, cannot repeat this request. */
    if (__atomic_load_n(&g_c6.cp_custom_emitted_count,__ATOMIC_ACQUIRE) ||
        __atomic_load_n(&g_c6.live_cp_sync_count,__ATOMIC_ACQUIRE)) return;
    ++g_c6.initial_view_requests;
    c6_sync_user(u,1);
}
