#ifndef PB_SHUTTER_STATE_H
#define PB_SHUTTER_STATE_H
/* ILCE-6700 2.00. Read-only, no resource-controlled key, address, or function.
 * The caller owns serialization and decides whether a transition is safe.
 * Never run the complete observation under Sony's model lock. */
#include "pb_app.h"
#include "pb_freestanding.h"

struct pb_shutter_state {
    u32 main_now, main_shadow, main_saved, link_now, link_shadow, link_saved, silent, idle;
};
struct pb_shutter_field { u32 rva, width, limit; };
struct pb_shutter_guard { u32 rva, size; u8 digest[32]; };
#include "pb_shutter_state_profile.h"

struct pb_shutter_sample { u32 value[9][2]; };
_Static_assert(sizeof(pb_shutter_fields)/sizeof(pb_shutter_fields[0]) == 9, "Unexpected setting count");

static int pb_shutter_host_valid(const struct pb_host_api *h) {
    return h && h->abi_version == PB_ABI_VER && h->boot_generation && h->mem_read_safe &&
           h->app_bias && !(h->app_bias & 4095u) && h->app_bias < 0x8000000000ULL-0x15000000ULL;
}

static int pb_shutter_model(const struct pb_host_api *h, struct pb_shutter_sample *s) {
    for (u32 i=0; i<9; ++i) {
        const struct pb_shutter_field *f = pb_shutter_fields+i;
        u32 row[2];
        if (h->mem_read_safe(h->app_bias+f->rva, row, 2u*f->width)) return 0;
        for (u32 j=0; j<2; ++j) {
            u32 v = f->width==1 ? ((const u8 *)row)[j] : row[j];
            if (v >= f->limit) return 0;
            s->value[i][j] = v;
        }
        /* Preserve rule overrides on the two settings. Idle and the silent
         * mode input must be unambiguous, in both current and shadow. */
        if (i>=2 && s->value[i][0]!=s->value[i][1]) return 0;
    }
    return 1;
}

static int pb_shutter_sample_idle(const struct pb_shutter_sample *s) {
    for (u32 i=3; i<9; ++i) if (s->value[i][0]) return 0;
    return 1;
}

/* Locked recheck contains no I/O other than host mem_read_safe. Only idle
 * samples can be compared exactly from this public (aggregated) snapshot. */
static int pb_shutter_matches_locked(const struct pb_host_api *h, const struct pb_shutter_state *expected) {
    struct pb_shutter_sample s;
    return expected && expected->idle==1 && pb_shutter_host_valid(h) && pb_shutter_model(h,&s) &&
           pb_shutter_sample_idle(&s) &&
           s.value[0][0]==expected->main_now && s.value[0][1]==expected->main_shadow &&
           s.value[1][0]==expected->link_now && s.value[1][1]==expected->link_shadow &&
           s.value[2][0]==expected->silent;
}

static int pb_shutter_model_identity(const struct pb_host_api *h) {
    u8 buf[144], digest[32];
    for (u32 i=0; i<sizeof(pb_shutter_guards)/sizeof(pb_shutter_guards[0]); ++i) {
        const struct pb_shutter_guard *g = pb_shutter_guards+i;
        if (g->size>sizeof(buf) || h->mem_read_safe(h->app_bias+g->rva,buf,g->size)) return 0;
        pb_sha256_calc(buf,g->size,digest);
        if (!pb_memeq(digest,g->digest,32)) return 0;
    }
    return 1;
}

/* Same private executable mapping and fixed Backup_nread identity as the
 * released operation_logger.c. Parse only one line at a time, never retain
 * or export the process map. Require an exact pathname and unique match. */
static int pb_shutter_hex(const u8 **at,const u8 *end,u64 *out) {
    u64 v=0;
    const u8 *p=*at;
    for (;p<end;++p) {
        u8 c=*p;
        if (c>='0' && c<='9') c-='0';
        else if (c>='a' && c<='f') c=c-'a'+10;
        else break;
        if (p-*at>=16) return 0;
        v=(v<<4)|c;
    }
    if (p==*at) return 0;
    *at=p;
    *out=v;
    return 1;
}

