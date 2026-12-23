/* Candidate only. Fixed Sony model transitions (same as close_setting.c) plus
 * native Sony video custom key setters restoring ONLY conflicting keys to
 * Follow Still Custom (0x4b0 -> Backup 0x35d) followed by synchronous commit.
 * No arbitrary setting, arbitrary key value, direct Backup write or flash op.
 * Existing uninstall preflight and cleanup remain read-only. */
struct CloseGuard {u64 address; u32 size; u8 digest[32];};
#include "close-setting-profile.h"
#include "removal-key-profile.h"
_Static_assert(CLOSE_SETTING_GUARDS == 83, "ILCE-6700 2.00 setting profile");
_Static_assert(REMOVAL_KEY_GUARDS == 11, "ILCE-6700 2.00 video key setter profile");

static int removal_check_guards(const struct pb_host_api *h, const struct CloseGuard *arr, u32 count) {
    u8 buf[128], digest[32];
    for (u32 i=0; i<count; ++i) {
        const struct CloseGuard *g = &arr[i];
        if (!g->size || g->size > sizeof(buf) ||
            h->mem_read_safe(h->app_bias+g->address, buf, g->size)) return 0;
        pb_sha256_calc(buf,g->size,digest);
        if (!pb_memeq(digest,g->digest,32)) return 0;
    }
    return 1;
}

static int removal_identity(const struct pb_host_api *h) {
    return removal_check_guards(h, close_setting_guards, CLOSE_SETTING_GUARDS) &&
           removal_check_guards(h, removal_key_guards, REMOVAL_KEY_GUARDS);
}

#ifdef PB_CINE_EI_STATE_H
typedef struct pb_cine_close_state removal_state;
#define removal_observe pb_cine_observe_close
#define removal_matches pb_cine_matches_locked
#define removal_live(s) ((s).log_live)
#define removal_saved(s) ((s).log_saved)
#define removal_shadow(s) ((s).log_shadow)
#define removal_active(v) ((v)==2u || (v)==3u)
#define removal_safe_mode(v) ((v)<=1u)
#define REMOVAL_NAME "prepare-ei-off"
#define REMOVAL_SETTER 0x2e0e768
#else
typedef struct pb_exp_state removal_state;
#define removal_observe pb_exp_observe
#define removal_matches pb_exp_matches_locked
#define removal_live(s) ((s).mode_live)
#define removal_saved(s) ((s).mode_saved)
#define removal_shadow(s) ((s).mode_shadow)
#define removal_active(v) ((v)==1u)
#define removal_safe_mode(v) ((v)==0u)
#define REMOVAL_NAME "prepare-pasm"
#define REMOVAL_SETTER 0x2db2e44
#endif

/* Both profiles use the same ordered ten video keys (VIDEO_KEY_IDS).
 * Report exact conflicts only. Never infer an assignment from a key number. */
static u32 removal_conflicts(const removal_state *s) {
    u32 mask=0;
    if (!s->verified) return 0;
    for (u32 i=0;i<10;i++) {
        const u32 c=s->model.keys[i][0];
#ifdef PB_CINE_EI_STATE_H
        if (c==PB_CINE_CHOICE_BASE_ISO) mask|=1u<<i;
#else
        if (c==PB_EXP_CHOICE_AV || c==PB_EXP_CHOICE_TV || c==PB_EXP_CHOICE_ISO) mask|=1u<<i;
#endif
    }
    return mask;
}

static u32 removal_popcount10(u32 mask) {
    u32 n=0;
    for (u32 i=0;i<10u;++i) if (mask & (1u<<i)) ++n;
    return n;
}

static int removal_ready(const removal_state *s) {
    if (!s->verified || !s->idle || !s->recall_inactive) return 0;
    const u32 live=removal_live(*s);
    if (live!=removal_shadow(*s) || live!=removal_saved(*s)) return 0;
    const int need_mode=removal_active(live);
    if (!need_mode && !removal_safe_mode(live)) return 0;
    const u32 mask=removal_conflicts(s);
    if (removal_popcount10(mask)!=s->keys_bound) return 0;
    return need_mode || mask!=0u;
}

/* One explicit request, bound to boot, previous mode, and exact conflict_mask.
 * On an uncertain result never retry a setter. The web client polls fresh status instead. */
static long removal_prepare(const struct pb_host_api *h, const struct pb_resource_request *r) {
    if (r->version!=PB_RESOURCE_ABI || r->slot || !r->name ||
        !pb_streq(r->name,REMOVAL_NAME,32) || !r->input || r->input_bytes!=16) return -22;
    u32 fields[4];
    memcpy(fields,r->input,sizeof(fields));
    if (fields[0]!=20101 || !fields[1] || fields[1]!=h->boot_generation || fields[3]>=1024u) return -116;
    const int req_need_mode=removal_active(fields[2]);
    if (!req_need_mode && !removal_safe_mode(fields[2])) return -116;
    if (!req_need_mode && fields[3]==0u) return -116;
    removal_state before;
    long rc=removal_observe(h,&before);
    if (rc) return rc;
    const u32 mask=removal_conflicts(&before);
    if (!removal_ready(&before) || fields[2]!=removal_live(before) || fields[3]!=mask) return -11;
    if (!removal_identity(h)) return -116;
    const int need_mode=removal_active(removal_live(before));
    u64 lock[4]={0}, object[4]={0}, bias=h->app_bias;
    void (*enter)(void*)=(void*)(bias+0x3137990);
    void (*leave)(void*)=(void*)(bias+0x313759c);
    rc=-11;
    enter(lock);
    if (removal_matches(h,&before)) {
        rc=0;
        if (need_mode) {
            ((void(*)(void*))(bias+0x2d1b0bc))(object);
            if (object[0]!=bias+0x8d22f58) rc=-116;
        }
        if (!rc) {
            for (u32 i=0;i<10u;++i) {
                if (mask & (1u<<i)) {
                    ((void(*)(u32))(bias+removal_key_setters[i]))(REMOVAL_KEY_FOLLOW_STILL);
                }
            }
            if (need_mode) {
                ((void(*)(void*,u32))(bias+REMOVAL_SETTER))(object,0);
            }
            if (mask) {
                ((void(*)(void))(bias+REMOVAL_COMMIT_FN))();
            }
        }
    }
    leave(lock);
    if (rc) return rc;
    removal_state after;
    const u32 expected_mode=need_mode ? 0u : removal_live(before);
    if (removal_observe(h,&after) || !after.verified || !after.idle || !after.recall_inactive ||
        after.boot!=before.boot || after.pid!=before.pid || after.bias!=before.bias ||
        after.keys_bound!=0u || removal_conflicts(&after)!=0u ||
        removal_live(after)!=expected_mode || removal_saved(after)!=expected_mode ||
        removal_shadow(after)!=expected_mode) return -115;
    for (u32 i=0;i<10u;++i) {
        if (mask & (1u<<i)) {
            if (after.model.keys[i][0]!=REMOVAL_KEY_FOLLOW_STILL) return -115;
        } else {
            if (after.model.keys[i][0]!=before.model.keys[i][0] ||
                after.model.keys[i][1]!=before.model.keys[i][1]) return -115;
        }
    }
    return 0;
}
