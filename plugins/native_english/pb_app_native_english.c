/* PB managed persistent native English menu, ILCE-6700 2.00.
 * The core owns the 1-sector flash transaction and its reversal.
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
#include "pb_native_english_state.h"

#define APP_ID "com.powerbox.native_english"

static long preflight(const struct pb_host_api *h, struct pb_lang_state *snap_out) {
    struct pb_lang_state s;
    long rc = pb_lang_observe(h, &s);
    if (snap_out) *snap_out = s;
    if (rc) return rc;
    if (!s.obs.idle_before || !s.obs.idle_after) return -16;
    if (!pb_language_can_remove(&s.obs)) return -34;
    return pb_lang_matches_locked(h, &s) ? PB_OK : -11;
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
        struct pb_lang_state s;
        long rc = preflight(h, &s);
        jb_str(&b, "{\"schema\":2,\"persistent_native\":1,\"preflight_rc\":");
        jb_i64(&b, rc);
        jb_str(&b, ",\"verified\":");
        jb_u64(&b, s.obs.verified);
        jb_str(&b, ",\"idle\":");
        jb_u64(&b, (s.obs.idle_before && s.obs.idle_after) ? 1u : 0u);
        jb_str(&b, ",\"language_live\":");
        jb_u64(&b, s.obs.current_after);
        jb_str(&b, ",\"language_saved\":");
        jb_u64(&b, s.obs.saved_second);
        jb_str(&b, "}");
    } else {
        return PB_ERR_NOTSUP;
    }
    r->output_bytes = b.len;
    pb_strcopy(r->content_type, "application/json", sizeof(r->content_type));
    return PB_OK;
}
