#include "boot-abi.h"
#include "loader.c"
#include "custom-sound-stage-profile.h"
#include "custom_sound_real_host.h"

#ifdef CSND_PIN_JOURNAL_RVA
static int read_app(u64 address, void *data, u32 bytes) {
    int pipe[2];
    if (a1_sc(59, (long)pipe, 0x80000, 0, 0, 0, 0)) return -1;
    long written = a1_sc(64, pipe[1], address, bytes, 0, 0, 0);
    long read = written == bytes ? a1_sc(63, pipe[0], (long)data, bytes, 0, 0, 0) : -1;
    long close_read = a1_sc(57, pipe[0], 0, 0, 0, 0, 0);
    long close_write = a1_sc(57, pipe[1], 0, 0, 0, 0, 0);
    return read == bytes && !close_read && !close_write ? 0 : -1;
}

static const uint64_t *pin_startup_journal(u64 bias) {
    if (bias >= 0x8000000000ULL - CSND_PIN_JOURNAL_RVA - sizeof(uint64_t)) return NULL;
    u8 data[CSND_PIN_GUARD_BYTES];
    if (read_app(bias + CSND_PIN_ENTRY_RVA, data, sizeof(csnd_pin_entry)) ||
        !a1_equal(data, csnd_pin_entry, sizeof(csnd_pin_entry)) ||
        read_app(bias + CSND_PIN_MENU_RVA, data, sizeof(csnd_pin_menu)) ||
        !a1_equal(data, csnd_pin_menu, sizeof(csnd_pin_menu)) ||
        read_app(bias + CSND_PIN_CODE_RVA, data, sizeof(csnd_pin_code)) ||
        !a1_equal(data, csnd_pin_code, sizeof(csnd_pin_code)) ||
        read_app(bias + CSND_PIN_JOURNAL_RVA, data, sizeof(uint64_t))) return NULL;
    return (const uint64_t *)(bias + CSND_PIN_JOURNAL_RVA);
}
#endif

/* Final snapshot in the existing 4KiB boot evidence area. Publish magic last;
 * do not follow pointers from the host-side decoder or claim audible playback. */
static void diagnostic(struct a1_boot_context *c, long rc,
                       const CsndRealHostApi *api, unsigned waits, u32 offset,
                       u64 mapping, u64 bytes) {
    volatile u64 *d = (volatile u64 *)((u8 *)c + offset);
    d[0] = 0;
    d[1] = 2; d[2] = (u64)rc;
    int valid = api && api->abi == CSND_REAL_HOST_ABI &&
                api->bytes == sizeof(*api) && api->report;
    d[3] = valid ? api->abi : 0;
    d[4] = valid ? api->report->state : 0;
    d[5] = valid ? api->report->startup_ready : 0;
    d[6] = valid ? api->report->bindings_ready : 0;
    d[7] = valid ? api->report->owned : 0;
    d[8] = valid ? api->report->selection : 0;
    d[9] = bytes; d[10] = mapping;
    d[11] = valid ? (u64)api : 0; d[12] = waits;
    d[13] = CSND_STAGE_PLATFORM_LINKED;
    d[14] = valid ? (u64)(long)api->report->status : 0;
    d[15] = 0;
    __atomic_store_n(d, 0x3153474e444e5343ULL, __ATOMIC_RELEASE);
}

static long drive_host(const CsndRealHostApi *api, const CsndRealHostRequest *request,
                       unsigned *waits, int saved_slot_only) {
    if (!api || api->abi != CSND_REAL_HOST_ABI || api->bytes != sizeof(*api) ||
        !api->report || !api->bind || !api->poll) return -22;

    long rc = api->report->status;
    for (unsigned int attempt = 0; rc == CSND_WORKER_BUSY && attempt < 600; ++attempt) {
        if (saved_slot_only && api->report->state == CSND_HOST_AUDIO_READY) break;
        struct { long seconds, nanoseconds; } delay = {0, 100000000};
        ++*waits;
        long slept = a1_sc(101, (u64)&delay, 0, 0, 0, 0, 0);
        if (slept) return slept;
        if (!api->report->bindings_ready) {
            if (api->bind(request) != api) return -22;
            rc = api->report->status;
        } else rc = api->poll();
    }
    return rc;
}

typedef long (*boot_stage_fn)(struct a1_boot_context *);

