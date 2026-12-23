/* PowerBox AP Shared Creative Look Registry Service ("pb.clook.registry" v1).
 *
 * Thin shared AP arbitration layer so com.powerbox.fl23 (selectors 17..18) and
 * com.powerbox.looks (10 independent selectors 19..28) coexist cleanly without
 * pb_addr_claim collisions and without touching stock Custom 1..6 (selectors 10..15).
 */
#ifndef PB_CLOOK_REGISTRY_H
#define PB_CLOOK_REGISTRY_H

#include "pb_look_format.h"

#define PB_CLOOK_REG_SERVICE_NAME   "pb.clook.registry"
#define PB_CLOOK_REG_SERVICE_VER    1u
#define PB_CLOOK_EXT_FIRST          PB_CLOOK_FL23_FIRST /* 17 */
#define PB_CLOOK_EXT_LAST           (PB_CLOOK_CUSTOM_FIRST + PB_CLOOK_CUSTOM_SLOTS - 1u) /* 28 */
#define PB_CLOOK_EXT_CAPACITY       (PB_CLOOK_FL23_COUNT + PB_CLOOK_CUSTOM_SLOTS) /* 12 */

#define PB_CLOOK_OWNER_NONE         0u
#define PB_CLOOK_OWNER_FL23         1u
#define PB_CLOOK_OWNER_CUSTOM       2u

#define PB_CLOOK_SLOT_F_ACTIVE      (1u << 0)
#define PB_CLOOK_SLOT_F_VISIBLE     (1u << 1)
#define PB_CLOOK_SLOT_F_CUSTOM_ICON (1u << 2)

#ifdef PB_NC_INNER_TRIAL
/* PB-only, volatile membership. No stock selector or persistent base value. */
#define PB_CLOOK_SLOT_F_INNER_ONE (1u << 3)
#endif

/* Per-extended-slot live adjustment values (8 Creative Look tuning params) */
struct pb_clook_tweak_row {
    int32_t  live[8];      /* Contrast, Highlight, Shadow, Fade, Sat, Sharp, Range, Clarity */
    uint8_t  inhibited[8]; /* 0=editable, 1=grayed out */
};

struct pb_clook_reg_entry {
    uint8_t  selector;         /* 17..28 */
    uint8_t  cp_mode;          /* 19..20 (FL23) or 240..249 (Custom 1..10) */
    uint8_t  owner_kind;       /* PB_CLOOK_OWNER_* */
    uint8_t  flags;            /* PB_CLOOK_SLOT_F_* */
    uint32_t icon_resource_id; /* stock UXD ID or dynamic slot icon ID */
    char     name_utf8[64];
    char     short_label[8];
    char     makernote_tag[16];
    uint8_t  icon_mask[PB_LOOK_ICON_BYTES];
    uint8_t  pad[2];
    struct pb_clook_tweak_row tweaks;
};

struct pb_clook_registry {
    uint32_t version;
    uint32_t revision;         /* bumped on any registration or hot metadata change */
    uint32_t dmm_generation;   /* synced from CP DMM publish */
    uint32_t active_ext_count; /* number of active entries in 17..28 */
    struct pb_clook_reg_entry ext[PB_CLOOK_EXT_CAPACITY]; /* index = selector - 17 */
};

static inline void pb_clook_reg_init(struct pb_clook_registry *reg) {
    uint8_t *p = (uint8_t *)reg;
    for (size_t i = 0; i < sizeof(*reg); ++i) p[i] = 0u;
    reg->version = PB_CLOOK_REG_SERVICE_VER;
}

static inline void pb_clook_copy_cstr(char *dst, const char *src, size_t cap) {
    if (!dst || cap == 0u) return;
    size_t i = 0;
    if (src) {
        for (; i + 1u < cap && src[i] != '\0'; ++i) dst[i] = src[i];
    }
    dst[i] = '\0';
}

/* Register an extended Creative Look slot (17..18 for FL23, 19..28 for Custom Looks).
 * Strictly refuses touching stock 0..16 (including Custom 1..6 = 10..15) and enforces owner isolation. */
