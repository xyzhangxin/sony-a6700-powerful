/* PowerBox AP 29-Leaf Creative Look Publisher & A/B Persistent State (A6700 2.00).
 *
 * Bridges "pb.clook.registry" v1 to live A6700 2.00 AppFw / PowerBox 1.0.8 services:
 *   1. A/B atomic state persistence (/setting/pb/assets/com.powerbox.looks/state.a|b)
 *      with monotonic sequence + CRC-32 for active custom slot (19..28) and per-slot
 *      8-parameter Creative Look adjustments, keeping stock BK4 (0x02cf036f) safe (= ST).
 *   2. Build a main-selector plan only. This does not publish entries to the
 *      native editor or register choices inside Custom 1..6.
 *   3. PowerBox 1.0.8 pb.menu_hub v2 shared text client adapter so Custom Look labels
 *      coexist cleanly with PowerBox menu, FL23 1.6.4, and Shutter Sound 1.0.7.
 */
#ifndef PB_CLOOK_AP_PUBLISHER_H
#define PB_CLOOK_AP_PUBLISHER_H
#if defined(PB_CLOOK_DESKTOP_STORE_TEST) && (!__STDC_HOSTED__ || !defined(__APPLE__))
#error "Binding persistence is confined to the Mac storage tests"
#endif

#include "pb_clook_registry.h"

/* A6700 2.00 verified AppFw RVAs */
#define PB_A6700_CLOOK_LEAF_ENUM_CAP      96u          /* 0x22dd584: mov w2, #0x60 */
#define PB_A6700_CLOOK_VALSUP_INSERT_RVA  0x2fade2cULL /* native unordered_map insert/construct */
#define PB_A6700_CLOOK_VALSUP_LOOKUP_RVA  0x2fae2dcULL /* native value-support lookup */
#define PB_A6700_CLOOK_BK4_MAIN_KEY       0x02cf036fu  /* stock Creative Look BK4 key */

/* Creative Look menu row / resource IDs for pb.menu_hub v2 text resolution */
#define PB_CLOOK_MENU_ROW_ID              0x00000530u  /* PID 0x530 Creative Look */
#define PB_CLOOK_TITLE_RES_BASE           0x02009100u  /* synthetic non-colliding range for slots 19..28 */
#define PB_CLOOK_VALUE_RES_BASE           0x02009200u

/* ---- A/B Atomic Persistent State (PBLKS001) ---- */
#define PB_LOOK_STATE_MAGIC_LO            0x4B4C4250u  /* "PBLK" */
#define PB_LOOK_STATE_MAGIC_HI            0x31303053u  /* "S001" */
#define PB_LOOK_STATE_VER                 1u

struct pb_look_persist_state {
    uint32_t magic_lo;
    uint32_t magic_hi;
    uint32_t version;
    uint32_t seq;
    uint32_t active_selector;   /* 0 = stock/FL23, 19..28 = custom slot 1..10 */
    uint32_t enabled_mask;      /* 10-bit mask for custom slots 0..9 */
    uint32_t dmm_generation;    /* last published CP DMM generation */
    uint32_t reserved0;
    struct pb_clook_tweak_row tweaks[PB_CLOOK_CUSTOM_SLOTS]; /* 10 * 40 = 400 B */
    uint32_t crc32;
    uint32_t reserved1;
};

static inline void pb_look_state_init_default(struct pb_look_persist_state *st) {
    uint8_t *p = (uint8_t *)st;
    for (size_t i = 0; i < sizeof(*st); ++i) p[i] = 0u;
    st->magic_lo = PB_LOOK_STATE_MAGIC_LO;
    st->magic_hi = PB_LOOK_STATE_MAGIC_HI;
    st->version = PB_LOOK_STATE_VER;
    st->seq = 1u;
    st->active_selector = 0u;
    st->enabled_mask = 0x3FFu;
    st->crc32 = pb_look_crc32((const uint8_t *)st, sizeof(*st) - 8u);
}

static inline int pb_look_state_valid(const struct pb_look_persist_state *st) {
    if (!st) return 0;
    if (st->magic_lo != PB_LOOK_STATE_MAGIC_LO || st->magic_hi != PB_LOOK_STATE_MAGIC_HI) return 0;
    if (st->version != PB_LOOK_STATE_VER || st->seq == 0u) return 0;
    if (st->active_selector != 0u &&
        (st->active_selector < PB_CLOOK_CUSTOM_FIRST || st->active_selector > PB_CLOOK_EXT_LAST)) {
        return 0;
    }
    if ((st->enabled_mask & ~0x3FFu) != 0u) return 0;
    uint32_t want = pb_look_crc32((const uint8_t *)st, sizeof(*st) - 8u);
    return st->crc32 == want;
}

