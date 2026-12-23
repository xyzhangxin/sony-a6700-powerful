/* Independent Creative Look Chinese names (v2.1.0, 0 flash sectors).
 * Dual-mode:
 *  - When FL23 1.6.9 is active ("pb.fl23.names.v1" registered): toggles all 12
 *    Creative Look captions (ST..SH + FL2/FL3) via FL23's consumer callback, plus
 *    publishes PB_LOOK_NAME_POLICY for Custom LUT built-ins (PN/GD/EC).
 *  - When FL23 is absent or inactive: directly toggles the 10 stock appFw Creative
 *    Look captions (ST..SE, layout=17) via host->patch_apply / host->patch_revert
 *    using PB_PATCH_RODATA (mprotect-guarded PT_GNU_RELRO atomic 32-bit stores),
 *    with instant hot-stop & uninstall restoration back to stock short captions. */
#include "pb_look_name_policy.h"
#include "pb_freestanding.h"

void *memset(void *p, int value, unsigned long n) {
    u8 *q = p;
    while (n--) *q++ = (u8)value;
    return p;
}
void *memcpy(void *p, const void *s, unsigned long n) {
    u8 *q = p;
    const u8 *r = s;
    while (n--) *q++ = *r++;
    return p;
}
#include "pb_json.h"

#define STOCK_ROW_RVA       0x04bac588ULL
#define STOCK_TABLE_RVA     0x04b697a8ULL
#define STOCK_LAYOUT_COUNT  17u
#define STOCK_LOOK_COUNT    10u
#define STOCK_ROW_STRIDE    160u
#define PB_PATCH_F_RODATA   2u

struct stock_caption_spec {
    u32 id;
    u32 selector;
    u32 short_id;
    u32 long_id;
};

/* Verified directly from A6700 2.00 appFw.so @ 0x4b697a8 (ST, PT, NT, VV, VV2, FL, IN, SH, BW, SE). */
static const struct stock_caption_spec stock_specs[STOCK_LOOK_COUNT] = {
    {0x06abu, 0u, 0x021c658eu, 0x021c71ebu},
    {0x06acu, 1u, 0x021c6654u, 0x021c718eu},
    {0x06adu, 2u, 0x021c6434u, 0x021c7172u},
    {0x06aeu, 3u, 0x021c687bu, 0x021c71bcu},
    {0x06afu, 4u, 0x021c689au, 0x021c70ddu},
    {0x06b0u, 5u, 0x021c6cc9u, 0x021c725du},
    {0x06b1u, 6u, 0x021c6857u, 0x021c7129u},
    {0x06b2u, 7u, 0x021c6961u, 0x021c70fbu},
    {0x06b3u, 8u, 0x021c65f8u, 0x021c71a2u},
    {0x06b4u, 9u, 0x021c658au, 0x021c7273u},
};

struct stock_row_raw {
    u32 id;
    u32 caption;
    u32 reserved[16];
    u32 selector;
    u32 tail[21];
};
_Static_assert(sizeof(struct stock_row_raw) == STOCK_ROW_STRIDE, "Unexpected stock row layout");

struct state {
    u32 busy;
    u32 running;
    u32 uncertain;
    u32 switches;
    u32 reversions;
    u32 stock_patched;
    u32 stock_changes;
    u32 stock_rollbacks;
};

static const struct pb_look_fl23_refresh *subscriber(const struct pb_host_api *h) {
    return h->service_query(PB_LOOK_FL23_REFRESH, 1u);
}

static int valid_sub(const struct pb_host_api *h, const struct pb_look_fl23_refresh *f) {
    return !f || (f->boot == h->boot_generation && f->ctx && f->sync && f->read);
}

static void build_stock_recs(struct pb_patch_record recs[STOCK_LOOK_COUNT]) {
    memset(recs, 0, sizeof(struct pb_patch_record) * STOCK_LOOK_COUNT);
    for (u32 i = 0; i < STOCK_LOOK_COUNT; ++i) {
        recs[i].rva = STOCK_TABLE_RVA + (u64)i * STOCK_ROW_STRIDE + 4ULL;
        recs[i].len = 4u;
        recs[i].flags = PB_PATCH_F_RODATA;
        memcpy(recs[i].before, &stock_specs[i].short_id, 4u);
        memcpy(recs[i].after, &stock_specs[i].long_id, 4u);
    }
}

