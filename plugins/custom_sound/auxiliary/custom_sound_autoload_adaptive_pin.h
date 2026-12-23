/* PowerBox-only adaptive CP Pin handoff for the unified autoload coordinator.
 *
 * Strictly checks all four exact native Pin boundary guards AND a ready
 * nonzero CP Pin journal word ((word >> 2) != 0 && (word & 3) == 3) before
 * opting into the CP Pin boot path (CSND_COLD_LOAD_SELECTED_ONLY + 0x5731).
 * When Pin is absent, disabled, or tampered, adaptive_pin_active remains 0
 * so the coordinator falls back cleanly to the unmodified non-Pin path
 * without relaxing any playback, cohort, or lifecycle guard. */
static int adaptive_pin_active;

static int csnd_adaptive_pin_ready_present(u64 bias) {
    if (!bias || (bias & 4095) || bias >= 0x8000000000ULL - CSND_PIN_JOURNAL_RVA - 8)
        return 0;
    u8 mapped_code[CSND_PIN_GUARD_BYTES];
    if (pin_read(bias + CSND_PIN_ENTRY_RVA, mapped_code, sizeof(csnd_pin_entry)) ||
        !same(mapped_code, csnd_pin_entry, sizeof(csnd_pin_entry)) ||
        pin_read(bias + CSND_PIN_MENU_RVA, mapped_code, sizeof(csnd_pin_menu)) ||
        !same(mapped_code, csnd_pin_menu, sizeof(csnd_pin_menu)) ||
        pin_read(bias + CSND_PIN_CODE_RVA, mapped_code, sizeof(csnd_pin_code)) ||
        !same(mapped_code, csnd_pin_code, sizeof(csnd_pin_code)))
        return 0;
    u64 word = 0;
    if (pin_read(bias + CSND_PIN_JOURNAL_RVA, &word, sizeof(word))) return 0;
    return (word >> 2) != 0 && (word & 3) == 3;
}

static long activation_prepare_adaptive_pin(u64 module, u64 bytes,
                                            struct a1_boot_context *ctx, u64 *detail) {
    detail[23] = 1;
    if (((long(*)(u64, u64))(module + ACT_PIN))(module, bytes)) return -22;
    detail[23] = 2;
    struct { u32 abi, bytes; u64 boot, bindings, a6700, pin_ready; } request = {
        2u, 40u, (u64)ctx, 0u, 0u, ctx->bias + CSND_PIN_JOURNAL_RVA,
    };
    const u64 *api = 0;
    u64 started = now();
    if (!started) return -110;
    for (u32 i = 0; i < 600u; ++i) {
        u64 current = now();
        if (!current || current < started || current - started >= 60000000000ULL) {
            return (api && ((const u32 *)api[8])[5]) ? -116 : -110;
        }
        if (!api) {
            api = ((const u64 *(*)(void *))(module + ACT_ENTRY))(&request);
            if ((u64)api != module + ACT_API || api[0] != ((72ULL << 32) | 2) ||
                api[8] != module + ACT_REPORT) return -116;
        } else {
            const u32 *r = (const void *)api[8];
            if (!r[6]) {
                if (((const u64 *(*)(void *))api[3])(&request) != api) return -116;
            } else {
                ((long (*)(void))api[4])();
            }
        }
        const u32 *report = (const void *)api[8];
        detail[24] = report[0];
        detail[25] = report[2];
        detail[26] = report[6];
        detail[27] = report[5];
        detail[28] = i;
        detail[29] = report[1];
        if (report[0] != 1u) return -116;
        if (report[1] == 6u /* CSND_HOST_AUDIO_READY */ &&
            report[5] == 1u /* owned */ && report[6] == 1u /* bindings_ready */) {
            ctx->reserved[10] = (u64)api;
            long prc = activation_prepare_pin(ctx, detail);
            if (prc) return prc;
            adaptive_pin_active = 1;
            return 0;
        }
        struct { long sec, nsec; } pause = {0, 100000000};
        if (sc(101, (long)&pause, 0, 0, 0, 0, 0)) return -4;
    }
    return (api && ((const u32 *)api[8])[5]) ? -116 : -110;
}
