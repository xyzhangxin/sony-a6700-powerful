/* PB managed persistent Flexible Exposure (revision 2), ILCE-6700 2.00.
 * The core owns the 56-sector flash transaction and its reversal.
 * No phase, hot stop, setters, stored settings, network or background work. */
#include "pb_app.h"
#include "pb_freestanding.h"
void *memset(void *p, int value, unsigned long n) {
    u8 *q = p; while (n--) *q++ = (u8)value; return p;
}
void *memcpy(void *p, const void *s, unsigned long n) {
    u8 *q = p; const u8 *r = s; while (n--) *q++ = *r++; return p;
}
#include "pb_json.h"
#include "pb_exposure_state.h"

#if PB_PREPARE_REMOVE
#include "pb_prepare_remove.h"
#endif

#define APP_ID "com.powerbox.exposure"

static long preflight(const struct pb_host_api *h, struct pb_exp_state *snap_out) {
    struct pb_exp_state s;
    long rc = pb_exp_observe(h, &s);
    if (snap_out) *snap_out = s;
    if (rc) return rc;
    if (!s.idle || !s.recall_inactive) return -16;
    if (s.mode_live != 0u || s.mode_shadow != 0u || s.mode_saved != 0u) return -34;
    if (s.keys_bound != 0u) return -35;
    return pb_exp_matches_locked(h, &s) ? PB_OK : -11;
}

__attribute__((visibility("default")))
long pb_app_entry(const struct pb_host_api *h, u32 op, u32 phase, void *arg) {
    if (!pb_shutter_host_valid(h) || phase) return PB_ERR_FATAL;
    if (op == PB_OP_PROBE) return PB_OK;
    if (op == PB_OP_STATUS && arg) {
        struct pb_app_status *s = arg;
        s->running = 0; s->hot_stop_ready = 0; s->generation = h->boot_generation; s->detail = 0;
        return PB_OK;
    }
    if (op != PB_OP_RESOURCE) return PB_ERR_NOTSUP;
    struct pb_resource_request *r = arg;
#if PB_PREPARE_REMOVE
        if (r && r->action == PB_RESOURCE_WRITE) return removal_prepare(h,r);
#endif
    if (!r || r->version != PB_RESOURCE_ABI || r->slot || r->input || r->input_bytes) return -22;
    if (r->action == PB_RESOURCE_PREFLIGHT) return preflight(h, 0);
    if (r->action == PB_RESOURCE_CLEANUP) return PB_OK;
    if (!r->output || r->output_cap < 256u) return -75;
    struct pb_buf b;
    jb_init(&b, (char *)r->output, r->output_cap);
    if (r->action == PB_RESOURCE_DESCRIBE) {
        jb_str(&b, "{\"app_id\":\"" APP_ID "\",\"slot_count\":0,\"named\":[\"status\"]}");
    } else if (r->action == PB_RESOURCE_LIST) {
        jb_str(&b, "[]");
    } else if (r->action == PB_RESOURCE_READ && r->name && pb_streq(r->name, "status", 16)) {
        struct pb_exp_state s;
        long rc = preflight(h, &s);
        jb_str(&b, "{\"schema\":2,\"persistent_native\":1,\"preflight_rc\":");
        jb_i64(&b, rc);
        jb_str(&b, ",\"verified\":");
        jb_u64(&b, s.verified);
        jb_str(&b, ",\"idle\":");
        jb_u64(&b, s.idle);
        jb_str(&b, ",\"recall_inactive\":");
        jb_u64(&b, s.recall_inactive);
        jb_str(&b, ",\"mode_live\":");
        jb_u64(&b, s.mode_live);
        jb_str(&b, ",\"mode_saved\":");
        jb_u64(&b, s.mode_saved);
        jb_str(&b, ",\"keys_bound\":");
        jb_u64(&b, s.keys_bound);
#if PB_PREPARE_REMOVE
        jb_str(&b, ",\"prepare_mode\":");
        jb_u64(&b, removal_ready(&s) && removal_identity(h));
        jb_str(&b, ",\"conflict_mask\":");
        jb_u64(&b, removal_conflicts(&s));
#endif
        jb_str(&b, "}");
    } else {
        return PB_ERR_NOTSUP;
    }
    r->output_bytes = b.len;
    pb_strcopy(r->content_type, "application/json", sizeof(r->content_type));
    return PB_OK;
}
