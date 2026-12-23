/* Generated includes are the frozen 2.0.1 library and 3.2.26 editor.
 * One PB app owns both phases and the public resource namespace. */
#include "lut_library.inc"
#include "lut_editor.inc"
#ifdef PB_LUT_VERIFIED_CLEANUP
#include "pb_lut_cleanup.h"
#endif

static int lut_success(long rc) { return rc == PB_OK || rc == PB_OK_ALREADY; }

__attribute__((visibility("default")))
long pb_app_entry(const struct pb_host_api *host, u32 op, u32 phase, void *arg) {
    if (!host || host->abi_version != PB_ABI_VER || !host->app_state || !host->service_query)
        return PB_ERR_FATAL;
    struct looks_app_priv *lib = (struct looks_app_priv *)host->app_state;
    if (op == PB_OP_RESOURCE) {
        struct pb_resource_request *r = (struct pb_resource_request *)arg;
        if (!r || r->version != PB_RESOURCE_ABI) return PB_ERR_NOTSUP;
        if (r->action == PB_RESOURCE_READ && !r->slot && r->name &&
            (pb_streq(r->name,"c1_nc_status",32u) || pb_streq(r->name,"row_icons",32u)))
            return lut_editor_entry(host, op, 0, arg);
        if (r->action == PB_RESOURCE_CLEANUP && (lib->running || g_c6.hooks_installed)) return -16;
#ifdef PB_LUT_VERIFIED_CLEANUP
        if (r->action == PB_RESOURCE_CLEANUP) return phase ? -22 : lut_cleanup_verified(r);
#endif
        long rc = lut_library_entry(host, op, 0, arg);
        if (r->action == PB_RESOURCE_CLEANUP && rc == PB_OK)
            return lut_editor_entry(host, op, 0, arg);
        return rc;
    }
    if (op == PB_OP_PROBE) {
        long rc = lut_library_entry(host, op, 0, arg);
        return lut_success(rc) ? lut_editor_entry(host, op, 0, arg) : rc;
    }
    if (op == PB_OP_PHASE_RUN) {
        if (phase == 0) return lut_library_entry(host, op, 0, arg);
        if (phase != 1 || !lib->running || lib->generation != host->boot_generation)
            return PB_ERR_FATAL;
        /* Empty installations can receive their first file before enabling the editor. */
        if (!lib->loaded_count && !g_c6.hooks_installed) return PB_OK;
        return lut_editor_entry(host, op, 0, arg);
    }
    if (op == PB_OP_STATUS) {
        long rc = lut_library_entry(host, op, 0, arg);
        if (rc != PB_OK || !g_c6.hooks_installed) return rc;
        struct pb_app_status editor = {0};
        rc = lut_editor_entry(host, op, 0, &editor);
        if (rc == PB_OK) ((struct pb_app_status *)arg)->hot_stop_ready &= editor.hot_stop_ready;
        return rc;
    }
    if (op == PB_OP_STOP) {
        if (g_c6.hooks_installed) {
            struct pb_app_status st = {0};
            if (lut_editor_entry(host, PB_OP_STATUS, 0, &st) != PB_OK || !st.hot_stop_ready)
                return PB_ERR_FATAL;
            long rc = lut_editor_entry(host, op, 0, arg);
            if (!lut_success(rc)) return rc;
        }
        return lut_library_entry(host, op, 0, arg);
    }
    return PB_ERR_NOTSUP;
}
