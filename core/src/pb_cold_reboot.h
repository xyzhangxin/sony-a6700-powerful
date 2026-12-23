/* PowerBox Native Clean Cold Reboot (ILCE-6700 2.00, PB Core 1.0.18+).
 *
 * Uses Sony's official UPM async IPC entry infra_wrapper_upm::set_off_factor()
 * (appFw.so 0x34a58c4 -> 0x356894c -> osal_snd_msg 0x00920141 to UPM 0x80920021)
 * with factor=44 (OFF_BY_SAVELOAD_SETTINGS -> 0x0015), shutdown_type=3 (0x1c ->
 * upm.ko calls k_upm_set_sus_error to abort WBI2 and force true cold boot), and
 * next_reboot=1 (0x20 -> CP auto power-on).
 *
 * Verified live on ILCE-6700 2.00 (bench job 20261217T104911.733Z-7dfcf372):
 * graceful shutdown at +4.47s, automatic cold boot & Wi-Fi reconnect at +19.52s,
 * boot_gen 268 -> 269, menu_mounted=1, phases_failed=0.
 */
#ifndef PB_COLD_REBOOT_H
#define PB_COLD_REBOOT_H

#define PB_REBOOT_WRAP_RVA      0x034a58c4ULL
#define PB_REBOOT_IMPL_RVA      0x0356894cULL
#define PB_REBOOT_SEQ_READY_RVA 0x08d22a18ULL
#define PB_REBOOT_MOVIE_REC_RVA 0x08d271d8ULL
#define PB_REBOOT_UPM_QID_RVA   0x145afa8cULL

#define PB_REBOOT_FACTOR_SAVELOAD 44u /* OFF_BY_SAVELOAD_SETTINGS -> 0x0015 */
#define PB_REBOOT_SHUTDOWN_COLD    3u /* -> 0x1c (k_upm_set_sus_error -> cold boot) */
#define PB_REBOOT_NEXT_AUTO        1u /* -> 0x20 (CP auto power-on) */

#define PB_MENU_LEAF_REBOOT       0x52425431u

struct pb_upm_off_factor_req {
    u32 factor;
    u32 shutdown_type;
    u32 next_reboot;
};

typedef void (*pb_upm_set_off_factor_fn)(const struct pb_upm_off_factor_req *in, u32 *out_err);

static u32 g_cold_reboot_pending;
static u64 g_cold_reboot_due_ns;
static u32 g_cold_reboot_last_err;

/* Returns 0 iff safe to trigger native cold reboot; else non-zero reason 1..8. */
static u32 pb_cold_reboot_preflight(int allow_pending) {
    static const u8 wrap_guard[16] = {
        0xfd, 0x7b, 0xbe, 0xa9, 0xfd, 0x03, 0x00, 0x91,
        0xf3, 0x53, 0x01, 0xa9, 0xf3, 0x03, 0x00, 0xaa
    };
    static const u8 impl_guard[16] = {
        0xfd, 0x7b, 0xbb, 0xa9, 0xfd, 0x03, 0x00, 0x91,
        0xf9, 0x6b, 0x04, 0xa9, 0xfa, 0x03, 0x00, 0xaa
    };
    if (!allow_pending && g_cold_reboot_pending) return 8u;
#if PB_GUARDED_LIFECYCLE
    if (g_guard_inventory_unknown) return 7u;
#endif
    u64 bias = g_req.app_bias;
    if (!bias) return 1u;
    u8 code[16];
    if (pb_mem_read_safe(bias + PB_REBOOT_WRAP_RVA, code, 16u) != 0 ||
        !pb_memeq(code, wrap_guard, 16u))
        return 2u;
    if (pb_mem_read_safe(bias + PB_REBOOT_IMPL_RVA, code, 16u) != 0 ||
        !pb_memeq(code, impl_guard, 16u))
        return 3u;
    u8 seq_ready = 0;
    if (pb_mem_read_safe(bias + PB_REBOOT_SEQ_READY_RVA, &seq_ready, 1u) != 0 || !seq_ready)
        return 4u;
    u32 rec = 1u;
    if (pb_mem_read_safe(bias + PB_REBOOT_MOVIE_REC_RVA, &rec, 4u) != 0 || rec != 0u)
        return 5u;
    u32 upm_qid = 0u;
    if (pb_mem_read_safe(bias + PB_REBOOT_UPM_QID_RVA, &upm_qid, 4u) != 0 || upm_qid == 0u)
        return 6u;
    return 0u;
}

static long pb_cold_reboot_fire_now(u32 *reason_out) {
    u32 reason = pb_cold_reboot_preflight(1);
    if (reason != 0u) {
        if (reason_out) *reason_out = reason;
        return -16;
    }
    (void)pb_cfg_save();
    pb_flush_log();

    struct pb_upm_off_factor_req req;
    req.factor = PB_REBOOT_FACTOR_SAVELOAD;
    req.shutdown_type = PB_REBOOT_SHUTDOWN_COLD;
    req.next_reboot = PB_REBOOT_NEXT_AUTO;
    u32 out_err = 0xffffffffu;

    ((pb_upm_set_off_factor_fn)(g_req.app_bias + PB_REBOOT_WRAP_RVA))(&req, &out_err);
    g_cold_reboot_last_err = out_err;
    if (out_err != 0u) {
        if (reason_out) *reason_out = 9u;
        return -5;
    }
    if (reason_out) *reason_out = 0u;
    return 0;
}

static long pb_cold_reboot_schedule(u64 now_ns, u64 delay_ns, u32 *reason_out) {
    u32 reason = pb_cold_reboot_preflight(0);
    if (reason != 0u) {
        if (reason_out) *reason_out = reason;
        return -16;
    }
    (void)pb_cfg_save();
    pb_flush_log();
    g_cold_reboot_due_ns = now_ns + delay_ns;
    g_cold_reboot_pending = 1u;
    if (reason_out) *reason_out = 0u;
    return 0;
}

__attribute__((used, noinline))
static void pb_cold_reboot_poll(u64 now_ns) {
    if (!g_cold_reboot_pending) return;
    if (now_ns < g_cold_reboot_due_ns) return;
    g_cold_reboot_pending = 0u;
    u32 reason = 0u;
    (void)pb_cold_reboot_fire_now(&reason);
}

#endif /* PB_COLD_REBOOT_H */
