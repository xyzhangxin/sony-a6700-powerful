#ifndef PB_FTP_STATE_H
#define PB_FTP_STATE_H
/* ILCE-6700 2.00 / PB API 1. Reuse the verified AP Backup reader and
 * model checks. No FTP session, server fields, account, or setting writes. */
#include "pb_shutter_state.h"

struct pb_ftp_observer_field { u32 rva, width, limit; };
struct pb_ftp_observer_guard { u32 rva, size; u8 digest[32]; };
#include "pb_ftp_state_profile.h"

struct pb_ftp_state {
    /* Public observation. Sony's main switch is 0 ON / 1 OFF. */
    u32 current, shadow, saved, camera_idle;
    u32 transfer_idle, connection_idle, media_released, io_idle;
    /* Private, valid only for an immediately following locked check.
     * Do not expose process addresses or the observation digest over PB. */
    u64 observer_bias, observer_generation, observer_client_base;
    u8 observer_digest[32];
};

struct pb_ftp_observer_snapshot {
    u64 table, client, media, channels, thread[2], first, last, first_node, last_node;
    u32 threads, count, client_state, channel_state[2], occupied;
    u8 field[20][2];
};
_Static_assert(sizeof(pb_ftp_observer_fields)/sizeof(*pb_ftp_observer_fields)==20, "Wrong FTP field count");
_Static_assert(sizeof(struct pb_ftp_observer_snapshot)==144, "Unexpected observer padding");

static int pb_ftp_host_valid(const struct pb_host_api *h) {
    return pb_shutter_host_valid(h);
}

/* The release observer recognizes the exact executable client mapping at
 * offset zero. Reject ambiguity or a truncated map. Retain no map records. */
static int pb_ftp_observer_line(const u8 *p,const u8 *end,u64 *base) {
    static const char path[]="/usr/lib/libInfraFtpClient.so";
    u64 lo, hi, offset;
    if (!pb_shutter_hex(&p,end,&lo) || p==end || *p++!='-' ||
        !pb_shutter_hex(&p,end,&hi) || hi<=lo || end-p<7 || *p++!=' ') return 0;
    if (!pb_memeq(p,(const u8 *)"r-xp ",5)) return 1;
    p+=5;
    if (!pb_shutter_hex(&p,end,&offset)) return 0;
    if (offset) return 1;
    for (u32 i=0;i<2;i++) {
        if (p==end || *p!=' ') return 0;
        while (p<end && *p==' ') ++p;
        if (p==end) return 0;
        while (p<end && *p!=' ') ++p;
    }
    while (p<end && *p==' ') ++p;
    if ((u64)(end-p)!=sizeof(path)-1 || !pb_memeq(p,(const u8 *)path,sizeof(path)-1)) return 1;
    if (*base || !lo || (lo&4095u) || lo>=0x8000000000ULL-0x50000u || hi>0x8000000000ULL) return 0;
    for (u32 i=0;i<sizeof(pb_ftp_client_guards)/sizeof(*pb_ftp_client_guards);i++) {
        const struct pb_ftp_observer_guard *g=pb_ftp_client_guards+i;
        if (lo+g->rva+g->size>hi) return 0;
    }
    *base=lo;
    return 1;
}

static u64 pb_ftp_observer_client(void) {
    u8 chunk[512], line[512];
    u64 base=0, total=0;
    u32 pos=0;
    int complete=0;
    long fd=pb_sc(SYS_OPENAT,AT_FDCWD,(long)"/proc/self/maps",O_RDONLY|O_CLOEXEC,0,0,0);
    if (fd<0) return 0;
    for (u32 r=0;r<1024u;r++) {
        long n=pb_sc(SYS_READ,fd,(long)chunk,sizeof(chunk),0,0,0);
        if (n==-4) continue;
        if (n<0 || n>(long)sizeof(chunk)) break;
        if (!n) { complete=!pos; break; }
        total+=(u64)n;
        if (total>131072u) break;
        for (long i=0;i<n;i++) {
            if (chunk[i]=='\n') {
                if (!pb_ftp_observer_line(line,line+pos,&base)) goto done;
                pos=0;
            } else {
                if (pos>=sizeof(line)) goto done;
                line[pos++]=chunk[i];
            }
        }
    }
done:
    if (pb_sc(SYS_CLOSE,fd,0,0,0,0,0)) return 0;
    return complete ? base : 0;
}

static int pb_ftp_observer_check(const struct pb_host_api *h,u64 base,
                                 const struct pb_ftp_observer_guard *guards,u32 count) {
    u8 raw[64], digest[32];
    for (u32 i=0;i<count;i++) {
        const struct pb_ftp_observer_guard *g=guards+i;
        if (g->size>sizeof(raw) || h->mem_read_safe(base+g->rva,raw,g->size)) return 0;
        pb_sha256_calc(raw,g->size,digest);
        if (!pb_memeq(digest,g->digest,sizeof(digest))) return 0;
    }
    return 1;
}