static long run_stage(struct a1_boot_context *c, boot_stage_fn names_stage, boot_stage_fn menu_stage) {
    if (!c || c->version != 1 || c->worker_state != 5 || !c->bias ||
        (c->bias & 4095) || c->pid != (u64)a1_sc(172, 0, 0, 0, 0, 0, 0))
        return -22;

    /* A second dispatch must never allocate another singleton image. */
    if (c->reserved[6] || c->reserved[10]) return -16;
    /* This gap is separate from the names, carrier, and observer records. */
    const u32 offset = names_stage ? 1664u : 2240u;
    if (names_stage && (c->reserved[7] || c->reserved[8] || c->reserved[9] || c->reserved[14] ||
                        __atomic_load_n((u64 *)((u8 *)c + offset), __ATOMIC_ACQUIRE))) return -16;
#if !CSND_STAGE_PLATFORM_LINKED
    if (c->reserved[CSND_A6700_BOOT_SERVICES_TAG_INDEX] != CSND_A6700_BOOT_SERVICES_TAG ||
        !c->reserved[CSND_A6700_BOOT_SERVICES_INDEX]) return -22;
#endif

    const uint64_t *pin_ready = NULL;
#ifdef CSND_PIN_JOURNAL_RVA
    pin_ready = pin_startup_journal(c->bias);
    if (!pin_ready) { diagnostic(c, -116, 0, 0, offset, 0, 0); return -116; }
#endif
    struct a1_loaded module = {0};
    long rc = fl23_a1_load(csnd_package, sizeof(csnd_package), csnd_digest, &module);
    c->reserved[6] = module.mapping;
    c->reserved[7] = module.bytes;
    c->reserved[8] = (u64)rc;
    if (rc) { diagnostic(c, rc, 0, 0, offset, module.mapping, module.bytes); return rc; }
    CsndRealHostRequest request = {
        .abi = CSND_REAL_HOST_ABI, .bytes = sizeof(request), .boot = c, .pin_ready = pin_ready,
    };
    if (c->reserved[CSND_A6700_BOOT_SERVICES_TAG_INDEX] == CSND_A6700_BOOT_SERVICES_TAG)
        request.a6700 = (const struct CsndA6700HostServices *)(uintptr_t)
                         c->reserved[CSND_A6700_BOOT_SERVICES_INDEX];
    typedef const CsndRealHostApi *(*entry_fn)(const CsndRealHostRequest *);
    const CsndRealHostApi *api = ((entry_fn)module.entry)(&request);
    /* Keep the independent module for the process lifetime, even on failure:
     * a callback may already have acquired resources. The resident may now
     * unmap this flat stage without invalidating the API or callback code. */
    c->reserved[10] = (u64)api;
    unsigned waits = 0;
    rc = drive_host(api, &request, &waits, names_stage != NULL);
    long names_rc = 0;
#ifdef CSND_PIN_JOURNAL_RVA
    if (names_stage) {
        /* Retention pins the loaded image before the first CP transfer. The
         * serialized names stage can borrow the dispatch scratch words while
         * the audio owner and any running CP request retain their mappings. */
        diagnostic(c, rc, api, waits, offset, module.mapping, module.bytes);
        for (u32 i = 6; i <= 10; ++i) c->reserved[i] = 0;
        names_rc = names_stage(c);
        if (c->reserved[6] || c->reserved[7] || c->reserved[10] || c->reserved[14] ||
            c->worker_state != 5 || pin_startup_journal(c->bias) != pin_ready) {
            diagnostic(c, -116, api, waits, offset, module.mapping, module.bytes);
            return names_rc ? names_rc : -116;
        }
        c->reserved[6] = module.mapping;
        c->reserved[7] = module.bytes;
        c->reserved[8] = 0;
        c->reserved[10] = (u64)api;
        if (menu_stage) {
            if (rc == CSND_WORKER_BUSY && api->report->state == CSND_HOST_AUDIO_READY) {
                /* The menu controller takes over the sound diagnostic area.
                 * Preserve the early owner record if its loader cannot run. */
                u64 *stamp = (void *)((u8 *)c + offset);
                __atomic_store_n(stamp, 0, __ATOMIC_RELEASE);
                rc = menu_stage(c);
                if (!__atomic_load_n(stamp, __ATOMIC_ACQUIRE))
                    diagnostic(c, rc, api, waits, offset, module.mapping, module.bytes);
            }
            c->reserved[9] = (u64)rc;
            return names_rc ? names_rc : rc;
        }
        if (rc == CSND_WORKER_BUSY) rc = drive_host(api, &request, &waits, 0);
    }
#endif
    c->reserved[9] = (u64)rc;
    diagnostic(c, rc, api, waits, offset, module.mapping, module.bytes);
    return names_rc ? names_rc : rc;
}

__attribute__((section(".text.stage_entry")))
long fl23_custom_sound_stage_entry(struct a1_boot_context *c) {
    return run_stage(c, NULL, NULL);
}

#ifdef CSND_PIN_JOURNAL_RVA
long fl23_pin_sound_stage_with_names(struct a1_boot_context *c, boot_stage_fn names_stage) {
    return names_stage ? run_stage(c, names_stage, NULL) : -22;
}

long fl23_pin_sound_stage_with_menu(struct a1_boot_context *c, boot_stage_fn names_stage,
                                   boot_stage_fn menu_stage) {
    return names_stage && menu_stage ? run_stage(c, names_stage, menu_stage) : -22;
}
#endif
