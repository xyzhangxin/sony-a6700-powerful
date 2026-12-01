/* Handoff for the serialized boot worker after its saved slot has been
 * acknowledged and before any sound menu callback is published. */
static u64 pin_snapshot[sizeof(act_fields) / sizeof(act_fields[0])];
static u64 pin_journal_address, pin_journal_value;

static long pin_read(u64 address, void *out, u32 bytes) {
    int fd[2];
    if (!address || !bytes || bytes > 4096 || sc(59, (long)fd, 0x80000, 0, 0, 0, 0)) return -116;
    long sent = sc(64, fd[1], address, bytes, 0, 0, 0);
    long got = sent == bytes ? sc(63, fd[0], (long)out, bytes, 0, 0, 0) : -1;
    long closed_in = sc(57, fd[0], 0, 0, 0, 0, 0);
    long closed_out = sc(57, fd[1], 0, 0, 0, 0, 0);
    return got == bytes && !closed_in && !closed_out ? 0 : -116;
}

static long activation_prepare_pin(struct a1_boot_context *ctx, u64 *detail) {
    u64 module = ctx->reserved[6], bias = ctx->bias;
    if (!module || (module & 4095) || module >= 0x8000000000ULL - HOST_EXPECT_BYTES ||
        ctx->reserved[7] != HOST_EXPECT_BYTES || ctx->reserved[10] != module + ACT_API ||
        bias >= 0x8000000000ULL - CSND_PIN_JOURNAL_RVA - 8) return -116;
    u8 mapped_code[CSND_PIN_GUARD_BYTES];
    if (pin_read(bias + CSND_PIN_ENTRY_RVA, mapped_code, sizeof(csnd_pin_entry)) ||
        !same(mapped_code, csnd_pin_entry, sizeof(csnd_pin_entry)) ||
        pin_read(bias + CSND_PIN_MENU_RVA, mapped_code, sizeof(csnd_pin_menu)) ||
        !same(mapped_code, csnd_pin_menu, sizeof(csnd_pin_menu)) ||
        pin_read(bias + CSND_PIN_CODE_RVA, mapped_code, sizeof(csnd_pin_code)) ||
        !same(mapped_code, csnd_pin_code, sizeof(csnd_pin_code))) return -116;

    u64 journal = bias + CSND_PIN_JOURNAL_RVA, word = 0, api_head[9];
    if (pin_read(journal, &word, 8) || !(word >> 2) || (word & 3) != 3 ||
        pin_read(ctx->reserved[10], api_head, sizeof(api_head)) ||
        api_head[0] != ((72ULL << 32) | 2) || api_head[8] != module + ACT_REPORT)
        return -116;
    typedef u64 (*pin_epoch_fn)(const struct a1_boot_context *, const u64 *, const u64 *);
    pin_epoch_fn epoch = (void *)(module + ACT_PIN_MENU);
    const u64 *api = (const void *)ctx->reserved[10];
    if (epoch(ctx, (const u64 *)journal, api) != word >> 2) return -116;

    /* Keep all idle-only predicates. Allow only the documented selected-slot
     * state to be live and compare every captured field again when stopped. */
    for (u32 i = 0; i < sizeof(act_fields) / sizeof(act_fields[0]); ++i) {
        const struct act_field *f = act_fields + i;
        u64 value = 0;
        if (!f->bytes || f->bytes > 8 || f->offset > HOST_EXPECT_BYTES - f->bytes ||
            pin_read(module + f->offset, &value, f->bytes)) return -116;
        u64 expected = f->expected == 2 ? module : f->expected == 3 ? HOST_EXPECT_BYTES : f->expected;
        if (!pin_active_fields[i] && value != expected) return -116;
        pin_snapshot[i] = value;
    }
    if (epoch(ctx, (const u64 *)journal, api) != word >> 2) return -116;
    pin_journal_address = journal;
    pin_journal_value = word;
    activation_api = api;
    detail[23] = 4;
    return 0;
}

static int activation_pin_stopped(struct cohort_owner *owner) {
    u64 word = 0;
    return owner->seed != preflight_module ||
           pin_journal_address != owner->bias + CSND_PIN_JOURNAL_RVA ||
           !cohort_mapping(pin_journal_address, 8, 1, 0) ||
           activation_core_sc(2, owner->pid, pin_journal_address, (long)&word) ||
           word != pin_journal_value;
}
