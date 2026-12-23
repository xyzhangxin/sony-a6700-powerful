#ifndef PB_CINE_EI_STATE_H
#define PB_CINE_EI_STATE_H
/* ILCE-6700 2.00, Cine EI / Cine EI Quick uninstall safety observer.
 * Read-only; no setters. Checks camera idle, recall inactive,
 * setting_log_shooting (0x467) in {off=0, flexible-iso=1}, and all 10
 * video custom keys not bound to Base ISO switch (0x46b). */
#include "pb_shutter_state.h"

struct pb_cine_model_field { u32 rva, width, limit; };
struct pb_cine_key_field { u32 rva, key; };
struct pb_cine_guard { u32 rva, size; u8 digest[32]; };
#include "pb_cine_ei_profile.h"

#define PB_CINE_MODEL_COUNT 7u
#define PB_CINE_KEY_COUNT 10u
#define PB_CINE_CHOICE_BASE_ISO 0x46bu

struct pb_cine_sample {
    u32 scalar[PB_CINE_MODEL_COUNT][2];
    u32 keys[PB_CINE_KEY_COUNT][2];
};

struct pb_cine_close_state {
    u64 bias, boot, pid;
    u32 verified, idle, recall_inactive;
    u32 log_live, log_shadow, log_saved;
    u32 keys_bound;
    struct pb_cine_sample model;
};

_Static_assert(sizeof(pb_cine_model_fields) / sizeof(pb_cine_model_fields[0]) == PB_CINE_MODEL_COUNT, "Model count");
_Static_assert(sizeof(pb_cine_key_fields) / sizeof(pb_cine_key_fields[0]) == PB_CINE_KEY_COUNT, "Video key count");
_Static_assert(sizeof(pb_cine_saved_by_model) / sizeof(pb_cine_saved_by_model[0]) == 2081, "Enum count");

static int pb_cine_identity(const struct pb_host_api *h) {
    u8 window[144], digest[32];
    u32 n = (u32)(sizeof(pb_cine_guards) / sizeof(pb_cine_guards[0]));
    for (u32 i = 0; i < n; ++i) {
        const struct pb_cine_guard *g = pb_cine_guards + i;
        if (!g->size || g->size > sizeof(window) ||
            h->mem_read_safe(h->app_bias + g->rva, window, g->size)) return 0;
        pb_sha256_calc(window, g->size, digest);
        if (!pb_memeq(digest, g->digest, 32u)) return 0;
    }
    return 1;
}

static int pb_cine_model(const struct pb_host_api *h, struct pb_cine_sample *s) {
    for (u32 i = 0; i < PB_CINE_MODEL_COUNT; ++i) {
        const struct pb_cine_model_field *f = pb_cine_model_fields + i;
        u32 row[2] = {0, 0};
        if (h->mem_read_safe(h->app_bias + f->rva, row, 2u * f->width)) return 0;
        for (u32 j = 0; j < 2u; ++j) {
            u32 v = f->width == 1u ? ((const u8 *)row)[j] : row[j];
            if (v >= f->limit) return 0;
            s->scalar[i][j] = v;
        }
        if (i >= 1u && s->scalar[i][0] != s->scalar[i][1]) return 0;
    }
    for (u32 i = 0; i < PB_CINE_KEY_COUNT; ++i) {
        if (h->mem_read_safe(h->app_bias + pb_cine_key_fields[i].rva, s->keys[i], 8u)) return 0;
        if (s->keys[i][0] >= 2081u) return 0;
    }
    return 1;
}

static u32 pb_cine_sample_idle(const struct pb_cine_sample *s) {
    return (s->scalar[1][0] == 0u && s->scalar[2][0] == 0u) ? 1u : 0u;
}

static u32 pb_cine_sample_recall_inactive(const struct pb_cine_sample *s) {
    for (u32 i = 3u; i < PB_CINE_MODEL_COUNT; ++i)
        if (s->scalar[i][0] != 0u) return 0u;
    return 1u;
}

static u32 pb_cine_keys_bound(const struct pb_cine_sample *s) {
    u32 n = 0;
    for (u32 i = 0; i < PB_CINE_KEY_COUNT; ++i)
        if (s->keys[i][0] == PB_CINE_CHOICE_BASE_ISO) ++n;
    return n;
}

static long pb_cine_read_saved_log(const struct pb_host_api *h, u64 reader, u32 pass, u32 *out_val) {
    typedef int (*read_fn)(u32, void *, int);
    u8 guard[16], data[33];
    u8 fill = pass ? 0x5au : 0xa5u;
    if (h->mem_read_safe(reader, guard, sizeof(guard)) ||
        !pb_memeq(guard, pb_shutter_nread_prefix, sizeof(guard))) return -116;
    for (u32 j = 0; j < sizeof(data); ++j) data[j] = fill;
    int rc = ((read_fn)reader)(PB_CINE_LOG_BACKUP_KEY, data + 16, 1);
    if (rc != 1 || data[16] >= 4u) return -5;
    for (u32 j = 0; j < 16u; ++j)
        if (data[j] != fill || data[17u + j] != fill) return -5;
    *out_val = (u32)data[16];
    return 0;
}

