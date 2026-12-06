/* Unified native startup wrapper for FL23 + Cine EI combinations (flags 9, 11, 13, 15).
 * Stage 1: fl23_native_ap_worker (monotonic /setting/fl23gen + CP ready bit 2)
 * Stage 2 (if JOINT_WITH_SOUND): Pin-first saved custom shutter sound audio
 * Stage 3: fl23_native_fl23_stage_entry (fast FL23 19-row + icons + OSD + /setting/fl23nbk)
 * Stage 5: fl23_cine_ei_stage_entry (dynamic Cine EI + Base ISO key + active-slot 88-counter reconciler)
 * Stage 4 (if JOINT_WITH_SOUND): Attach custom shutter sound menu + remaining slots
 */
#include "boot-abi.h"

#ifndef JOINT_FLAGS
#error "JOINT_FLAGS required"
#endif
#ifndef JOINT_WITH_SOUND
#error "JOINT_WITH_SOUND required"
#endif

__attribute__((visibility("hidden"))) long fl23_native_ap_worker(struct a1_boot_context *c);
__attribute__((visibility("hidden"))) long fl23_native_fl23_stage_entry(struct a1_boot_context *c);
__attribute__((visibility("hidden"))) long fl23_cine_ei_stage_entry(struct a1_boot_context *c);
#if JOINT_WITH_SOUND
__attribute__((visibility("hidden"))) long fl23_pin_menu_stage_entry(struct a1_boot_context *c);
long fl23_pin_sound_stage_with_menu(struct a1_boot_context *c,
                  long (*fl23_stage)(struct a1_boot_context *),
                  long (*menu_stage)(struct a1_boot_context *));
#endif

#define COMBINED_RECORD_OFFSET 1984u
#define COMBINED_RECORD_WORDS  8u
#define COMBINED_MAGIC         0x31574d4f43334c46ULL /* "FL3COMW1" */
#define CINE_BOOT_MAGIC        0x314945454e494346ULL
#define CINE_CTX_DIAG_OFF      2816u

static u64 wrap_now(void) {
    u64 ts[2] = {0, 0};
    register long x8 __asm__("x8") = 113;
    register long x0 __asm__("x0") = 1, x1 __asm__("x1") = (long)ts;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1) : "memory", "cc");
    if (x0 || ts[1] >= 1000000000ULL) return 0;
    return ts[0] * 1000000000ULL + ts[1];
}

#if JOINT_WITH_SOUND
static long fl23_then_cine_ei_stage_entry(struct a1_boot_context *c) {
    long fl23_rc = fl23_native_fl23_stage_entry(c);
    long ei_rc = fl23_cine_ei_stage_entry(c);
    volatile u64 *w = c ? (volatile u64 *)((u8 *)c + COMBINED_RECORD_OFFSET) : 0;
    if (w) w[4] = (u64)ei_rc;
    return fl23_rc;
}
#endif

__attribute__((section(".text.stage_entry")))
long fl23_combined_stage_entry(struct a1_boot_context *c) {
    volatile u64 *s = c ? (volatile u64 *)((u8 *)c + 688u) : 0;
    if (s) { s[0] = wrap_now(); s[1] = 0; s[2] = 0; }
#if JOINT_WITH_SOUND
    volatile u64 *w = c ? (volatile u64 *)((u8 *)c + COMBINED_RECORD_OFFSET) : 0;
    if (w) {
        for (u32 i = 0; i < COMBINED_RECORD_WORDS; ++i) w[i] = 0;
        w[0] = COMBINED_MAGIC;
        w[1] = JOINT_FLAGS;
    }
#endif
    long status = fl23_native_ap_worker(c);
    if (s) s[1] = wrap_now();
#if JOINT_WITH_SOUND
    if (w) { w[2] = 1; w[3] = (u64)status; }
    if (status) {
        if (w) w[7] = (u64)status;
        return status;
    }
    status = fl23_pin_sound_stage_with_menu(c, fl23_then_cine_ei_stage_entry, fl23_pin_menu_stage_entry);
    if (w) { w[5] = 1; w[6] = (u64)status; }
    if (c) {
        const volatile u64 *ei_d = (const volatile u64 *)((const u8 *)c + CINE_CTX_DIAG_OFF);
        if (ei_d[0] != CINE_BOOT_MAGIC) {
            long ei_rc = fl23_cine_ei_stage_entry(c);
            if (w) w[4] = (u64)ei_rc;
        }
    }
    if (s && s[2]) {
        volatile u64 *tim = (volatile u64 *)s[2];
        tim[13] = (u64)status;
        const volatile u64 *csnd_d = (const volatile u64 *)((u8 *)c + 1664u);
        if (csnd_d[0] == 0x314c444e554f5343ULL) {
            tim[14] = csnd_d[16];
            tim[15] = csnd_d[19];
            tim[20] = csnd_d[26];
        }
        __atomic_store_n(&tim[7], wrap_now(), __ATOMIC_RELEASE);
    }
    return status;
#else
    if (status) return status;
    status = fl23_native_fl23_stage_entry(c);
    long ei_rc = fl23_cine_ei_stage_entry(c);
    if (s && s[2]) {
        volatile u64 *tim = (volatile u64 *)s[2];
        tim[13] = (u64)status;
        __atomic_store_n(&tim[7], wrap_now(), __ATOMIC_RELEASE);
    }
    return status ? status : ei_rc;
#endif
}
