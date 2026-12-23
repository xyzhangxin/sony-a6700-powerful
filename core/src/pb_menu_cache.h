/* A6700 2.00 menu cache preparation for the private PowerBox IDs. */
#ifndef PB_MENU_CACHE_H
#define PB_MENU_CACHE_H

#define PB_CACHE_ROW_BASE          0x8388738ULL
#define PB_CACHE_ROW_BOUND         0x8394A08ULL
#define PB_CACHE_LEAF_BASE         0x8352340ULL
#define PB_CACHE_LEAF_BOUND        0x8387D58ULL
#define PB_CACHE_ROW_HOLDER        0x4E6A460ULL
#define PB_CACHE_LEAF_HOLDER       0x4EA35D8ULL
#define PB_CACHE_ROW_SEEN          0x4EADB28ULL
#define PB_CACHE_LEAF_SEEN         0x4F18040ULL
#define PB_CACHE_ROW_SEEN_BASE     0x8394A18ULL
#define PB_CACHE_LEAF_SEEN_BASE    0x8394A50ULL
#define PB_CACHE_ROW_FIND          0x22E3518ULL
#define PB_CACHE_LEAF_FIND         0x22E3550ULL
#define PB_CACHE_CUTOFF_HOLDER     0x4EBBE18ULL
#define PB_CACHE_CUTOFF            0x3757B0CULL

struct pb_native_cache_slot {
    u8 flags[16];
    u64 first_leaf;
};
_Static_assert(sizeof(struct pb_native_cache_slot) == 24u, "native menu cache slot");

struct pb_native_cache_entry {
    u64 target;
    struct pb_native_cache_slot slot;
};

struct pb_native_seen {
    u64 base;
    u64 (*find)(u64, const u32 *);
};

static int pb_menu_cache_ref(u64 holder, u64 expected) {
    u64 address = 0;
    return pb_mem_read_safe(holder, &address, sizeof(address)) == 0 && address == expected;
}

static int pb_menu_cache_seen(u64 bias, u64 holder, u64 base, u64 lookup, struct pb_native_seen *seen) {
    static const u32 prologue[] = {0xa9bf7bfdu, 0xaa0103e2u, 0x910003fdu, 0xb9400024u};
    u32 code[4];
    u64 header[2];
    seen->base = bias + base;
    if (!pb_menu_cache_ref(bias + holder, seen->base) ||
        pb_mem_read_safe(seen->base, header, sizeof(header)) != 0 || !header[0] || !header[1] ||
        pb_mem_read_safe(bias + lookup, code, sizeof(code)) != 0 ||
        !pb_memeq((const u8 *)code, (const u8 *)prologue, sizeof(code))) return 0;
    seen->find = (u64 (*)(u64, const u32 *))(bias + lookup);
    return 1;
}

static int pb_menu_cache_target(struct pb_native_cache_entry *entry, u64 base, u64 bytes,
                                u32 id, const struct pb_native_seen *seen) {
    const struct pb_native_cache_slot empty = {0};
    struct pb_native_cache_slot current;
    u64 offset = (u64)id * sizeof(current);
    if (offset + sizeof(current) > bytes || seen->find(seen->base, &id)) return 0;
    entry->target = base + offset;
    return pb_mem_read_safe(entry->target, &current, sizeof(current)) == 0 &&
           pb_memeq((const u8 *)&current, (const u8 *)&empty, sizeof(current));
}

/* Called only on the original model construction path while it owns model_lock.
 * Preflight all empty and unvisited slots before preparing any native cache entry.
 * The row root and map membership are still unpublished at this point. */