static long pb_cine_read_saved_keys(const struct pb_host_api *h, u64 reader,
                                    const struct pb_cine_sample *s, u32 pass) {
    typedef int (*read_fn)(u32, void *, int);
    for (u32 i = 0; i < PB_CINE_KEY_COUNT; ++i) {
        u8 guard[16];
        if (h->mem_read_safe(reader, guard, sizeof(guard)) ||
            !pb_memeq(guard, pb_shutter_nread_prefix, sizeof(guard))) return -116;
        u32 data[9];
        u32 fill = pass ? 0x5a5a5a5au : 0xa5a5a5a5u;
        for (u32 j = 0; j < 9u; ++j) data[j] = fill;
        if (((read_fn)reader)(pb_cine_key_fields[i].key, data + 4, 4) != 4) return -5;
        for (u32 j = 0; j < 9u; ++j) if (j != 4u && data[j] != fill) return -5;
        if (data[4] != pb_cine_saved_by_model[s->keys[i][0]]) return -11;
    }
    return 0;
}

static int pb_cine_matches_locked(const struct pb_host_api *h, const struct pb_cine_close_state *s) {
    struct pb_cine_sample now;
    if (!s || !pb_shutter_host_valid(h) || s->verified != 1u ||
        s->bias != h->app_bias || s->boot != h->boot_generation || s->pid != h->pid ||
        !pb_cine_model(h, &now) ||
        !pb_memeq((const u8 *)&s->model, (const u8 *)&now, sizeof(now))) return 0;
    return pb_cine_sample_idle(&now) == s->idle &&
           pb_cine_sample_recall_inactive(&now) == s->recall_inactive &&
           pb_cine_keys_bound(&now) == s->keys_bound;
}

static long pb_cine_observe_close(const struct pb_host_api *h, struct pb_cine_close_state *out) {
    if (!out) return -22;
    memset(out, 0, sizeof(*out));
    if (!pb_shutter_host_valid(h)) return -22;
    long pid = pb_sc(SYS_GETPID, 0, 0, 0, 0, 0, 0);
    u64 gen = h->boot_generation, bias = h->app_bias;
    if (pid <= 0 || (u64)pid != h->pid) return -116;
    u64 reader = pb_shutter_reader();
    if (!reader || !pb_cine_identity(h)) return -116;
    struct pb_cine_sample first, check;
    u32 saved_log[2] = {0, 0};
    if (!pb_cine_model(h, &first)) return -5;
    for (u32 pass = 0; pass < 2u; ++pass) {
        if (pass && pb_shutter_reader() != reader) return -116;
        long rc = pb_cine_read_saved_log(h, reader, pass, &saved_log[pass]);
        if (rc) return rc;
        rc = pb_cine_read_saved_keys(h, reader, &first, pass);
        if (rc) return rc;
        if (!pb_cine_model(h, &check) ||
            !pb_memeq((const u8 *)&first, (const u8 *)&check, sizeof(first))) return -11;
    }
    if (saved_log[0] != saved_log[1]) return -11;
    if (!pb_cine_identity(h) || gen != h->boot_generation || bias != h->app_bias ||
        (u64)pid != h->pid) return -116;
    out->bias = bias;
    out->boot = gen;
    out->pid = (u64)pid;
    out->model = first;
    out->verified = 1u;
    out->idle = pb_cine_sample_idle(&first);
    out->recall_inactive = pb_cine_sample_recall_inactive(&first);
    out->log_live = first.scalar[0][0];
    out->log_shadow = first.scalar[0][1];
    out->log_saved = saved_log[0];
    out->keys_bound = pb_cine_keys_bound(&first);
    return 0;
}

static long pb_cine_close_preflight(const struct pb_host_api *h, struct pb_cine_close_state *snap_out) {
    struct pb_cine_close_state s;
    long rc = pb_cine_observe_close(h, &s);
    if (snap_out) *snap_out = s;
    if (rc) return rc;
    if (!s.idle || !s.recall_inactive) return -16;
    /* Safe Log Shooting values: 0 (off) or 1 (flexible-iso). Refuse 2 (cine-ei-quick) and 3 (cine-ei). */
    if (s.log_live > 1u || s.log_shadow > 1u || s.log_saved > 1u ||
        s.log_live != s.log_saved || s.log_live != s.log_shadow) return -34;
    if (s.keys_bound != 0u) return -35;
    return pb_cine_matches_locked(h, &s) ? PB_OK : -11;
}
#endif
