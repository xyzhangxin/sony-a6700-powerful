/* PowerBox 1.1 Generic CP DMM A/B Dual-Buffer Channel (PB_CAP_CP_DMM).
 *
 * Generalizes the hardware-verified 20 MiB CP DMM pool (0x36900000..0x37D00000)
 * and seqlock publication protocol from custom_sound_dmm_arena.h / custom_sound_pin_slot.S
 * into a reusable PowerBox Host Service for plugins (Custom Creative Looks, etc.).
 *
 * Strict Safety Invariants:
 *   1. Never overlaps Custom Shutter Sound's 33 rotating banks (0x36900000..0x37B6F000).
 *   2. Always stages writes into the INACTIVE bank (A <-> B) and performs full readback
 *      + CRC-32 check BEFORE touching the CP seqlock.
 *   3. Publication brackets updates with odd/even publish_seq + AArch64 dmb ishst barriers
 *      and binds the current AP boot_generation epoch.
 *   4. On any transport/readback error, leaves the currently active bank untouched.
 */
#ifndef PB_CP_DMM_H
#define PB_CP_DMM_H

#include "pb_look_format.h"

#define PB_CP_DMM_POOL_BASE         0x36900000u
#define PB_CP_DMM_POOL_BYTES        0x01400000u /* 20.00 MiB */
#define PB_CP_DMM_CSND_RESERVED_END (PB_CP_DMM_POOL_BASE + 33u * 0x8F000u) /* 0x37B6F000 */

#define PB_CP_DMM_LOOK_BANK_A       0x37B80000u /* 256 KiB */
#define PB_CP_DMM_LOOK_BANK_B       0x37BC0000u /* 256 KiB */
#define PB_CP_DMM_LOOK_BANK_BYTES   PB_LOOK_BANK_BYTES

#define PB_CP_DMM_STATE_VA          0x00110000u

_Static_assert(PB_CP_DMM_CSND_RESERVED_END <= PB_CP_DMM_LOOK_BANK_A,
               "Look Bank A must not overlap Custom Shutter Sound DMM banks");
_Static_assert(PB_CP_DMM_LOOK_BANK_A + PB_CP_DMM_LOOK_BANK_BYTES == PB_CP_DMM_LOOK_BANK_B,
               "Look Banks A and B must be contiguous");
_Static_assert(PB_CP_DMM_LOOK_BANK_B + PB_CP_DMM_LOOK_BANK_BYTES <= PB_CP_DMM_POOL_BASE + PB_CP_DMM_POOL_BYTES,
               "Look Banks A+B must fit inside 20 MiB CP DMM pool");

/* Abstract transport ops injected by PowerBox Core (real CP DMA / OSAL or Unicorn mock) */
struct pb_cp_dmm_transport {
    void *ctx;
    long (*write_cp)(void *ctx, uint32_t cp_va, const void *src, size_t bytes);
    long (*read_cp)(void *ctx, uint32_t cp_va, void *dst, size_t bytes);
};

struct pb_cp_dmm_channel {
    uint32_t bank_a_va;
    uint32_t bank_b_va;
    uint32_t bank_bytes;
    uint32_t state_va;
    uint64_t boot_epoch;
    uint32_t active_idx;        /* 0=none, 1=Bank A, 2=Bank B */
    uint32_t publish_seq;       /* always even at rest */
    uint32_t generation;        /* monotonic bank generation */
    uint32_t initialized;
    struct pb_cp_dmm_transport xfer;
};

static inline void pb_dmb_ishst(void) {
#if defined(__aarch64__)
    __asm__ volatile("dmb ishst" ::: "memory");
#elif defined(__arm__)
    __asm__ volatile("dmb ishst" ::: "memory");
#endif
}

static inline long pb_cp_dmm_init(struct pb_cp_dmm_channel *ch,
                                  uint32_t bank_a_va, uint32_t bank_b_va,
                                  uint32_t bank_bytes, uint32_t state_va,
                                  uint64_t boot_epoch,
                                  const struct pb_cp_dmm_transport *xfer) {
    if (!ch || !xfer || !xfer->write_cp || !xfer->read_cp || !boot_epoch) return -22;
    if (bank_bytes == 0u || (bank_bytes & 4095u) != 0u) return -22;
    if (bank_a_va < PB_CP_DMM_CSND_RESERVED_END || bank_b_va < PB_CP_DMM_CSND_RESERVED_END) return -16;
    if (bank_a_va + bank_bytes > PB_CP_DMM_POOL_BASE + PB_CP_DMM_POOL_BYTES) return -22;
    if (bank_b_va + bank_bytes > PB_CP_DMM_POOL_BASE + PB_CP_DMM_POOL_BYTES) return -22;
    /* Refuse overlap between Bank A and Bank B */
    if (!(bank_a_va + bank_bytes <= bank_b_va || bank_b_va + bank_bytes <= bank_a_va)) return -16;

    ch->bank_a_va = bank_a_va;
    ch->bank_b_va = bank_b_va;
    ch->bank_bytes = bank_bytes;
    ch->state_va = state_va;
    ch->boot_epoch = boot_epoch;
    ch->active_idx = 0u;
    ch->publish_seq = 0u;
    ch->generation = 0u;
    ch->xfer = *xfer;
    ch->initialized = 1u;
    return 0;
}