static inline void pb_look_state_seal(struct pb_look_persist_state *st) {
    st->magic_lo = PB_LOOK_STATE_MAGIC_LO;
    st->magic_hi = PB_LOOK_STATE_MAGIC_HI;
    st->version = PB_LOOK_STATE_VER;
    st->enabled_mask &= 0x3FFu;
    if (st->seq == 0u) st->seq = 1u;
    st->crc32 = pb_look_crc32((const uint8_t *)st, sizeof(*st) - 8u);
}

static inline void pb_look_copy_bytes(void *dst, const void *src, size_t n) {
    volatile uint8_t *d = (volatile uint8_t *)dst;
    const volatile uint8_t *s = (const volatile uint8_t *)src;
    for (size_t i = 0; i < n; ++i) d[i] = s[i];
}

/* Select newest valid state between A and B slots (returns 1 if A, 2 if B, 0 if neither). */
static inline uint32_t pb_look_state_pick_ab(const struct pb_look_persist_state *a, int a_ok,
                                             const struct pb_look_persist_state *b, int b_ok,
                                             struct pb_look_persist_state *out) {
    int va = a_ok && pb_look_state_valid(a);
    int vb = b_ok && pb_look_state_valid(b);
    if (va && vb) {
        if (b->seq > a->seq) { pb_look_copy_bytes(out, b, sizeof(*out)); return 2u; }
        pb_look_copy_bytes(out, a, sizeof(*out));
        return 1u;
    }
    if (va) { pb_look_copy_bytes(out, a, sizeof(*out)); return 1u; }
    if (vb) { pb_look_copy_bytes(out, b, sizeof(*out)); return 2u; }
    pb_look_state_init_default(out);
    return 0u;
}

/* Apply persisted tweaks into live registry entries (only active Custom 19..28 slots). */
static inline void pb_look_state_apply_to_registry(const struct pb_look_persist_state *st,
                                                   struct pb_clook_registry *reg) {
    if (!st || !reg || !pb_look_state_valid(st)) return;
    for (uint32_t s = 0; s < PB_CLOOK_CUSTOM_SLOTS; ++s) {
        uint8_t sel = (uint8_t)(PB_CLOOK_CUSTOM_FIRST + s);
        struct pb_clook_reg_entry *e = &reg->ext[sel - PB_CLOOK_EXT_FIRST];
        if (e->owner_kind == PB_CLOOK_OWNER_CUSTOM && (e->flags & PB_CLOOK_SLOT_F_ACTIVE)) {
            pb_look_copy_bytes(&e->tweaks, &st->tweaks[s], sizeof(e->tweaks));
        }
    }
}

/* ---- Main-selector plan (not an inner-field descriptor) & pb.menu_hub v2 Text Resolver ---- */
struct pb_clook_ap_plan {
    uint32_t total_leaves;      /* 17..29 (<= PB_A6700_CLOOK_LEAF_ENUM_CAP) */
    uint32_t custom_active;     /* 0..10 */
    uint32_t fl23_active;       /* 0..2 */
    uint32_t bk4_safe_selector; /* always <= 16 (maps 17..28 -> 0 ST) */
    uint32_t pairs[PB_CLOOK_TOTAL_LEAVES * 2u];
};

static inline long pb_clook_ap_build_plan(const struct pb_clook_registry *reg,
                                          uint32_t requested_selector,
                                          struct pb_clook_ap_plan *plan) {
    if (!reg || !plan) return -22;
    uint8_t *raw = (uint8_t *)plan;
    for (size_t i = 0; i < sizeof(*plan); ++i) raw[i] = 0u;

    uint32_t n = pb_clook_build_value_support_pairs(reg, plan->pairs, PB_CLOOK_TOTAL_LEAVES);
    if (n < PB_CLOOK_STOCK_COUNT || n > PB_CLOOK_TOTAL_LEAVES || n > PB_A6700_CLOOK_LEAF_ENUM_CAP) {
        return -22;
    }
    plan->total_leaves = n;
    for (uint32_t idx = 0; idx < PB_CLOOK_EXT_CAPACITY; ++idx) {
        const struct pb_clook_reg_entry *e = &reg->ext[idx];
        if (!(e->flags & PB_CLOOK_SLOT_F_ACTIVE)) continue;
        if (e->owner_kind == PB_CLOOK_OWNER_FL23) plan->fl23_active += 1u;
        else if (e->owner_kind == PB_CLOOK_OWNER_CUSTOM) plan->custom_active += 1u;
    }
    plan->bk4_safe_selector = pb_clook_bk4_fallback((uint8_t)(requested_selector & 0xFFu));
    return 0;
}

