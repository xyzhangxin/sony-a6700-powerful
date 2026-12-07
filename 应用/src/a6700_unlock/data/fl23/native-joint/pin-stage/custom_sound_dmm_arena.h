#ifndef CUSTOM_SOUND_DMM_ARENA_H
#define CUSTOM_SOUND_DMM_ARENA_H

/* One native CP owner, eleven internal slices. Slice tokens are not native
 * DMM handles and must never be sent to the remote release service. */
#define CSND_DMM_ARENA_SLICES 11
#define CSND_DMM_ARENA_STRIDE 0xD000
#define CSND_DMM_ARENA_REQUIRED (CSND_DMM_ARENA_SLICES * CSND_DMM_ARENA_STRIDE)
#define CSND_PIN_POOL_BYTES 0x1400000
#define CSND_PIN_POOL_CP_BASE 0x36900000
/* Bank 0 stays reserved for legacy non-Pin. Durable Pin generations rotate
 * across 32 isolated banks (1..32) so consecutive boots never overlap while
 * supporting unlimited reboot generations (33 * 0x8F000 = 19.33 MiB < 20 MiB). */
#define CSND_PIN_RING_BANKS 32
#define CSND_PIN_RING_MASK (CSND_PIN_RING_BANKS - 1)
#define CSND_PIN_BANK_COUNT (CSND_PIN_RING_BANKS + 1)
#ifdef __ASSEMBLER__
#define CSND_KIND3_MIN_BYTES 32
#define CSND_KIND3_MAX_BYTES 49568
#endif

#ifndef __ASSEMBLER__
#include "custom_sound_dmm_preflight.h"
#include <string.h>

#define CSND_PIN_POOL_BUS_BASE (UINT64_C(0x800000000) + CSND_PIN_POOL_CP_BASE)

#define CSND_DMM_ARENA_TOKEN_BASE UINT32_C(0xc5000000)

_Static_assert(CSND_SLOT1_KIND3_BYTES <= CSND_DMM_ARENA_STRIDE, "DMM slot must fit one slice");
_Static_assert(CSND_KIND3_MAX_BYTES <= CSND_DMM_ARENA_STRIDE, "2s Kind3 slot must fit one slice");
_Static_assert(CSND_PIN_BANK_COUNT * CSND_DMM_ARENA_REQUIRED <= CSND_PIN_POOL_BYTES,
               "Pin rotating banks must fit inside the 20 MiB CP DMM pool");

static inline uint32_t csnd_pin_bank_index(uint64_t epoch) {
    return (uint32_t)(epoch & CSND_PIN_RING_MASK) + 1u;
}

static inline uint32_t csnd_pin_bank_offset(uint64_t epoch) {
    return csnd_pin_bank_index(epoch) * CSND_DMM_ARENA_REQUIRED;
}

typedef struct {
    CsndDmmAllocation parent;
    uint64_t canonical_base;
    uint32_t bank_offset;
    uint32_t used;
    uint32_t next_token;
    uint32_t tokens[CSND_DMM_ARENA_SLICES];
    int blocked;
} CsndDmmArena;

static inline int csnd_dmm_arena_bind_at(CsndDmmArena *a, uint64_t parent_base, uint32_t offset) {
    if (!a || a->blocked || !a->parent.handle || a->used || a->canonical_base ||
        !parent_base || (parent_base & 4095u) || offset % CSND_DMM_ARENA_REQUIRED ||
        offset > a->parent.capacity || a->parent.capacity - offset < CSND_DMM_ARENA_REQUIRED ||
        a->parent.capacity > UINT64_MAX - parent_base)
        return -1;
    for (unsigned i = 0; i < CSND_DMM_ARENA_SLICES; ++i)
        if (a->tokens[i]) return -1;
    a->bank_offset = offset;
    a->canonical_base = parent_base + offset;
    return 0;
}

static inline int csnd_dmm_arena_bind(CsndDmmArena *a, uint64_t parent_base) {
    return csnd_dmm_arena_bind_at(a, parent_base, 0);
}

static inline int csnd_dmm_arena_take_bytes(CsndDmmArena *a, size_t bytes, CsndDmmAllocation *slice) {
    if (!a || !slice || slice->handle || a->blocked || !a->parent.handle ||
        !a->canonical_base || a->parent.capacity < CSND_DMM_ARENA_REQUIRED ||
        !csnd_kind3_valid_bytes(bytes))
        return -1;
    unsigned i;
    for (i = 0; i < CSND_DMM_ARENA_SLICES; ++i)
        if (!(a->used & (1u << i))) break;
    if (i == CSND_DMM_ARENA_SLICES) return -1;
    /* Never recycle a token, including across a completely released arena.
     * Exhaustion refuses allocation instead of making an old token valid. */
    uint32_t token;
    do {
        if (a->next_token >= UINT32_C(0x00ffffff)) return -1;
        token = CSND_DMM_ARENA_TOKEN_BASE | ++a->next_token;
    } while (token == a->parent.handle);
    a->tokens[i] = token;
    a->used |= 1u << i;
    *slice = (CsndDmmAllocation){token,
        a->canonical_base + (uint64_t)i * CSND_DMM_ARENA_STRIDE,
        bytes};
    return 0;
}

static inline int csnd_dmm_arena_take(CsndDmmArena *a, CsndDmmAllocation *slice) {
    return csnd_dmm_arena_take_bytes(a, CSND_SLOT1_KIND3_BYTES, slice);
}

static inline int csnd_dmm_arena_index(const CsndDmmArena *a, const CsndDmmAllocation *slice) {
    if (!a || !slice || !slice->handle || a->blocked || !a->parent.handle ||
        !a->canonical_base || a->parent.capacity < CSND_DMM_ARENA_REQUIRED ||
        !csnd_kind3_valid_bytes(slice->capacity)) return -1;
    for (unsigned i = 0; i < CSND_DMM_ARENA_SLICES; ++i) {
        if ((a->used & (1u << i)) && a->tokens[i] == slice->handle &&
            slice->bus_address == a->canonical_base + (uint64_t)i * CSND_DMM_ARENA_STRIDE)
            return (int)i;
    }
    return -1;
}

/* A NULL callback retains the parent for the native owner. With a callback,
 * a failed release retains both parent and final slice and blocks reuse. */
static inline int csnd_dmm_arena_drop(CsndDmmArena *a, CsndDmmAllocation *slice,
                                      int (*release_parent)(void *, CsndDmmAllocation *),
                                      void *context) {
    int i = csnd_dmm_arena_index(a, slice);
    if (i < 0) return -1;
    if (a->used == (1u << i) && release_parent) {
        if (release_parent(context, &a->parent)) {
            a->blocked = 1;
            return -1;
        }
        a->parent = (CsndDmmAllocation){0};
        a->canonical_base = 0;
        a->bank_offset = 0;
    }
    a->used &= ~(1u << i);
    a->tokens[i] = 0;
    *slice = (CsndDmmAllocation){0};
    return 0;
}

#endif /* !__ASSEMBLER__ */
#endif
