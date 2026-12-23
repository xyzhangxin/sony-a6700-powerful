/* FL23 1.6.9: keep the verified 1.6.8 publisher, CP proof and service ABI.
 * The publisher owns this menu until reboot. Only its consumer callback can
 * change the twelve caption IDs. Never retain a pointer to the switch app. */
#define pb_app_entry fl23_publish_entry
#include "pb_app_fl23.c"
#undef pb_app_entry
#include "pb_look_name_policy.h"
#include "pb_names_profile.h"

struct fl23_caption_row {
    u32 id, caption, reserved[16], selector, tail[21];
};
_Static_assert(sizeof(struct fl23_caption_row) == 160, "Unexpected leaf layout");

struct fl23_names_state {
    struct fl23_app_priv app;  /* Unmodified private prefix of pb_app_fl23.c. */
    const struct pb_host_api *host;
    struct pb_look_fl23_refresh refresh;
    u64 owner, epoch;
    u32 busy, active, full, changes, rollbacks, uncertain;
    struct fl23_caption_row snapshot[12];
};
_Static_assert(sizeof(struct fl23_names_state) <= 4096, "FL23 private state overflow");

static int fl23_owned_menu(struct fl23_names_state *s, u64 *menu) {
    const struct pb_host_api *h = s->host;
    const struct pb_fl23_runtime_service *f = &s->app.svc;
    u32 count = 0;
    u64 ptr = 0;
    if (!h || h->app_state != s || !h->app_bias || !h->boot_generation ||
        h->boot_generation != s->refresh.boot ||
        h->service_query(FL23_RUNTIME_SERVICE, 1u) != f ||
        f->ap_published != 1 || !s->epoch || f->generation != s->epoch ||
        !s->owner || (s->owner & 4095u) || s->owner >= 0x8000000000ULL - OWNED_SIZE ||
        s->owner != f->owned_base ||
        h->mem_read_safe(h->app_bias + ROW_RVA + 0x40, &count, 4) || count != 19 ||
        h->mem_read_safe(h->app_bias + ROW_RVA + 0x48, &ptr, 8) ||
        ptr != s->owner + MENU_OFFSET + 0x100)
        return 0;
    *menu = ptr;
    return 1;
}

static int fl23_read_captions(struct fl23_names_state *s, u32 *full) {
    u64 ptr = 0;
    if (!fl23_owned_menu(s, &ptr) ||
        s->host->mem_read_safe(ptr, s->snapshot, sizeof(s->snapshot))) return 0;
    *full = 0;
    for (u32 i = 0; i < 12; ++i) {
        const struct fl23_caption_row *r = s->snapshot + i;
        if (r->id != names[i].id || r->selector != names[i].selector) return 0;
        if (r->caption == names[i].long_id) ++*full;
        else if (r->caption != names[i].short_id) return 0;
    }
    return *full == 0 || *full == 12;
}

static int fl23_swap_caption(struct fl23_caption_row *rows, u32 i, u32 full) {
    u32 old = full ? names[i].short_id : names[i].long_id;
    u32 next = full ? names[i].long_id : names[i].short_id;
    return __atomic_compare_exchange_n(&rows[i].caption, &old, next, 0,
                                        __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE);
}

/* All callers own busy. A failed transition never commits new state. */
static long fl23_render_names(struct fl23_names_state *s, int publish) {
    if (s->uncertain) return PB_ERR_UNCERTAIN;
    u32 before, after;
    if (!fl23_read_captions(s, &before) || before != s->full) return PB_ERR_FATAL;
    u32 target = pb_look_names_enabled(s->host) ? 12u : 0u;
    u64 ptr;
    if (!fl23_owned_menu(s, &ptr)) return PB_ERR_FATAL;
    struct fl23_caption_row *rows = (struct fl23_caption_row *)ptr;
    u32 written = 0;
    if (before != target) {
        while (written < 12 && fl23_swap_caption(rows, written, target)) ++written;
        if (written != 12 || !fl23_read_captions(s, &after) || after != target)
            goto rollback;
    }
    if (publish && s->host->service_register(PB_LOOK_FL23_REFRESH, 1u, &s->refresh) != PB_OK)
        goto rollback;
    s->active = 1;
    s->full = target;
    s->changes += written;
    return PB_OK;

rollback:
    if (!written) return PB_ERR_FATAL;
    ++s->rollbacks;
    u64 current = 0;
    if (fl23_owned_menu(s, &current) && current == ptr) {
        while (written)
            if (!fl23_swap_caption(rows, --written, before)) s->uncertain = 1;
    } else {
        s->uncertain = 1;
    }
    if (!fl23_read_captions(s, &after) || after != before) s->uncertain = 1;
    return s->uncertain ? PB_ERR_UNCERTAIN : PB_ERR_FATAL;
}

