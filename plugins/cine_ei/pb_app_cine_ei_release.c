/* PowerBox production RAM plugin: Cine EI / Cine EI Quick + Issue #40 Native Main1 & LV Bar.
 * ILCE-6700 2.00. Zero flash writes; runs standalone OR seamlessly coexists with com.powerbox.fl23
 * (when FL23 is active, writes to FL23 relocated counters; otherwise writes stock appFw counters).
 * Cold boot / WBI2 wake / manual start invoke the SHA-256 pinned Stage 5 core (115 fixed sites).
 * Uninstall (PB_RESOURCE_CLEANUP) enforces close-safety: idle, recall inactive, Log in off/flexible-iso,
 * and all 10 video custom keys unbound from Base ISO switch (0x46b). */
#include "pb_app.h"
#include "pb_freestanding.h"
void *memset(void *p, int c, unsigned long n) {
    u8 *q = p;
    while (n--) *q++ = (u8)c;
    return p;
}
void *memcpy(void *p, const void *s, unsigned long n) {
    u8 *q = p; const u8 *r = s;
    while (n--) *q++ = *r++;
    return p;
}
#include "pb_json.h"
#include "cine-ei-boot-spec.h"
#include "pb_cine_contract.h"
#include "pb_cine_ei_state.h"

#if PB_PREPARE_REMOVE
#include "pb_prepare_remove.h"
#endif

#define APP_ID "com.powerbox.cine_ei"

struct fl23_runtime { u64 generation, owned_base, saved_selector, ap_published; };
struct cine_state {
    struct cine_ei_boot_request req;
    u64 invoked, verified, runs;
};

struct cine_sites_obs {
    u64 fl23_gen, owner_match, matched_before, matched_after;
};

static long observe_sites(const struct pb_host_api *h, struct cine_state *t, struct cine_sites_obs *o) {
    u8 b[20];
    memset(o, 0, sizeof(*o));
    struct fl23_runtime *f = h->service_query("pb.fl23.runtime", 1u);
    if (f && f->owned_base && f->ap_published) {
        o->fl23_gen = f->generation;
        o->owner_match = (t->req.fl23_relocated && t->req.owned_detected == f->owned_base) ? 1u : 0u;
    } else {
        o->fl23_gen = 0u;
        o->owner_match = (!t->req.fl23_relocated && !t->req.owned_detected) ? 1u : 0u;
    }
    for (u32 i = 0; i < CINE_FIXED_COUNT; ++i) {
        const struct cine_fixed_site *s = &cine_fixed_sites[i];
        if (h->mem_read_safe(h->app_bias + s->rva, b, s->size)) return -5;
        u32 old = 1u, newval = 1u;
        for (u32 j = 0; j < s->size; ++j) {
            old &= (b[j] == s->before[j]);
            newval &= (b[j] == s->after[j]);
        }
        o->matched_before += old;
        o->matched_after += newval;
    }
    return 0;
}

