#ifndef PB_GUARDED_LIFECYCLE_H
#define PB_GUARDED_LIFECYCLE_H

/* Only included by the isolated core. Serialize a decision and its action,
 * including the interval between the module's preflight and its stop. */
static u32 g_guard_busy;
static u32 g_guard_inventory_unknown;
static u32 g_unadmitted_prereq_count;
static u32 g_boot_in_progress;
static long pb_menu_sync_ready_rows(void);
static long pb_resource_call(struct pb_loaded_app *, struct pb_resource_request *);

static void pb_guard_release(u32 *held) {
    if (*held) __atomic_store_n(&g_guard_busy, 0u, __ATOMIC_RELEASE);
}

#define PB_GUARD_SCOPE_IF(needed) \
    u32 held __attribute__((cleanup(pb_guard_release))) = 0; \
    if (needed) { \
        if (g_boot_in_progress || __atomic_exchange_n(&g_guard_busy, 1u, __ATOMIC_ACQUIRE)) return -16; \
        held = 1; \
    }

#include "pb_persistent_native.h"

static int pb_guarded(const struct pb_loaded_app *a) {
    return !!(a->man.requires_base_mask & PB_BASE_GUARDED_LIFECYCLE);
}

/* Called after signature, manifest bounds, target and ABI verification, both
 * when scanning disk and when accepting a candidate over the management API. */
static long pb_guard_validate(const struct pb_loaded_app *a, const u8 *buf, int ephemeral) {
    for (u32 i = 0; i < g_app_count; i++) {
        const struct pb_loaded_app *old = &g_apps[i];
        if (!old->used || (!pb_guarded(a) && !pb_guarded(old))) continue;
        if (a->hdr.kind == PB_KIND_CORE_UPDATE && a->hdr.version_code <= PB_CORE_VERSION_CODE) return -16;
        if (pb_streq(old->man.app_id, a->man.app_id, 32)) {
            if (!(pb_persistent(a) && pb_persistent(old) && a->hdr.version_code > old->hdr.version_code))
                return -16;
        }
    }
    if (pb_persistent(a)) return pb_persistent_validate(a,buf,ephemeral);
    if (!pb_guarded(a)) return PB_OK;
    const u32 required = PB_PKG_FLAG_DEFAULT_AUTO | PB_PKG_FLAG_HOT_STOP | PB_PKG_FLAG_RESOURCE_OPS;
    if (ephemeral || a->hdr.kind != PB_KIND_NATIVE_PIC || !a->hdr.version_code ||
        (a->hdr.flags & required) != required ||
        (a->hdr.flags & (PB_PKG_FLAG_HAS_FLASH_TX | PB_PKG_FLAG_DEV_SIGNED)) ||
        !(a->man.capabilities_mask & PB_CAP_FS_DATA) ||
        (a->man.capabilities_mask & PB_CAP_FLASH_TX) || a->man.flash_tx_bytes) return -95;
    const struct pb_phase_desc *ph = (const struct pb_phase_desc *)
        (buf + a->hdr.manifest_off + sizeof(struct pb_manifest_hdr));
    for (u32 i = 0; i < a->man.phase_count; i++)
        if (ph[i].triggers & PB_TRIG_COLD_BOOT) return PB_OK;
    return -95;
}

static long pb_guard_preflight(struct pb_loaded_app *a, int removing) {
    if (!pb_guarded(a)) return PB_OK;
    if (removing && a->running) return -16;
    struct pb_resource_request read = {.version=PB_RESOURCE_ABI, .action=PB_RESOURCE_PREFLIGHT};
    long rc = pb_resource_call(a, &read);
    if (rc > 0 || (!rc && read.output_bytes)) return -71;
    return rc;
}

/* A never-installed package has no live state. Do not publish this temporary
 * mapping or call the runtime phase, even for a successful real install. */
static long pb_guard_candidate(const struct pb_loaded_app *a) {
    struct pb_loaded_app trial = *a;
    trial.used = 1;
    long rc = pb_guard_preflight(&trial, 0);
    long release = pb_a1_unmap_impl(&trial.pic);
    if (trial.app_state && pb_sc(SYS_MUNMAP, (long)trial.app_state, 4096, 0, 0, 0, 0))
        release = -5;
    return release ? PB_ERR_UNCERTAIN : rc;
}

static long pb_guard_all_removable(void) {
    if (pb_persistent_pending()) return PB_ERR_UNCERTAIN;
    if (g_guard_inventory_unknown || g_unadmitted_prereq_count) return -74;
    for (u32 i = 0; i < g_app_count; i++) {
        if (!g_apps[i].used) continue;
        if (pb_persistent(&g_apps[i]) && !pb_persistent_owner(&g_apps[i])) return -74;
        long rc = pb_guard_preflight(&g_apps[i], 1);
        if (rc) return rc;
    }
    return PB_OK;
}

static int pb_guard_in_use(const struct pb_loaded_app *a, int removing) {
    for (u32 i = 0; i < g_app_count; i++) {
        const struct pb_loaded_app *other = &g_apps[i];
        if (!other->used || other == a ||
            (!other->running && !(removing && other->config_mode == PB_MODE_AUTO))) continue;
        const struct pb_dep_desc *deps = app_deps(other);
        for (u32 d = 0; d < other->man.dep_count; d++)
            if (deps[d].kind == PB_DEP_REQUIRES &&
                pb_streq(deps[d].target_app_id, a->man.app_id, 32)) return 1;
    }
    return 0;
}

static long pb_guard_change(struct pb_loaded_app *a, struct pb_manual_request *m) {
    const int mode = m->op == 3u;
    if (mode && m->mode_arg != PB_MODE_AUTO && m->mode_arg != PB_MODE_DISABLED) return -95;
    if (!mode || m->mode_arg == PB_MODE_DISABLED) {
        if (pb_guard_in_use(a, mode)) return -16;
        long rc = pb_guard_preflight(a, 0);
        if (rc) return rc;
        if (a->running) {
            if (__atomic_exchange_n(&a->execution_busy, 1u, __ATOMIC_ACQUIRE)) return -16;
            struct pb_phase_result res = {0};
            rc = ((pb_app_entry_fn)a->pic.entry)(&a->host, PB_OP_STOP, 0, &res);
            m->out_detail = res.detail;
            if (!rc) a->running = 0;
            __atomic_store_n(&a->execution_busy, 0u, __ATOMIC_RELEASE);
            if (rc) return rc < 0 ? rc : -71;
            (void)pb_menu_sync_ready_rows();
            pb_log_add(a->man.app_id, "manual_stop", 1, PB_OK, m->out_detail, 0, PB_EVT_MANUAL_STOP, 0);
            pb_flush_log();
        }
    }
    if (!mode) return PB_OK;
    struct pb_config_entry *ce = pb_cfg_find(a->man.app_id);
    if (!ce) return -28;
    u8 previous = ce->mode;
    ce->mode = (u8)m->mode_arg;
    long rc = pb_cfg_save();
    if (rc) {
        ce->mode = previous;
        return rc;
    }
    a->config_mode = m->mode_arg;
    return PB_OK;
}

#endif