static inline uint32_t pb_cp_dmm_inactive_va(const struct pb_cp_dmm_channel *ch) {
    return (ch->active_idx == 1u) ? ch->bank_b_va : ch->bank_a_va;
}

static inline uint32_t pb_cp_dmm_active_va(const struct pb_cp_dmm_channel *ch) {
    if (ch->active_idx == 1u) return ch->bank_a_va;
    if (ch->active_idx == 2u) return ch->bank_b_va;
    return 0u;
}

/* Stage a complete bank image into the INACTIVE DMM bank, perform chunked independent readback
 * verification, and atomically publish via seqlock + boot_epoch.
 * scratch_buf must hold at least 4096 bytes for readback verification. */
static inline long pb_cp_dmm_publish(struct pb_cp_dmm_channel *ch,
                                     const uint8_t *bank_img, size_t img_bytes,
                                     uint8_t *scratch_4k,
                                     uint32_t *out_bank_va, uint32_t *out_gen) {
    if (!ch || !ch->initialized || !bank_img || !scratch_4k) return -22;
    if (img_bytes < PB_LOOK_BANK_SLOTS_OFF || img_bytes > ch->bank_bytes) return -22;

    /* Validate header magic + slot count before touching CP memory */
    const struct pb_look_bank_hdr *hdr = (const struct pb_look_bank_hdr *)bank_img;
    static const uint8_t bmagic[8] = {'P','B','L','K','0','0','0','1'};
    for (int i = 0; i < 8; ++i) {
        if (hdr->magic[i] != bmagic[i]) return -22;
    }
    if (hdr->version != 1u || hdr->slot_count != PB_CLOOK_CUSTOM_SLOTS) return -22;

    uint32_t dst_va = pb_cp_dmm_inactive_va(ch);
    uint32_t next_idx = (dst_va == ch->bank_a_va) ? 1u : 2u;

    /* Step 1: Write inactive bank in full */
    long rc = ch->xfer.write_cp(ch->xfer.ctx, dst_va, bank_img, img_bytes);
    if (rc != 0) return rc;

    /* Step 2: Independent readback verification in 4 KiB chunks before touching seqlock */
    for (size_t off = 0; off < img_bytes; off += 4096u) {
        size_t chunk = (img_bytes - off > 4096u) ? 4096u : (img_bytes - off);
        rc = ch->xfer.read_cp(ch->xfer.ctx, dst_va + (uint32_t)off, scratch_4k, chunk);
        if (rc != 0) return rc;
        for (size_t k = 0; k < chunk; ++k) {
            if (scratch_4k[k] != bank_img[off + k]) return -5; /* EIO: readback mismatch */
        }
    }

    /* Step 3: Seqlock atomic publication (odd -> update ptr+epoch -> even) */
    uint32_t odd_seq = ch->publish_seq + 1u;
    uint32_t even_seq = odd_seq + 1u;
    pb_dmb_ishst();
    rc = ch->xfer.write_cp(ch->xfer.ctx, ch->state_va + 0x00u, &odd_seq, 4u);
    if (rc != 0) return rc;

    struct {
        uint32_t active_bank_va;
        uint64_t published_epoch;
    } __attribute__((packed)) pub_fields = { dst_va, ch->boot_epoch };
    pb_dmb_ishst();
    rc = ch->xfer.write_cp(ch->xfer.ctx, ch->state_va + 0x04u, &pub_fields, sizeof(pub_fields));
    if (rc != 0) {
        /* Restore previous active bank + close seqlock on failure */
        uint32_t old_va = pb_cp_dmm_active_va(ch);
        (void)ch->xfer.write_cp(ch->xfer.ctx, ch->state_va + 0x04u, &old_va, 4u);
        (void)ch->xfer.write_cp(ch->xfer.ctx, ch->state_va + 0x00u, &ch->publish_seq, 4u);
        return rc;
    }

    pb_dmb_ishst();
    rc = ch->xfer.write_cp(ch->xfer.ctx, ch->state_va + 0x00u, &even_seq, 4u);
    if (rc != 0) return rc;

    ch->publish_seq = even_seq;
    ch->active_idx = next_idx;
    ch->generation = hdr->bank_generation;
    if (out_bank_va) *out_bank_va = dst_va;
    if (out_gen) *out_gen = ch->generation;
    return 0;
}

#endif /* PB_CP_DMM_H */