/* Inner "Look" field only. Keep the native main selector (10..15) and
 * native base (0..9) distinct from the external asset index (1..10).
 * The first trial exposes a single shared asset. Never persist an extended
 * asset identifier into a Sony base field. No native menu binding here. */
#define PB_CLOOK_USER_COUNT 6u
#define PB_CLOOK_BASE_COUNT 10u
struct pb_clook_binding {
    uint8_t base, asset;
    struct pb_clook_tweak_row tweaks;
};
struct pb_clook_editor {
    uint32_t revision, generation;
    uint8_t user, trial, open;
    struct pb_clook_binding draft;
    char title[68];
};

static inline int pb_clook_editor_begin(struct pb_clook_editor *ed,
        const struct pb_clook_registry *reg, uint32_t generation, uint32_t bank_mask,
        uint32_t main_selector, uint32_t trial, const struct pb_clook_binding *saved) {
    if (!ed || !reg || !saved || ed->open || !generation ||
        reg->version != PB_CLOOK_REG_SERVICE_VER || main_selector < 10 ||
        main_selector >= 10 + PB_CLOOK_USER_COUNT || !trial || trial > PB_CLOOK_CUSTOM_SLOTS)
        return -22;
    uint32_t user = main_selector - 10;
    const struct pb_clook_binding *prior = &saved[user];
    if (prior->base >= PB_CLOOK_BASE_COUNT || (prior->asset && (prior->asset != trial || prior->base)))
        return -22;
    uint32_t sel = PB_CLOOK_CUSTOM_FIRST + trial - 1;
    const struct pb_clook_reg_entry *e = pb_clook_reg_lookup(reg, sel);
    if (!(bank_mask & (1u << (trial-1))) || !e || !(e->flags & PB_CLOOK_SLOT_F_VISIBLE) ||
        e->owner_kind != PB_CLOOK_OWNER_CUSTOM || e->selector != sel ||
        e->cp_mode != PB_CLOOK_CP_MODE_BASE + trial - 1 || !e->name_utf8[0]) return -2;
    ed->revision = reg->revision;
    ed->generation = generation;
    ed->user = (uint8_t)user;
    ed->trial = (uint8_t)trial;
    ed->draft = *prior;
    ed->title[0] = (char)('0' + trial/10);
    ed->title[1] = (char)('0' + trial%10);
    ed->title[2] = ' ';
    pb_clook_copy_cstr(ed->title+3, e->name_utf8, sizeof(e->name_utf8));
    ed->open = 1;
    return 0;
}

/* Forward order is ST ... SE, trial, ST. Reverse is exactly symmetric.
 * For trial previews the renderer receives ST plus a separate asset index. */
static inline int pb_clook_editor_move(struct pb_clook_editor *ed,
        const struct pb_clook_registry *reg, uint32_t generation, int delta) {
    if (!ed || !ed->open || !reg || (delta != 1 && delta != -1)) return -22;
    if (reg->revision != ed->revision || generation != ed->generation) return -11;
    int pos = ed->draft.asset ? (int)PB_CLOOK_BASE_COUNT : ed->draft.base;
    const int count = PB_CLOOK_BASE_COUNT + 1;
    pos = (pos + delta + count) % count;
    ed->draft.asset = pos == PB_CLOOK_BASE_COUNT ? ed->trial : 0;
    ed->draft.base = ed->draft.asset ? 0 : (uint8_t)pos;
    return 0;
}

static inline int pb_clook_editor_finish(struct pb_clook_editor *ed,
        const struct pb_clook_registry *reg, uint32_t generation, uint32_t main_selector,
        struct pb_clook_binding *saved, int confirm) {
    if (!ed || !ed->open) return -22;
    ed->open = 0;
    if (!confirm) return 0;
#ifndef PB_CLOOK_DESKTOP_STORE_TEST
    (void)reg; (void)generation; (void)main_selector; (void)saved;
    return -22;
#else
    if (!reg || !saved || ed->user >= PB_CLOOK_USER_COUNT ||
        main_selector != 10u + ed->user || reg->revision != ed->revision ||
        generation != ed->generation) return -11;
    saved[ed->user] = ed->draft;
    return 0;
#endif
}