/* Returns 1 if stock 17-row table is active and all 10 built-in rows match expected ids/selectors/captions. */
static int probe_stock_table(const struct pb_host_api *h, int require_active_ptr,
                             u32 *full_out, u32 *short_out) {
    if (!h->app_bias || !h->mem_read_safe) return 0;
    if (require_active_ptr) {
        u32 count = 0;
        u64 ptr = 0;
        if (h->mem_read_safe(h->app_bias + STOCK_ROW_RVA + 0x40ULL, &count, 4u) ||
            h->mem_read_safe(h->app_bias + STOCK_ROW_RVA + 0x48ULL, &ptr, 8u))
            return 0;
        if (count != STOCK_LAYOUT_COUNT || ptr != h->app_bias + STOCK_TABLE_RVA)
            return 0;
    }
    u32 full = 0, sh = 0;
    for (u32 i = 0; i < STOCK_LOOK_COUNT; ++i) {
        struct stock_row_raw row;
        u64 va = h->app_bias + STOCK_TABLE_RVA + (u64)i * STOCK_ROW_STRIDE;
        if (h->mem_read_safe(va, &row, sizeof(row))) return 0;
        if (row.id != stock_specs[i].id || row.selector != stock_specs[i].selector) return 0;
        if (row.caption == stock_specs[i].long_id) ++full;
        else if (row.caption == stock_specs[i].short_id) ++sh;
        else return 0;
    }
    if (full + sh != STOCK_LOOK_COUNT || (full != 0u && full != STOCK_LOOK_COUNT)) return 0;
    if (full_out) *full_out = full;
    if (short_out) *short_out = sh;
    return 1;
}

static int observe(const struct pb_host_api *h, const struct state *s,
                   const struct pb_look_fl23_refresh *f, u32 show,
                   struct pb_look_fl23_status *out) {
    memset(out, 0, sizeof(*out));
    if (!valid_sub(h, f) || pb_look_names_enabled(h) != show) return 0;
    if (f) {
        return f->read(f->ctx, out) == PB_OK && out->verified && out->layout == 19u &&
               out->full == (show ? 12u : 0u) && out->short_count == (show ? 0u : 12u);
    }
    u32 full = 0, sh = 0;
    if (probe_stock_table(h, 1, &full, &sh)) {
        out->layout = STOCK_LAYOUT_COUNT;
        out->full = full;
        out->short_count = sh;
        out->changes = s->stock_changes;
        out->rollbacks = s->stock_rollbacks;
        out->verified = (full == (show ? STOCK_LOOK_COUNT : 0u) &&
                         sh == (show ? 0u : STOCK_LOOK_COUNT)) ? 1u : 0u;
        return out->verified != 0u;
    }
    if (s->stock_patched) return 0;
    /* Policy-only fallback when neither FL23 nor stock table is mapped/recognized. */
    out->verified = 1u;
    return 1;
}

static long sync_stock(const struct pb_host_api *h, struct state *s, u32 enable) {
    if (!h->patch_apply || !h->patch_revert) return PB_ERR_FATAL;
    struct pb_patch_record recs[STOCK_LOOK_COUNT];
    build_stock_recs(recs);
    u64 detail = 0;
    if (enable) {
        long rc = h->patch_apply(recs, STOCK_LOOK_COUNT, &detail);
        if (rc != PB_OK && rc != PB_OK_ALREADY) return rc;
        s->stock_patched = 1u;
        if (rc == PB_OK) s->stock_changes += STOCK_LOOK_COUNT;
        return PB_OK;
    } else {
        long rc = h->patch_revert(recs, STOCK_LOOK_COUNT, &detail);
        if (rc != PB_OK) return rc;
        if (s->stock_patched) s->stock_changes += STOCK_LOOK_COUNT;
        s->stock_patched = 0u;
        return PB_OK;
    }
}

static long publish(const struct pb_host_api *h, struct state *s,
                    const struct pb_look_fl23_refresh *f, u32 enable) {
    struct pb_look_fl23_status out = {0};
    long rc = h->service_register(PB_LOOK_NAME_POLICY, 1u, enable ? PB_LOOK_NAMES_ON : PB_LOOK_NAMES_OFF);
    if (rc != PB_OK) return rc;
    if (pb_look_names_enabled(h) != enable || subscriber(h) != f) return PB_ERR_FATAL;
    if (f) {
        /* If stock table was previously patched before FL23 started manually, cleanly revert it on disable. */
        if (!enable && s->stock_patched) {
            u32 sf = 0, ss = 0;
            if (probe_stock_table(h, 0, &sf, &ss) && sf == STOCK_LOOK_COUNT) {
                long rrc = sync_stock(h, s, 0u);
                if (rrc != PB_OK) return rrc;
            } else {
                s->stock_patched = 0u;
            }
        }
        if ((rc = f->sync(f->ctx)) != PB_OK) return rc;
        return observe(h, s, f, enable, &out) ? PB_OK : PB_ERR_FATAL;
    }
    u32 sf = 0, ss = 0;
    if (probe_stock_table(h, 1, &sf, &ss)) {
        if ((enable && sf != STOCK_LOOK_COUNT) || (!enable && ss != STOCK_LOOK_COUNT)) {
            rc = sync_stock(h, s, enable);
            if (rc != PB_OK) return rc;
        } else {
            s->stock_patched = enable ? 1u : 0u;
        }
    } else if (!enable && s->stock_patched) {
        return PB_ERR_UNCERTAIN;
    }
    return observe(h, s, f, enable, &out) ? PB_OK : PB_ERR_FATAL;
}