static long pb_menu_prepare_native_cache(u64 bias) {
    struct pb_native_seen rows, leaves;
    u32 cutoff = 0, common_helper[2];
    if (!pb_menu_cache_ref(bias + PB_CACHE_ROW_HOLDER, bias + PB_CACHE_ROW_BASE) ||
        !pb_menu_cache_ref(bias + PB_CACHE_LEAF_HOLDER, bias + PB_CACHE_LEAF_BASE) ||
        !pb_menu_cache_ref(bias + PB_CACHE_CUTOFF_HOLDER, bias + PB_CACHE_CUTOFF) ||
        pb_mem_read_safe(bias + PB_CACHE_CUTOFF, &cutoff, sizeof(cutoff)) != 0 || cutoff != 0x535u ||
        pb_mem_read_safe(bias + PB_MENU_COMMON_HELPER_RVA, common_helper, sizeof(common_helper)) != 0 ||
        common_helper[0] != 0x52800020u || common_helper[1] != 0xd65f03c0u ||
        !pb_menu_cache_seen(bias, PB_CACHE_ROW_SEEN, PB_CACHE_ROW_SEEN_BASE, PB_CACHE_ROW_FIND, &rows) ||
        !pb_menu_cache_seen(bias, PB_CACHE_LEAF_SEEN, PB_CACHE_LEAF_SEEN_BASE, PB_CACHE_LEAF_FIND, &leaves)) return -95;

    struct pb_native_cache_entry plan[PB_MENU_ROW_COUNT + PB_TOTAL_LEAVES];
    memset(plan, 0, sizeof(plan));
    u32 count = 0;
    for (u32 group = 0; group < PB_MENU_ROW_COUNT; ++group) {
        struct pb_native_cache_entry *row = &plan[count++];
        const u8 *row_desc = g_pb_row_descs[group];
        u32 row_id = g_pb_groups[group].row;
        if (row_id < cutoff || !pb_u64_le(row_desc + 0x68) ||
            pb_u64_le(row_desc + 0x98) || pb_u64_le(row_desc + 0xA0) ||
            pb_u64_le(row_desc + 0x48) != (u64)g_pb_groups[group].leaves ||
            !pb_menu_cache_target(row, bias + PB_CACHE_ROW_BASE, PB_CACHE_ROW_BOUND - PB_CACHE_ROW_BASE,
                                  row_id, &rows)) return -16;
        /* The row getter is present. Its optional selector and alternate callbacks are absent. */
        row->slot.flags[4] = 1;
        for (u32 index = 0; index < g_pb_groups[group].count; ++index) {
            struct pb_native_cache_entry *leaf = &plan[count++];
            const u8 *leaf_desc = g_pb_groups[group].leaves[index];
            u32 id;
            memcpy(&id, leaf_desc, sizeof(id));
            u64 inhibit = pb_u64_le(leaf_desc + 0x80);
            if (pb_u64_le(leaf_desc + 0x40) != bias + PB_MENU_COMMON_HELPER_RVA ||
                pb_u64_le(leaf_desc + 0x58) || pb_u64_le(leaf_desc + 0x98) ||
                !inhibit || pb_u64_le(leaf_desc + 0x88) != inhibit ||
                !pb_menu_cache_target(leaf, bias + PB_CACHE_LEAF_BASE, PB_CACHE_LEAF_BOUND - PB_CACHE_LEAF_BASE,
                                      id, &leaves)) return -16;
            /* These rows use the stock fallback predicate and the always-active helper. */
            leaf->slot.flags[1] = 1;
            leaf->slot.flags[2] = 1;
            if (index == 0u) row->slot.first_leaf = leaf->target;
        }
    }
    for (u32 i = 0; i < count; ++i) {
        struct pb_native_cache_slot readback;
        memcpy((void *)plan[i].target, &plan[i].slot, sizeof(readback));
        if (pb_mem_read_safe(plan[i].target, &readback, sizeof(readback)) != 0 ||
            !pb_memeq((const u8 *)&readback, (const u8 *)&plan[i].slot, sizeof(readback))) {
            for (u32 j = 0; j <= i; ++j) memset((void *)plan[j].target, 0, sizeof(readback));
            return -5;
        }
    }
    return 0;
}

#endif