static int pb_ftp_observer_identity(const struct pb_host_api *h,u64 lib) {
    return pb_ftp_observer_check(h,h->app_bias,pb_ftp_app_guards,
             sizeof(pb_ftp_app_guards)/sizeof(*pb_ftp_app_guards)) &&
           pb_ftp_observer_check(h,lib,pb_ftp_client_guards,
             sizeof(pb_ftp_client_guards)/sizeof(*pb_ftp_client_guards));
}

static int pb_ftp_observer_pointer(u64 p,u32 width,u32 alignment) {
    return p<0x8000000000ULL-width && !(p&(alignment-1u));
}

/* Read only the lifecycle markers used by native/close_state.c. The data
 * manager survives stopped transfers. Never traverse a queue or read files.
 * No callback, library lookup or Backup service is invoked under model lock. */
static int pb_ftp_observer_resources(const struct pb_host_api *h,u64 lib,struct pb_ftp_observer_snapshot *s) {
    u64 a,b;
    if (h->mem_read_safe(lib+0x46ea8u,&a,8) || a!=lib+0x483f8u ||
        h->mem_read_safe(lib+0x46e78u,&b,8) || b!=lib+0x48400u ||
        h->mem_read_safe(a,&s->table,8) || h->mem_read_safe(b,&s->threads,4) ||
        h->mem_read_safe(lib+0x483b8u,&s->client,8) ||
        h->mem_read_safe(lib+0x48408u,&s->media,8) ||
        h->mem_read_safe(lib+0x48528u,&s->channels,8) ||
        h->mem_read_safe(lib+0x48534u,&s->count,4)) return 0;
    if (s->count>2 || s->threads!=s->count || !!s->channels!=!!s->count ||
        !pb_ftp_observer_pointer(s->table,0,8) ||
        !pb_ftp_observer_pointer(s->channels,s->count*0x1a8u,8) ||
        !pb_ftp_observer_pointer(s->client,0xac4u,8) ||
        !pb_ftp_observer_pointer(s->media,0x80u,8)) return 0;
    for (u32 i=0;i<s->count;i++) {
        u64 row=s->channels+i*0x1a8u;
        if (h->mem_read_safe(row,&s->channel_state[i],4) ||
            h->mem_read_safe(row+16,&s->thread[i],8) ||
            (s->channel_state[i]>4 && s->channel_state[i]!=0xffffffffu) ||
            !pb_ftp_observer_pointer(s->thread[i],0,8)) return 0;
        if (s->channel_state[i] || s->thread[i]) s->occupied=1;
    }
    if (s->client) {
        if (h->mem_read_safe(s->client+0xac0u,&s->client_state,4) || s->client_state>16) return 0;
        if (s->client_state>1) s->occupied=1;
    }
    if (s->media) {
        if (h->mem_read_safe(s->media+0x40u,&s->first,8) ||
            h->mem_read_safe(s->media+0x58u,&s->first_node,8) ||
            h->mem_read_safe(s->media+0x60u,&s->last,8) ||
            h->mem_read_safe(s->media+0x78u,&s->last_node,8) ||
            !pb_ftp_observer_pointer(s->first,0,4) || !pb_ftp_observer_pointer(s->last,0,4) ||
            !pb_ftp_observer_pointer(s->first_node,0,8) || !pb_ftp_observer_pointer(s->last_node,0,8) ||
            !!s->first!=!!s->last || !!s->first_node!=!!s->last_node) return 0;
        if (!s->first || !s->first_node || s->first!=s->last || s->first_node!=s->last_node) s->occupied=1;
    }
    return 1;
}

static int pb_ftp_observer_sample(const struct pb_host_api *h,u64 lib,struct pb_ftp_observer_snapshot *s) {
    for (u32 i=0;i<sizeof(*s);i++) ((u8 *)s)[i]=0;
    for (u32 i=0;i<20;i++) {
        const struct pb_ftp_observer_field *f=pb_ftp_observer_fields+i;
        u32 row[2];
        if (h->mem_read_safe(h->app_bias+f->rva,row,2*f->width)) return 0;
        for (u32 j=0;j<2;j++) {
            u32 v=f->width==1 ? ((const u8 *)row)[j] : row[j];
            if (v>=f->limit) return 0;
            s->field[i][j]=(u8)v;
        }
        /* The derived internal state can legitimately update only current.
         * Keep both halves in the comparison, including this exception. */
        if (i!=PB_FTP_OBS_FTP_FUNCTION_INTERNAL_STATE && s->field[i][0]!=s->field[i][1]) return 0;
    }
    return pb_ftp_observer_resources(h,lib,s);
}