/* Inner-field event adapter. The UI owns one session, including its serial,
 * across all six editors. Only the host may issue a transient render, restore
 * the prior render, or persist one binding. A request is not a receipt. */
enum pb_clook_event {
    PB_LOOK_OPEN=1, PB_LOOK_UP, PB_LOOK_DOWN, PB_LOOK_CANCEL, PB_LOOK_OK
};
enum pb_clook_effect {
    PB_LOOK_IDLE=0, PB_LOOK_PREVIEW, PB_LOOK_RESTORE, PB_LOOK_SAVE
};
struct pb_clook_request {
    uint32_t serial, main_selector, generation, revision;
    enum pb_clook_effect effect;
    struct pb_clook_binding value;
};
struct pb_clook_session {
    struct pb_clook_editor editor;
    struct pb_clook_request pending;
    struct pb_clook_binding original;
    uint32_t serial;
    uint8_t uncertain;
};

static inline int pb_clook_binding_equal(const struct pb_clook_binding *a,
                                          const struct pb_clook_binding *b) {
    if (a->asset != b->asset || a->base != b->base) return 0;
    for (uint32_t i=0; i<8; ++i)
        if (a->tweaks.live[i] != b->tweaks.live[i] ||
            a->tweaks.inhibited[i] != b->tweaks.inhibited[i]) return 0;
    return 1;
}

static inline int pb_clook_session_allowed(struct pb_clook_session *s,
        const struct pb_clook_registry *reg, uint32_t generation, uint32_t mask,
        uint32_t main_selector, const struct pb_clook_binding *saved,
        enum pb_clook_event event, uint32_t allowed) {
    if (!s || !reg || !saved) return -22;
    if (s->uncertain || s->pending.effect || s->serial == UINT32_MAX) return -16;
    struct pb_clook_editor *ed=&s->editor;
    if (event == PB_LOOK_OPEN) {
        int rc=pb_clook_editor_begin(ed,reg,generation,mask,main_selector,4,saved);
        if (!rc) s->original=ed->draft;
        return rc;
    }
    if (!ed->open || ed->user >= PB_CLOOK_USER_COUNT) return -22;
    if (main_selector != 10u+ed->user || reg->revision != ed->revision ||
        generation != ed->generation || !(mask & 8u) ||
        !pb_clook_binding_equal(&s->original,&saved[ed->user])) {
        s->uncertain=1;
        return -11;
    }
    struct pb_clook_request req={0};
    if (event==PB_LOOK_UP || event==PB_LOOK_DOWN) {
        struct pb_clook_editor next=*ed;
        /* One detent may traverse several inhibited entries. Do not issue
         * intermediate render requests or use a native index beyond SE. */
        unsigned steps=0;
        while (steps++ <= PB_CLOOK_BASE_COUNT) {
            int rc=pb_clook_editor_move(&next,reg,generation,event==PB_LOOK_UP ? -1 : 1);
            if (rc) return rc;
            if (pb_clook_binding_equal(&next.draft,&ed->draft)) return 0;
            if (allowed & (1u << (next.draft.asset ? PB_CLOOK_BASE_COUNT : next.draft.base)))
                break;
        }
        req.effect=PB_LOOK_PREVIEW;
        req.value=next.draft;
    } else if (event==PB_LOOK_CANCEL
#ifndef PB_CLOOK_DESKTOP_STORE_TEST
               || event==PB_LOOK_OK
#endif
    ) {
        /* The on-camera trial has no commit operation. Even OK must
         * restore the entry render and wait for its independent receipt. */
        req.effect=PB_LOOK_RESTORE;
        req.value=s->original;
#ifdef PB_CLOOK_DESKTOP_STORE_TEST
    } else if (event==PB_LOOK_OK) {
        if (!(allowed & (1u << (ed->draft.asset ? PB_CLOOK_BASE_COUNT : ed->draft.base))))
            return -11;
        if (pb_clook_binding_equal(&ed->draft,&s->original)) {
            ed->open=0;
            return 0;
        }
        req.effect=PB_LOOK_SAVE;
        req.value=ed->draft;
#endif
    } else return -22;
    req.main_selector=main_selector;
    req.generation=generation;
    req.revision=reg->revision;
    req.serial=++s->serial;
    s->pending=req;
    return (int)req.effect;
}

/* Full-availability entry for old offline callers. */
static inline int pb_clook_session_event(struct pb_clook_session *s,
        const struct pb_clook_registry *reg, uint32_t generation, uint32_t mask,
        uint32_t main_selector, const struct pb_clook_binding *saved, enum pb_clook_event event) {
    return pb_clook_session_allowed(s,reg,generation,mask,main_selector,saved,event,0x7ffu);
}