static long change(const struct pb_host_api *h, struct state *s, u32 enable, int cleanup) {
    if (s->uncertain) return PB_ERR_UNCERTAIN;
    if (cleanup && s->running) return -16;
    if (!enable && !cleanup && !s->running) return PB_ERR_NOTSUP;
    const struct pb_look_fl23_refresh *f = subscriber(h);
    void *old = h->service_query(PB_LOOK_NAME_POLICY, 1u);
    if (!valid_sub(h, f) || (old && old != PB_LOOK_NAMES_ON && old != PB_LOOK_NAMES_OFF) ||
        (old == PB_LOOK_NAMES_ON) != s->running)
        return PB_ERR_FATAL;
    struct pb_look_fl23_status out = {0};
    if (!observe(h, s, f, s->running, &out)) return PB_ERR_FATAL;
    if (s->running == enable) return PB_OK;
    long rc = publish(h, s, f, enable);
    if (rc == PB_OK) {
        s->running = enable;
        ++s->switches;
        return PB_OK;
    }
    if (h->service_query(PB_LOOK_NAME_POLICY, 1u) != old || s->stock_patched != s->running) {
        ++s->reversions;
        if (!f) ++s->stock_rollbacks;
        if (subscriber(h) != f || publish(h, s, f, s->running) != PB_OK) s->uncertain = 1u;
    }
    if (rc == PB_ERR_UNCERTAIN || !observe(h, s, f, s->running, &out)) s->uncertain = 1u;
    return s->uncertain ? PB_ERR_UNCERTAIN : rc;
}

static long resource(const struct pb_host_api *h, struct state *s, struct pb_resource_request *r) {
    if (!r || r->version != PB_RESOURCE_ABI || r->slot || r->input_bytes) return -22;
    if (r->action == PB_RESOURCE_CLEANUP) return change(h, s, 0u, 1);
    if (!r->output || r->output_cap < 320u) return -75;
    struct pb_buf b;
    jb_init(&b, (char *)r->output, r->output_cap);
    if (r->action == PB_RESOURCE_DESCRIBE)
        jb_str(&b, "{\"app_id\":\"com.powerbox.look_names_zh\",\"slot_count\":0,\"named\":[\"status\"]}");
    else if (r->action == PB_RESOURCE_LIST)
        jb_str(&b, "[]");
    else if (r->action == PB_RESOURCE_READ && r->name && pb_streq(r->name, "status", 16)) {
        const struct pb_look_fl23_refresh *f = subscriber(h);
        struct pb_look_fl23_status a = {0};
        int ok = observe(h, s, f, s->running, &a);
        jb_str(&b, "{\"schema\":2,\"running\":"); jb_u64(&b, s->running);
        jb_str(&b, ",\"enabled\":"); jb_u64(&b, pb_look_names_enabled(h));
        jb_str(&b, ",\"boot_gen\":"); jb_u64(&b, h->boot_generation);
        jb_str(&b, ",\"layout\":"); jb_u64(&b, a.layout);
        jb_str(&b, ",\"full\":"); jb_u64(&b, a.full);
        jb_str(&b, ",\"short\":"); jb_u64(&b, a.short_count);
        jb_str(&b, ",\"verified\":"); jb_u64(&b, (ok && !s->uncertain) ? 1u : 0u);
        jb_str(&b, ",\"changes\":"); jb_u64(&b, a.changes);
        jb_str(&b, ",\"switches\":"); jb_u64(&b, s->switches);
        jb_str(&b, ",\"rollbacks\":"); jb_u64(&b, a.rollbacks + s->reversions);
        jb_str(&b, "}");
    } else
        return -95;
    r->output_bytes = b.len;
    pb_strcopy(r->content_type, "application/json", sizeof(r->content_type));
    return 0;
}

__attribute__((visibility("default")))
long pb_app_entry(const struct pb_host_api *h, u32 op, u32 phase, void *arg) {
    if (!h || h->abi_version != PB_ABI_VER || !h->app_state || !h->boot_generation ||
        !h->service_query || !h->service_register || phase)
        return PB_ERR_FATAL;
    struct state *s = h->app_state;
    if (__atomic_exchange_n(&s->busy, 1u, __ATOMIC_ACQUIRE)) return -16;
    long rc = PB_ERR_NOTSUP;
    if (op == PB_OP_PROBE) {
        rc = PB_OK;
    } else if (op == PB_OP_RESOURCE) {
        rc = resource(h, s, arg);
    } else if (op == PB_OP_PHASE_RUN || op == PB_OP_STOP) {
        rc = change(h, s, op == PB_OP_PHASE_RUN ? 1u : 0u, 0);
        if (arg) ((struct pb_phase_result *)arg)->detail = s->switches;
    } else if (op == PB_OP_STATUS && arg) {
        struct pb_app_status *st = arg;
        st->running = s->running;
        st->hot_stop_ready = (s->running && !s->uncertain) ? 1u : 0u;
        st->generation = h->boot_generation;
        st->detail = s->switches;
        rc = PB_OK;
    }
    __atomic_store_n(&s->busy, 0u, __ATOMIC_RELEASE);
    return rc;
}