static int pb_ftp_observer_saved(const struct pb_host_api *h,u64 reader,u32 *saved) {
    typedef int (*read_fn)(u32,void *,int);
    u8 signature[16], data[33];
    if (h->mem_read_safe(reader,signature,sizeof(signature)) ||
        !pb_memeq(signature,pb_shutter_nread_prefix,sizeof(signature))) return 0;
    for (u32 i=0;i<sizeof(data);i++) data[i]=0xa5;
    int n=((read_fn)reader)(PB_FTP_OBS_KEY,data+16,1);
    if (n!=1 || data[16]>1) return 0;
    for (u32 i=0;i<16;i++) if (data[i]!=0xa5 || data[17+i]!=0xa5) return 0;
    *saved=data[16];
    return 1;
}

static void pb_ftp_observer_result(const struct pb_ftp_observer_snapshot *s,struct pb_ftp_state *a) {
    u32 flags=0;
    for (u32 i=0;i<20;i++) if (s->field[i][0]) flags|=1u<<i;
    int stopped=s->field[PB_FTP_OBS_FTP_TRANSFER_CANCELING][0]==1 &&
                s->field[PB_FTP_OBS_FTP_STOPPING][0]==1 &&
                !s->field[PB_FTP_OBS_FTP_FUNCTION_INTERNAL_STATE][0] &&
                s->field[PB_FTP_OBS_FTP_TRANSFER_STATE][0]==10;
    a->current=s->field[PB_FTP_OBS_SETTING_FTP_FUNCTION][0];
    a->shadow=s->field[PB_FTP_OBS_SETTING_FTP_FUNCTION][1];
    a->camera_idle=!s->field[PB_FTP_OBS_MOVIE_RECORDING_STATUS][0] &&
                   !s->field[PB_FTP_OBS_MOVIE_RECORDING_STATUS_2ND][0];
    a->transfer_idle=stopped && !(flags&PB_FTP_OBS_PENDING);
    a->connection_idle=a->transfer_idle;
    a->media_released=a->transfer_idle && !s->occupied;
    a->io_idle=stopped && !(flags&PB_FTP_OBS_IO_PENDING) && !s->occupied;
}

static void pb_ftp_observer_digest(const struct pb_ftp_observer_snapshot *s,
                                   const struct pb_ftp_state *a,u8 digest[32]) {
    SHA256 hash;
    sha_init(&hash);
    sha_add(&hash,(const u8 *)s,sizeof(*s));
    sha_add(&hash,(const u8 *)a,__builtin_offsetof(struct pb_ftp_state,observer_digest));
    sha_end(&hash,digest);
}

/* Only for a freshly observed, plugin-owned state. Check all inputs, even
 * when an aggregate idle flag would be identical. No I/O except safe reads.
 * The caller separately decides which states permit its operation. */
static int pb_ftp_matches_locked(const struct pb_host_api *h,const struct pb_ftp_state *a) {
    struct pb_ftp_observer_snapshot s;
    u8 digest[32];
    if (!a || !pb_ftp_host_valid(h) || h->app_bias!=a->observer_bias ||
        h->boot_generation!=a->observer_generation || !a->observer_client_base ||
        a->observer_client_base>=0x8000000000ULL-0x50000u || (a->observer_client_base&4095u) ||
        !pb_ftp_observer_sample(h,a->observer_client_base,&s)) return 0;
    pb_ftp_observer_digest(&s,a,digest);
    return pb_memeq(digest,a->observer_digest,sizeof(digest));
}

static long pb_ftp_observe(const struct pb_host_api *h,struct pb_ftp_state *out) {
    if (!out || !pb_ftp_host_valid(h)) return -22;
    long pid=pb_sc(SYS_GETPID,0,0,0,0,0,0);
    if (pid<=0 || (u64)pid!=h->pid) return -116;
    const u64 bias=h->app_bias,gen=h->boot_generation;
    const u64 lib=pb_ftp_observer_client(), reader=pb_shutter_reader();
    if (!lib || !reader || !pb_ftp_observer_identity(h,lib)) return -116;
    struct pb_ftp_observer_snapshot before, check;
    u32 saved[2];
    if (!pb_ftp_observer_sample(h,lib,&before)) return -5;
    for (u32 i=0;i<2;i++) {
        if (i && (pb_ftp_observer_client()!=lib || pb_shutter_reader()!=reader)) return -116;
        if (!pb_ftp_observer_saved(h,reader,saved+i)) return -5;
        if (!pb_ftp_observer_sample(h,lib,&check) ||
            !pb_memeq((const u8 *)&before,(const u8 *)&check,sizeof(before))) return -11;
    }
    if (saved[0]!=saved[1]) return -11;
    if (h->app_bias!=bias || h->boot_generation!=gen || h->pid!=(u64)pid ||
        !pb_ftp_observer_identity(h,lib)) return -116;
    pb_ftp_observer_result(&before,out);
    out->saved=saved[0];
    out->observer_bias=bias;
    out->observer_generation=gen;
    out->observer_client_base=lib;
    pb_ftp_observer_digest(&before,out,out->observer_digest);
    return 0;
}
#endif