/* The host must read back actual render state (or durable state for SAVE).
 * A delayed receipt cannot advance another user or a later edit. Unknown
 * results require resync from the host, never an automatic retry. */
static inline int pb_clook_session_receipt(struct pb_clook_session *s,
        const struct pb_clook_registry *reg, struct pb_clook_binding *saved,
        const struct pb_clook_request *actual, int status) {
    if (!s || !reg || !saved || !actual || s->uncertain || !s->editor.open ||
        !s->pending.effect || actual->serial != s->pending.serial) return -22;
    const struct pb_clook_request *q=&s->pending;
#ifndef PB_CLOOK_DESKTOP_STORE_TEST
    if (q->effect!=PB_LOOK_PREVIEW && q->effect!=PB_LOOK_RESTORE) {
        s->uncertain=1;
        return -22;
    }
#endif
    struct pb_clook_editor *ed=&s->editor;
    if (status || ed->user>=PB_CLOOK_USER_COUNT || actual->effect!=q->effect ||
        actual->main_selector!=q->main_selector || actual->generation!=ed->generation ||
        actual->revision!=ed->revision || reg->revision!=ed->revision ||
        !pb_clook_binding_equal(&s->original,&saved[ed->user]) ||
        !pb_clook_binding_equal(&actual->value,&q->value)) {
        s->uncertain=1;
        return -11;
    }
    enum pb_clook_effect completed=q->effect;
    s->pending.effect=PB_LOOK_IDLE;
    ed->draft=actual->value;
    if (completed==PB_LOOK_PREVIEW) return 0;
    return pb_clook_editor_finish(ed,reg,actual->generation,actual->main_selector,
                                   saved,completed==PB_LOOK_SAVE);
}

/* pb.menu_hub v2 radio_text callback: resolves UTF-8 display name for custom selectors 19..28.
 * Returns NULL for stock (0..16) and FL23 (17..18) so native & FL23 labels remain untouched. */
static inline const char *pb_clook_hub_radio_text(unsigned int item_id, void *ctx) {
    const struct pb_clook_registry *reg = (const struct pb_clook_registry *)ctx;
    if (!reg) return (const char *)0;
    uint32_t sel = 0u;
    if (item_id >= PB_CLOOK_CUSTOM_FIRST && item_id <= PB_CLOOK_EXT_LAST) {
        sel = item_id;
    } else if (item_id >= PB_CLOOK_TITLE_RES_BASE &&
               item_id < PB_CLOOK_TITLE_RES_BASE + PB_CLOOK_CUSTOM_SLOTS) {
        sel = PB_CLOOK_CUSTOM_FIRST + (item_id - PB_CLOOK_TITLE_RES_BASE);
    } else {
        return (const char *)0;
    }
    const struct pb_clook_reg_entry *e = pb_clook_reg_lookup(reg, sel);
    if (!e || e->owner_kind != PB_CLOOK_OWNER_CUSTOM || !e->name_utf8[0]) return (const char *)0;
    return e->name_utf8;
}

/* pb.menu_hub v2 main_text callback: resolves short label or display name on parent row. */
static inline const char *pb_clook_hub_main_text(unsigned int row_id, unsigned int value_id, void *ctx) {
    if (row_id != PB_CLOOK_MENU_ROW_ID) return (const char *)0;
    const struct pb_clook_registry *reg = (const struct pb_clook_registry *)ctx;
    if (!reg) return (const char *)0;
    uint32_t sel = 0u;
    if (value_id >= PB_CLOOK_CUSTOM_FIRST && value_id <= PB_CLOOK_EXT_LAST) {
        sel = value_id;
    } else if (value_id >= PB_CLOOK_VALUE_RES_BASE &&
               value_id < PB_CLOOK_VALUE_RES_BASE + PB_CLOOK_CUSTOM_SLOTS) {
        sel = PB_CLOOK_CUSTOM_FIRST + (value_id - PB_CLOOK_VALUE_RES_BASE);
    } else {
        return (const char *)0;
    }
    const struct pb_clook_reg_entry *e = pb_clook_reg_lookup(reg, sel);
    if (!e || e->owner_kind != PB_CLOOK_OWNER_CUSTOM) return (const char *)0;
    return e->short_label[0] ? e->short_label : (e->name_utf8[0] ? e->name_utf8 : (const char *)0);
}

#endif /* PB_CLOOK_AP_PUBLISHER_H */
