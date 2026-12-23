#ifndef PB_NATIVE_ENGLISH_STATE_H
#define PB_NATIVE_ENGLISH_STATE_H
/* ILCE-6700 2.00, setting_language (0x5ea). Read-only observer; no setters.
 * Reuses the verified libbackup.so reader and choice-state.json identity guards.
 * Never infer saved language from the adjacent model word. */
#include "pb_shutter_state.h"
#include "pb_language_state.h"

struct pb_lang_field { u32 rva, key; };
struct pb_lang_guard { u32 rva, size; u8 digest[32]; };
#include "pb_native_english_profile.h"

struct pb_lang_sample { u32 pair[3][2]; };
struct pb_lang_state {
    u64 bias, boot, pid;
    struct pb_language_observation obs;
    struct pb_lang_sample model;
};

_Static_assert(sizeof(pb_lang_fields)/sizeof(pb_lang_fields[0]) == 3, "Language field count");
_Static_assert(sizeof(pb_lang_guards)/sizeof(pb_lang_guards[0]) == 386, "Language guard count");

static int pb_lang_identity(const struct pb_host_api *h) {
    u8 window[64], digest[32];
    for (u32 i = 0; i < 386u; ++i) {
        const struct pb_lang_guard *g = pb_lang_guards + i;
        if (!g->size || g->size > sizeof(window) ||
            h->mem_read_safe(h->app_bias + g->rva, window, g->size)) return 0;
        pb_sha256_calc(window, g->size, digest);
        if (!pb_memeq(digest, g->digest, 32u)) return 0;
    }
    return 1;
}

static int pb_lang_model(const struct pb_host_api *h, struct pb_lang_sample *s) {
    for (u32 i = 0; i < 3u; ++i) {
        if (h->mem_read_safe(h->app_bias + pb_lang_fields[i].rva, s->pair[i], 8u)) return 0;
        if (i < 2u) {
            if (s->pair[i][0] >= 16u || s->pair[i][1] >= 16u) return 0;
        } else {
            if (s->pair[i][0] >= 34u) return 0;
        }
    }
    return 1;
}

static u32 pb_lang_sample_idle(const struct pb_lang_sample *s) {
    return (s->pair[0][0] == 0u && s->pair[0][1] == 0u &&
            s->pair[1][0] == 0u && s->pair[1][1] == 0u) ? 1u : 0u;
}

static long pb_lang_read_saved(const struct pb_host_api *h, u64 reader, u32 pass, u32 *out_val) {
    typedef int (*read_fn)(u32, void *, int);
    u8 guard[16], data[33];
    u8 fill = pass ? 0x5au : 0xa5u;
    if (h->mem_read_safe(reader, guard, sizeof(guard)) ||
        !pb_memeq(guard, pb_shutter_nread_prefix, sizeof(guard))) return -116;
    for (u32 j = 0; j < sizeof(data); ++j) data[j] = fill;
    int rc = ((read_fn)reader)(pb_lang_fields[2].key, data + 16, 1);
    if (rc != 1 || data[16] >= 34u) return -5;
    for (u32 j = 0; j < 16u; ++j)
        if (data[j] != fill || data[17u + j] != fill) return -5;
    *out_val = (u32)data[16];
    return 0;
}

static int pb_lang_matches_locked(const struct pb_host_api *h, const struct pb_lang_state *s) {
    struct pb_lang_sample now;
    if (!s || !pb_shutter_host_valid(h) || s->obs.verified != 1u ||
        s->bias != h->app_bias || s->boot != h->boot_generation || s->pid != h->pid ||
        !pb_lang_model(h, &now) ||
        !pb_memeq((const u8 *)&s->model, (const u8 *)&now, sizeof(now))) return 0;
    return pb_lang_sample_idle(&now) == s->obs.idle_after &&
           now.pair[2][0] == s->obs.current_after;
}

/* Observes live + saved language state with interleaved double reads.
 * Returns 0 if observation is verified (caller checks pb_language_can_remove). */
static long pb_lang_observe(const struct pb_host_api *h, struct pb_lang_state *out) {
    if (!out) return -22;
    memset(out, 0, sizeof(*out));
    if (!pb_shutter_host_valid(h)) return -22;
    long pid = pb_sc(SYS_GETPID, 0, 0, 0, 0, 0, 0);
    u64 gen = h->boot_generation, bias = h->app_bias;
    if (pid <= 0 || (u64)pid != h->pid) return -116;
    u64 reader = pb_shutter_reader();
    if (!reader || !pb_lang_identity(h)) return -116;
    struct pb_lang_sample first, mid, after;
    u32 saved_first = 0, saved_second = 0;
    if (!pb_lang_model(h, &first)) return -5;
    long rc = pb_lang_read_saved(h, reader, 0u, &saved_first);
    if (rc) return rc;
    if (!pb_lang_model(h, &mid) ||
        !pb_memeq((const u8 *)&first, (const u8 *)&mid, sizeof(first))) return -11;
    if (pb_shutter_reader() != reader) return -116;
    rc = pb_lang_read_saved(h, reader, 1u, &saved_second);
    if (rc) return rc;
    if (!pb_lang_model(h, &after) ||
        !pb_memeq((const u8 *)&first, (const u8 *)&after, sizeof(first))) return -11;
    if (saved_first != saved_second) return -11;
    if (!pb_lang_identity(h) || gen != h->boot_generation || bias != h->app_bias ||
        (u64)pid != h->pid) return -116;
    out->bias = bias;
    out->boot = gen;
    out->pid = (u64)pid;
    out->model = after;
    out->obs.verified = 1u;
    out->obs.idle_before = pb_lang_sample_idle(&first);
    out->obs.idle_after = pb_lang_sample_idle(&after);
    out->obs.current_before = first.pair[2][0];
    out->obs.saved_first = saved_first;
    out->obs.saved_second = saved_second;
    out->obs.current_after = after.pair[2][0];
    return 0;
}
#endif