static int fl23_current_service(struct fl23_names_state *s) {
    return s->active && s->host->service_query(PB_LOOK_FL23_REFRESH, 1u) == &s->refresh;
}

static long fl23_sync_names(void *ctx) {
    struct fl23_names_state *s = ctx;
    if (!s || __atomic_exchange_n(&s->busy, 1, __ATOMIC_ACQUIRE)) return -16;
    long rc = fl23_current_service(s) ? fl23_render_names(s, 0) : PB_ERR_FATAL;
    __atomic_store_n(&s->busy, 0, __ATOMIC_RELEASE);
    return rc;
}

static long fl23_observe_names(void *ctx, struct pb_look_fl23_status *out) {
    struct fl23_names_state *s = ctx;
    if (!out) return -22;
    memset(out, 0, sizeof(*out));
    if (!s || __atomic_exchange_n(&s->busy, 1, __ATOMIC_ACQUIRE)) return -16;
    out->changes = s->changes;
    out->rollbacks = s->rollbacks;
    u32 full;
    if (fl23_current_service(s) && fl23_read_captions(s, &full)) {
        out->layout = 19;
        out->full = full;
        out->short_count = 12 - full;
        out->verified = !s->uncertain && s->full == full;
    }
    long rc = out->verified ? PB_OK : s->uncertain ? PB_ERR_UNCERTAIN : PB_ERR_FATAL;
    __atomic_store_n(&s->busy, 0, __ATOMIC_RELEASE);
    return rc;
}

__attribute__((visibility("default")))
long fl23_names_entry(const struct pb_host_api *host, u32 op, u32 phase, void *arg) {
    if (op != PB_OP_PHASE_RUN)
        return fl23_publish_entry(host, op, phase, arg);
    if (!host || host->abi_version != PB_ABI_VER || !host->app_state || !host->boot_generation ||
        !host->service_query || !host->service_register || !host->mem_read_safe) return PB_ERR_FATAL;
    struct fl23_names_state *s = host->app_state;
    if (__atomic_exchange_n(&s->busy, 1, __ATOMIC_ACQUIRE)) return -16;
    long rc = PB_ERR_FATAL;
    const void *old = host->service_query(PB_LOOK_FL23_REFRESH, 1u);
    if (s->uncertain) { rc = PB_ERR_UNCERTAIN; goto done; }
    if ((old && old != &s->refresh) || (s->active && (!old || s->host != host ||
        s->refresh.boot != host->boot_generation))) goto done;
    rc = fl23_publish_entry(host, op, phase, arg);
    if (rc == PB_OK || rc == PB_OK_ALREADY) {
        if (!s->active) {
            s->host = host;
            s->owner = s->app.svc.owned_base;
            s->full = 12; /* Unmodified variant 3 publishes long titles. */
            s->refresh = (struct pb_look_fl23_refresh){
                .boot=host->boot_generation, .ctx=s, .sync=fl23_sync_names, .read=fl23_observe_names
            };
        }
        s->epoch = s->app.svc.generation;
        long result = fl23_render_names(s, !s->active);
        if (result != PB_OK) rc = result;
    }
done:
    __atomic_store_n(&s->busy, 0, __ATOMIC_RELEASE);
    return rc;
}