static int pb_shutter_map_line(const u8 *p,const u8 *end,u64 *reader) {
    const char path[]="/usr/lib/libbackup.so";
    u64 lo,hi,offset;
    if (!pb_shutter_hex(&p,end,&lo) || p==end || *p++!='-' ||
        !pb_shutter_hex(&p,end,&hi) || hi<=lo || end-p<7 || *p++!=' ') return 0;
    if (!pb_memeq(p,(const u8 *)"r-xp ",5)) return 1;
    p+=5;
    if (!pb_shutter_hex(&p,end,&offset)) return 0;
    /* Device and inode are followed by variable amounts of whitespace. */
    for (u32 i=0;i<2;i++) {
        if (p==end || *p!=' ') return 0;
        while (p<end && *p==' ') ++p;
        if (p==end) return 0;
        while (p<end && *p!=' ') ++p;
    }
    while (p<end && *p==' ') ++p;
    if ((u64)(end-p)!=sizeof(path)-1 || !pb_memeq(p,(const u8 *)path,sizeof(path)-1)) return 1;
    if (*reader || lo<=offset || ((lo-offset)&4095u) || hi>0x8000000000ULL) return 0;
    u64 entry=lo-offset+PB_SHUTTER_NREAD;
    if (entry<lo || entry+sizeof(pb_shutter_nread_prefix)>hi) return 0;
    *reader=entry;
    return 1;
}

static u64 pb_shutter_reader(void) {
    u8 input[512], line[512];
    u64 entry=0, total=0;
    u32 at=0;
    int complete=0;
    long fd=pb_sc(SYS_OPENAT,AT_FDCWD,(long)"/proc/self/maps",O_RDONLY|O_CLOEXEC,0,0,0);
    if (fd<0) return 0;
    for (u32 r=0;r<1024u;r++) {
        long n=pb_sc(SYS_READ,fd,(long)input,sizeof(input),0,0,0);
        if (n==-4) continue;
        if (n<0 || n>(long)sizeof(input)) break;
        if (!n) { complete=!at; break; }
        total+=(u64)n;
        if (total>131072u) break;
        for (long i=0;i<n;i++) {
            if (input[i]=='\n') {
                if (!pb_shutter_map_line(line,line+at,&entry)) goto done;
                at=0;
            } else {
                if (at>=sizeof(line)) goto done;
                line[at++]=input[i];
            }
        }
    }
done:
    if (pb_sc(SYS_CLOSE,fd,0,0,0,0,0)) return 0;
    return complete ? entry : 0;
}

static int pb_shutter_saved_pair(const struct pb_host_api *h,u64 reader,u32 saved[2]) {
    typedef int (*pb_shutter_read_fn)(u32,void *,int);
    for (u32 i=0;i<2;i++) {
        u8 guard[16], data[33];
        if (h->mem_read_safe(reader,guard,sizeof(guard)) ||
            !pb_memeq(guard,pb_shutter_nread_prefix,sizeof(guard))) return 0;
        for (u32 j=0;j<sizeof(data);j++) data[j]=0xa5;
        int rc=((pb_shutter_read_fn)reader)(pb_shutter_keys[i],data+16,1);
        if (rc!=1 || data[16]>1) return 0;
        for (u32 j=0;j<16;j++) if (data[j]!=0xa5 || data[17+j]!=0xa5) return 0;
        saved[i]=data[16];
    }
    return 1;
}

static long pb_shutter_observe(const struct pb_host_api *h,struct pb_shutter_state *out) {
    if (!out || !pb_shutter_host_valid(h)) return -22;
    long pid=pb_sc(SYS_GETPID,0,0,0,0,0,0);
    if (pid<=0 || (u64)pid!=h->pid) return -116;
    u64 bias=h->app_bias, gen=h->boot_generation, reader=pb_shutter_reader();
    if (!reader || !pb_shutter_model_identity(h)) return -116;
    struct pb_shutter_sample before, check;
    u32 first[2], second[2];
    if (!pb_shutter_model(h,&before)) return -5;
    for (u32 pass=0;pass<2;pass++) {
        if (pass && pb_shutter_reader()!=reader) return -116;
        if (!pb_shutter_saved_pair(h,reader,pass?second:first)) return -5;
        if (!pb_shutter_model(h,&check) ||
            !pb_memeq((const u8 *)&before,(const u8 *)&check,sizeof(before))) return -11;
    }
    if (first[0]!=second[0] || first[1]!=second[1]) return -11;
    if (bias!=h->app_bias || gen!=h->boot_generation || (u64)pid!=h->pid ||
        !pb_shutter_model_identity(h)) return -116;
    out->main_now=before.value[0][0];
    out->main_shadow=before.value[0][1];
    out->main_saved=first[0];
    out->link_now=before.value[1][0];
    out->link_shadow=before.value[1][1];
    out->link_saved=first[1];
    out->silent=before.value[2][0];
    out->idle=(u32)pb_shutter_sample_idle(&before);
    return 0;
}
#endif