static inline long pb_clook_reg_register(struct pb_clook_registry *reg,
                                         uint8_t selector, uint8_t cp_mode,
                                         uint8_t owner_kind, uint8_t flags,
                                         uint32_t icon_res_id,
                                         const char *name_utf8,
                                         const char *short_label,
                                         const char *makernote_tag,
                                         const uint8_t *icon_mask_494) {
    if (!reg || selector < PB_CLOOK_EXT_FIRST || selector > PB_CLOOK_EXT_LAST) return -22;
    if (owner_kind == PB_CLOOK_OWNER_FL23) {
        if (selector > 18u || (cp_mode != PB_CLOOK_CP_MODE_FL2 && cp_mode != PB_CLOOK_CP_MODE_FL3)) return -22;
    } else if (owner_kind == PB_CLOOK_OWNER_CUSTOM) {
        if (selector < PB_CLOOK_CUSTOM_FIRST ||
            cp_mode != (uint8_t)(PB_CLOOK_CP_MODE_BASE + (selector - PB_CLOOK_CUSTOM_FIRST))) {
            return -22;
        }
    } else {
        return -22;
    }

    uint32_t idx = (uint32_t)(selector - PB_CLOOK_EXT_FIRST);
    struct pb_clook_reg_entry *e = &reg->ext[idx];
    if (e->owner_kind != PB_CLOOK_OWNER_NONE && e->owner_kind != owner_kind) return -16; /* EBUSY */

    uint32_t was_active = (e->flags & PB_CLOOK_SLOT_F_ACTIVE) ? 1u : 0u;
    e->selector = selector;
    e->cp_mode = cp_mode;
    e->owner_kind = owner_kind;
#ifdef PB_NC_INNER_TRIAL
    flags &= (uint8_t)~PB_CLOOK_SLOT_F_INNER_ONE;
#endif
    e->flags = (uint8_t)(flags | PB_CLOOK_SLOT_F_ACTIVE);
    e->icon_resource_id = icon_res_id;
    pb_clook_copy_cstr(e->name_utf8, name_utf8, sizeof(e->name_utf8));
    pb_clook_copy_cstr(e->short_label, short_label, sizeof(e->short_label));
    pb_clook_copy_cstr(e->makernote_tag, makernote_tag, sizeof(e->makernote_tag));
    if (icon_mask_494 && (flags & PB_CLOOK_SLOT_F_CUSTOM_ICON)) {
        for (size_t i = 0; i < PB_LOOK_ICON_BYTES; ++i) e->icon_mask[i] = icon_mask_494[i];
    }
    if (!was_active) reg->active_ext_count += 1u;
    reg->revision += 1u;
    return 0;
}

static inline long pb_clook_reg_unregister(struct pb_clook_registry *reg,
                                           uint8_t selector, uint8_t owner_kind) {
    if (!reg || selector < PB_CLOOK_EXT_FIRST || selector > PB_CLOOK_EXT_LAST) return -22;
    uint32_t idx = (uint32_t)(selector - PB_CLOOK_EXT_FIRST);
    struct pb_clook_reg_entry *e = &reg->ext[idx];
    if (e->owner_kind == PB_CLOOK_OWNER_NONE) return 0;
    if (e->owner_kind != owner_kind) return -13; /* EACCES */
    if ((e->flags & PB_CLOOK_SLOT_F_ACTIVE) && reg->active_ext_count > 0u) {
        reg->active_ext_count -= 1u;
    }
    uint8_t *p = (uint8_t *)e;
    for (size_t i = 0; i < sizeof(*e); ++i) p[i] = 0u;
    reg->revision += 1u;
    return 0;
}

/* Unified lookup for OSD_CAVE / extern_menu / remote_presenter (replaces hardcoded 17|18 checks) */
static inline const struct pb_clook_reg_entry *pb_clook_reg_lookup(
        const struct pb_clook_registry *reg, uint32_t selector) {
    if (!reg || selector < PB_CLOOK_EXT_FIRST || selector > PB_CLOOK_EXT_LAST) return NULL;
    const struct pb_clook_reg_entry *e = &reg->ext[selector - PB_CLOOK_EXT_FIRST];
    return (e->flags & PB_CLOOK_SLOT_F_ACTIVE) ? e : NULL;
}

/* Lookup for extern_menu 8 refreshers where x19 = selector * 12 (204..336) */
static inline const struct pb_clook_reg_entry *pb_clook_reg_lookup_x19_stride12(
        const struct pb_clook_registry *reg, uint32_t x19_off) {
    if (x19_off < PB_CLOOK_EXT_FIRST * 12u || x19_off > PB_CLOOK_EXT_LAST * 12u) return NULL;
    if ((x19_off % 12u) != 0u) return NULL;
    return pb_clook_reg_lookup(reg, x19_off / 12u);
}

/* Safe BK4 persistence fallback: stock 0..16 preserved verbatim, extended 17..28 fallback to ST(0) */
static inline uint8_t pb_clook_bk4_fallback(uint8_t selector) {
    return (selector >= PB_CLOOK_EXT_FIRST) ? 0u : selector;
}

/* Build native (selector, 1) pairs for A6700 0x2fade2c value-support map (0..28, max 29 entries) */
static inline uint32_t pb_clook_build_value_support_pairs(const struct pb_clook_registry *reg,
                                                          uint32_t *out_pairs_u32,
                                                          uint32_t max_entries) {
    if (!reg || !out_pairs_u32 || max_entries < PB_CLOOK_STOCK_COUNT) return 0u;
    uint32_t count = 0u;
    /* Always include all 17 stock entries (0..16, preserving Custom 1..6 untouched) */
    for (uint32_t v = 0u; v < PB_CLOOK_STOCK_COUNT; ++v) {
        out_pairs_u32[count * 2u + 0u] = v;
        out_pairs_u32[count * 2u + 1u] = 1u;
        ++count;
    }
    /* Append every active extended slot (17..18 FL23 and/or 19..28 Custom Looks) */
    for (uint32_t s = PB_CLOOK_EXT_FIRST; s <= PB_CLOOK_EXT_LAST && count < max_entries; ++s) {
        if (pb_clook_reg_lookup(reg, s) != NULL) {
            out_pairs_u32[count * 2u + 0u] = s;
            out_pairs_u32[count * 2u + 1u] = 1u;
            ++count;
        }
    }
    return count;
}

#endif /* PB_CLOOK_REGISTRY_H */
