#ifndef PB_FTP_KEYS_H
#define PB_FTP_KEYS_H
/* ILCE-6700 2.00. Only the 50 reviewed custom-key descriptors are eligible
 * for Backup reads. The two recording flags have no Backup descriptors.
 * The model's second word is a stability witness, never the saved choice. */
#include "pb_shutter_state.h"

struct pb_ftp_key_field { u32 rva, key; };
struct pb_ftp_key_guard { u32 rva, size; u8 digest[32]; };
#include "pb_ftp_keys_profile.h"

#define PB_FTP_KEY_COUNT 50u
struct pb_ftp_keys_sample { u32 pair[PB_FTP_KEY_COUNT + 2][2]; };
struct pb_ftp_keys_state {
    u64 bias, boot, pid;
    u32 verified, released, bound, idle;
    struct pb_ftp_keys_sample model;
};
_Static_assert(sizeof(pb_ftp_key_fields)/sizeof(pb_ftp_key_fields[0]) == PB_FTP_KEY_COUNT + 2, "Field count");
_Static_assert(sizeof(pb_ftp_key_saved_by_model)/sizeof(pb_ftp_key_saved_by_model[0]) == 2081, "Choice count");
_Static_assert(sizeof(pb_ftp_key_guards)/sizeof(pb_ftp_key_guards[0]) == 386, "Guard count");

static int pb_ftp_keys_identity(const struct pb_host_api *h) {
    u8 window[64], digest[32];
    for (u32 i=0; i<386; ++i) {
        const struct pb_ftp_key_guard *g=pb_ftp_key_guards+i;
        if (!g->size || g->size>sizeof(window) ||
            h->mem_read_safe(h->app_bias+g->rva,window,g->size)) return 0;
        pb_sha256_calc(window,g->size,digest);
        if (!pb_memeq(digest,g->digest,32)) return 0;
    }
    return 1;
}

static int pb_ftp_keys_model(const struct pb_host_api *h,struct pb_ftp_keys_sample *s) {
    for (u32 i=0; i<PB_FTP_KEY_COUNT+2; ++i) {
        if (h->mem_read_safe(h->app_bias+pb_ftp_key_fields[i].rva,s->pair[i],8)) return 0;
        if (i<2 ? s->pair[i][0]!=0 : s->pair[i][0]>=2081) return 0;
    }
    return 1;
}

static u32 pb_ftp_keys_bound(const struct pb_ftp_keys_sample *s) {
    u32 n=0;
    for (u32 i=2; i<PB_FTP_KEY_COUNT+2; ++i) {
        u32 current=s->pair[i][0];
        if (current==PB_FTP_KEY_ACTION_A || current==PB_FTP_KEY_ACTION_B) n++;
    }
    return n;
}

/* Only model reads inside the caller's lock. A verified binding is valid
 * for restoring the menu on startup but can never authorize removal. */
static int pb_ftp_keys_matches_locked(const struct pb_host_api *h,const struct pb_ftp_keys_state *s) {
    struct pb_ftp_keys_sample now;
    if (!s || !pb_shutter_host_valid(h) || s->verified!=1 || s->idle!=1 ||
        s->bias!=h->app_bias || s->boot!=h->boot_generation || s->pid!=h->pid ||
        !pb_ftp_keys_model(h,&now) ||
        !pb_memeq((const u8 *)&s->model,(const u8 *)&now,sizeof(now))) return 0;
    return s->bound==pb_ftp_keys_bound(&now) && s->released==!s->bound;
}

static long pb_ftp_keys_saved(const struct pb_host_api *h,u64 reader,
                              const struct pb_ftp_keys_sample *s,u32 pass) {
    typedef int (*read_fn)(u32,void *,int);
    for (u32 i=2; i<PB_FTP_KEY_COUNT+2; ++i) {
        u8 guard[16];
        if (h->mem_read_safe(reader,guard,sizeof(guard)) ||
            !pb_memeq(guard,pb_shutter_nread_prefix,sizeof(guard))) return -116;
        u32 data[9];
        u32 fill=pass ? 0x5a5a5a5au : 0xa5a5a5a5u;
        for (u32 j=0; j<9; ++j) data[j]=fill;
        if (((read_fn)reader)(pb_ftp_key_fields[i].key,data+4,4)!=4) return -5;
        for (u32 j=0; j<9; ++j) if (j!=4 && data[j]!=fill) return -5;
        /* The frozen model -> Backup table is injective. Requiring each
         * independent read to equal the same entry proves agreement without
         * accepting an unmapped raw value as a model index. */
        if (data[4]!=pb_ftp_key_saved_by_model[s->pair[i][0]]) return -11;
    }
    return 0;
}

/* 0: verified and free. -16 with verified=1: at least one FTP binding.
 * Every other failure leaves verified=0. Never call with the model locked. */
static long pb_ftp_keys_observe(const struct pb_host_api *h,struct pb_ftp_keys_state *out) {
    if (!out) return -22;
    out->verified=out->released=out->bound=out->idle=0;
    if (!pb_shutter_host_valid(h)) return -22;
    long pid=pb_sc(SYS_GETPID,0,0,0,0,0,0);
    u64 gen=h->boot_generation,bias=h->app_bias;
    if (pid<=0 || (u64)pid!=h->pid) return -116;
    u64 reader=pb_shutter_reader();
    if (!reader || !pb_ftp_keys_identity(h)) return -116;
    struct pb_ftp_keys_sample first,now;
    if (!pb_ftp_keys_model(h,&first)) return -11;
    for (u32 pass=0; pass<2; ++pass) {
        if (pass && pb_shutter_reader()!=reader) return -116;
        long rc=pb_ftp_keys_saved(h,reader,&first,pass);
        if (rc) return rc;
        if (!pb_ftp_keys_model(h,&now) ||
            !pb_memeq((const u8 *)&first,(const u8 *)&now,sizeof(now))) return -11;
    }
    if (!pb_ftp_keys_identity(h) || gen!=h->boot_generation || bias!=h->app_bias ||
        (u64)pid!=h->pid) return -116;
    out->model=first;
    out->bias=bias;
    out->boot=gen;
    out->pid=(u64)pid;
    out->bound=pb_ftp_keys_bound(&first);
    out->released=!out->bound;
    out->idle=out->verified=1;
    return out->bound ? -16 : 0;
}
#endif