__attribute__((visibility("default")))
long pb_app_entry(const struct pb_host_api *h, u32 op, u32 phase, void *arg) {
    if (!pb_shutter_host_valid(h) || !h->app_state || !h->aux_data || h->aux_bytes != CORE_BYTES ||
        !h->service_query || !h->load_a1 || !h->unmap_a1) return PB_ERR_FATAL;
    struct cine_state *t = h->app_state;

    if (op == PB_OP_PROBE) return PB_OK;
    if (op == PB_OP_STATUS && arg) {
        struct pb_app_status *s = arg;
        s->running = (u32)t->verified;
        s->hot_stop_ready = 0;
        s->generation = h->boot_generation;
        s->detail = t->req.outcome;
        return PB_OK;
    }
    if (op == PB_OP_RESOURCE && arg) {
        struct pb_resource_request *r = arg;
#if PB_PREPARE_REMOVE
        if (r && r->action == PB_RESOURCE_WRITE) return t->verified ? -16 : removal_prepare(h,r);
#endif
        if (r->version != PB_RESOURCE_ABI || r->slot || r->input || r->input_bytes) return -22;
        if (r->action == PB_RESOURCE_PREFLIGHT) return pb_cine_close_preflight(h, 0);
        if (r->action == PB_RESOURCE_CLEANUP) {
            if (t->verified) return -16;
            return pb_cine_close_preflight(h, 0);
        }
        if (!r->output || r->output_cap < 512u) return -75;
        struct pb_buf b;
        jb_init(&b, (char *)r->output, r->output_cap);
        if (r->action == PB_RESOURCE_DESCRIBE) {
            jb_str(&b, "{\"app_id\":\"" APP_ID "\",\"slot_count\":0,\"named\":[\"status\"]}");
        } else if (r->action == PB_RESOURCE_LIST) {
            jb_str(&b, "[]");
        } else if (r->action == PB_RESOURCE_READ && r->name && pb_streq(r->name, "status", 16)) {
            struct cine_sites_obs o;
            long obs_rc = observe_sites(h, t, &o);
            struct pb_cine_close_state cs;
            long pre_rc = pb_cine_close_preflight(h, &cs);
            jb_str(&b, "{\"schema\":2,\"app_id\":\"" APP_ID "\",\"boot\":");
            jb_u64(&b, h->boot_generation);
            jb_str(&b, ",\"published\":");
            jb_u64(&b, t->verified);
            jb_str(&b, ",\"invoked\":");
            jb_u64(&b, t->invoked);
            jb_str(&b, ",\"runs\":");
            jb_u64(&b, t->runs);
            jb_str(&b, ",\"obs_rc\":");
            jb_i64(&b, obs_rc);
            jb_str(&b, ",\"fl23_gen\":");
            jb_u64(&b, o.fl23_gen);
            jb_str(&b, ",\"owner_match\":");
            jb_u64(&b, o.owner_match);
            jb_str(&b, ",\"matched_before\":");
            jb_u64(&b, o.matched_before);
            jb_str(&b, ",\"matched_after\":");
            jb_u64(&b, o.matched_after);
            jb_str(&b, ",\"fixed_total\":");
            jb_u64(&b, CINE_FIXED_COUNT);
            jb_str(&b, ",\"outcome\":");
            jb_u64(&b, t->req.outcome);
            jb_str(&b, ",\"status\":");
            jb_u64(&b, t->req.status);
            jb_str(&b, ",\"detail\":");
            jb_u64(&b, t->req.detail);
            jb_str(&b, ",\"words_planned\":");
            jb_u64(&b, t->req.words_planned);
            jb_str(&b, ",\"words_written\":");
            jb_u64(&b, t->req.words_written);
            jb_str(&b, ",\"threads_seized\":");
            jb_u64(&b, t->req.threads_seized);
            jb_str(&b, ",\"preflight_rc\":");
            jb_i64(&b, pre_rc);
            jb_str(&b, ",\"idle\":");
            jb_u64(&b, cs.idle);
            jb_str(&b, ",\"recall_inactive\":");
            jb_u64(&b, cs.recall_inactive);
            jb_str(&b, ",\"log_live\":");
            jb_u64(&b, cs.log_live);
            jb_str(&b, ",\"log_saved\":");
            jb_u64(&b, cs.log_saved);
            jb_str(&b, ",\"keys_bound\":");
            jb_u64(&b, cs.keys_bound);
#if PB_PREPARE_REMOVE
        jb_str(&b, ",\"prepare_mode\":");
        jb_u64(&b, !t->verified && removal_ready(&cs) && removal_identity(h));
        jb_str(&b, ",\"conflict_mask\":");
        jb_u64(&b, removal_conflicts(&cs));
#endif
            jb_str(&b, "}");
        } else {
            return PB_ERR_NOTSUP;
        }
        r->output_bytes = b.len;
        pb_strcopy(r->content_type, "application/json", sizeof(r->content_type));
        return PB_OK;
    }

    if (op != PB_OP_PHASE_RUN || phase) return PB_ERR_NOTSUP;
    t->runs++;
    struct cine_sites_obs pre;
    if (observe_sites(h, t, &pre)) return PB_ERR_FATAL;
    struct fl23_runtime *f = h->service_query("pb.fl23.runtime", 1u);
    int has_fl23 = (f && f->ap_published && f->owned_base && f->generation) ? 1 : 0;

    /* WBI2 wake or repeat run fast-path: all 115 fixed sites already match published state. */
    if (pre.matched_after == CINE_FIXED_COUNT) {
        t->req.outcome = 2u; /* ALREADY_PUBLISHED */
        t->req.status = 0u;
        t->req.fl23_relocated = has_fl23 ? 1u : 0u;
        t->req.owned_detected = has_fl23 ? f->owned_base : 0ULL;
        t->verified = 1u;
        if (arg) ((struct pb_phase_result *)arg)->detail = 0u;
        return PB_OK;
    }

    if (pre.matched_before != CINE_FIXED_COUNT || pre.matched_after != 0u) return PB_ERR_FATAL;

    struct pb_a1_loaded mod = {0};
    if (h->load_a1(h->aux_data, h->aux_bytes, core_pin, &mod)) return PB_ERR_FATAL;

    struct cine_ei_boot_request *q = &t->req;
    memset(q, 0, sizeof(*q));
    q->magic = CINE_BOOT_MAGIC;
    q->version = CINE_BOOT_VERSION;
    q->bias = h->app_bias;
    q->generation = has_fl23 ? f->generation : h->boot_generation;
    q->owned_in = has_fl23 ? f->owned_base : 0ULL;
    t->invoked = 1u;
    long rc = ((long (*)(struct cine_ei_boot_request *))mod.entry)(q);
    if (arg) ((struct pb_phase_result *)arg)->detail = q->detail;
    if (q->controller_unresolved || h->unmap_a1(&mod) || q->uncertain ||
        q->threads_seized != q->threads_detached) return PB_ERR_UNCERTAIN;

    /* Transient refusal (e.g. D-state / busy thread / maps not ready) with zero writes: retry cleanly. */
    if (q->outcome == 4u && q->words_written == 0u) return PB_RETRY_TRANSIENT;
    if (rc || q->status || (q->outcome != 1u && q->outcome != 2u)) return PB_ERR_FATAL;

    struct cine_sites_obs post;
    if (observe_sites(h, t, &post) || post.matched_after != CINE_FIXED_COUNT) return PB_ERR_UNCERTAIN;
    if (q->outcome == 1u && (q->commit_phase != 3u || !q->words_planned ||
        q->words_planned != q->words_written || !q->threads_seized || !post.owner_match))
        return PB_ERR_UNCERTAIN;

    t->verified = 1u;
    return PB_OK;
}
