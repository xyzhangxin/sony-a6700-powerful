#ifndef CUSTOM_SOUND_MENU_REGISTRATION_H
#define CUSTOM_SOUND_MENU_REGISTRATION_H

#include <stdint.h>

/* appFw link-time offsets.  The caller supplies the measured runtime bias;
 * these are not absolute addresses and must never be called without it. */
#define CSND_ROW_MAP_HOLDER_OFFSET 0x4ED20F0ull
#define CSND_LEAF_MAP_HOLDER_OFFSET 0x4E490C8ull
#define CSND_PARENT_MAP_HOLDER_OFFSET 0x4EDE648ull
#define CSND_MAP_INSERT_16_OFFSET 0x236BB6Cull
#define CSND_MAP_INSERT_8_OFFSET 0x236C4BCull
#define CSND_SOUND_OPTION_ROW_ID 0x23D7u
#define CSND_SOUND_OPTION_LEAF_BASE 0x23D8u
#define CSND_SOUND_OPTION_LEAF_COUNT 11u
#define CSND_SOUND_OPTION_ROW_OFFSET 0x3781000ull
#define CSND_SOUND_OPTION_LEAF_OFFSET 0x3781200ull
#define CSND_SOUND_OPTION_LEAF_STRIDE 0xA0ull

struct csnd_menu_pair16 {
    uint32_t id;
    uint32_t zero;
    uint64_t address;
};

struct csnd_menu_pair8 {
    uint32_t id;
    uint32_t parent;
};

/* Native insertion is duplicate-safe. The caller owns the mapped descriptors. */
static int csnd_insert_sound_options_menu(uintptr_t bias, uint32_t leaf_count) {
    typedef void (*insert16_fn)(uintptr_t, const struct csnd_menu_pair16 *,
                                const struct csnd_menu_pair16 *);
    typedef void (*insert8_fn)(uintptr_t, const struct csnd_menu_pair8 *,
                               const struct csnd_menu_pair8 *);
    struct csnd_menu_pair16 row;
    struct csnd_menu_pair16 leaves[CSND_SOUND_OPTION_LEAF_COUNT];
    struct csnd_menu_pair8 parents[CSND_SOUND_OPTION_LEAF_COUNT];
    uintptr_t row_map, leaf_map, parent_map;
    insert16_fn insert16;
    insert8_fn insert8;

    if ((bias & 4095u) || leaf_count < 2 || leaf_count > CSND_SOUND_OPTION_LEAF_COUNT)
        return -22;
    row_map = *(const uintptr_t *)(bias + CSND_ROW_MAP_HOLDER_OFFSET);
    leaf_map = *(const uintptr_t *)(bias + CSND_LEAF_MAP_HOLDER_OFFSET);
    parent_map = *(const uintptr_t *)(bias + CSND_PARENT_MAP_HOLDER_OFFSET);
    if (!row_map || !leaf_map || !parent_map) return -116;
    insert16 = (insert16_fn)(bias + CSND_MAP_INSERT_16_OFFSET);
    insert8 = (insert8_fn)(bias + CSND_MAP_INSERT_8_OFFSET);

    row.id = CSND_SOUND_OPTION_ROW_ID;
    row.zero = 0;
    row.address = bias + CSND_SOUND_OPTION_ROW_OFFSET;
    for (uint32_t index = 0; index < leaf_count; ++index) {
        leaves[index].id = CSND_SOUND_OPTION_LEAF_BASE + index;
        leaves[index].zero = 0;
        leaves[index].address = bias + CSND_SOUND_OPTION_LEAF_OFFSET +
                                index * CSND_SOUND_OPTION_LEAF_STRIDE;
        parents[index].id = CSND_SOUND_OPTION_LEAF_BASE + index;
        parents[index].parent = CSND_SOUND_OPTION_ROW_ID;
    }
    insert16(row_map, &row, &row + 1);
    insert16(leaf_map, leaves, leaves + leaf_count);
    insert8(parent_map, parents, parents + leaf_count);
    return 0;
}

/* Publish only the descriptor and leaf range the caller requested. */
static inline int csnd_register_sound_options_menu_count(uintptr_t bias, uint32_t leaf_count) {
    if ((bias & 4095u) || leaf_count < 2 || leaf_count > CSND_SOUND_OPTION_LEAF_COUNT)
        return -22;
    uintptr_t row = bias + CSND_SOUND_OPTION_ROW_OFFSET;
    uintptr_t leaves = bias + CSND_SOUND_OPTION_LEAF_OFFSET;
    if (*(const uint32_t *)(row + 0x40) != leaf_count ||
        *(const uintptr_t *)(row + 0x48) != leaves)
        return -116;
    for (uint32_t index = 0; index < leaf_count; ++index) {
        uintptr_t leaf = leaves + index * CSND_SOUND_OPTION_LEAF_STRIDE;
        if (*(const uint32_t *)leaf != CSND_SOUND_OPTION_LEAF_BASE + index ||
            *(const uint32_t *)(leaf + 0x48) != index)
            return -116;
    }
    return csnd_insert_sound_options_menu(bias, leaf_count);
}

static inline int csnd_register_sound_options_menu(uintptr_t bias) {
    return csnd_insert_sound_options_menu(bias, CSND_SOUND_OPTION_LEAF_COUNT);
}

#endif
