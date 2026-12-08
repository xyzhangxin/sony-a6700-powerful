/* SPDX-License-Identifier: GPL-3.0-only
 * OFFLINE qualification prototype. Not linked into the probe or a released
 * camera writer. Platform identity/cache adapters must first be qualified.
 */
typedef unsigned char u8;
typedef unsigned int u32;
typedef unsigned long long u64;
#include "fl23_sha256.h"

struct target { u32 lba; u8 data[512], digest[32]; };
struct guard { u32 lba; u8 digest[32]; };
struct capsule {
    u32 magic, version, targets, guards, cp_start, cp_sectors, minimum_capacity;
    u8 unit[16];
    struct target target[9];
    struct guard guard[32];
    u8 challenge[512], challenge_digest[32];
};
extern int r_identity(u8 *unit, u32 *capacity, u32 *cache_policy_qualified);
extern int r_read(u32 lba, u8 *data);
extern int r_write(u32 lba, const u8 *data);
extern int r_sync(void);
extern u32 r_age_ms(void);
static u32 commit_attempted;
u32 recovery_write_calls;
u32 recovery_verified_mask;
static const u32 partition_offsets[9] = {
    0x253000,0x253200,0x24c600,0x495200,0x5c4e00,
    0x620800,0xcaae00,0xcab000,0x69e600
};
static int eq(const u8 *a,const u8 *b,u32 n) {
    u32 d=0;for(u32 i=0;i<n;i++)d|=a[i]^b[i];return !d;
}
static int hashed(const u8 *data,const u8 *expected) {
    u8 digest[32];SHA256 s;sha_init(&s);sha_add(&s,data,512);sha_end(&s,digest);
    return eq(digest,expected,32);
}
/* stages: 0 dry run, 1 unchanged rewrite, 2 padding challenge,
 * 3 restore padding (including damaged preimage), 4 nine-sector restore. */
int recovery_apply(const struct capsule *p,u32 stage) {
    u8 unit[16],data[512];u32 capacity=0,cache_ok=0,nonzero=0;
    if(commit_attempted)return -1;
    if(stage>4 || p->magic!=0x31575250 || p->version!=1 || p->targets!=9 ||
       !p->guards || p->guards>32 || p->cp_start!=0xec000 || p->cp_sectors!=0x20000 ||
       p->minimum_capacity!=0x379000)return -2;
    for(u32 n=0;n<16;n++)nonzero|=p->unit[n];
    if(!nonzero)return -3;
    for(u32 i=0;i<9;i++) {
        if(p->target[i].lba!=p->cp_start+partition_offsets[i]/512 ||
           !hashed(p->target[i].data,p->target[i].digest))return -4;
    }
    if(!hashed(p->challenge,p->challenge_digest))return -4;
    for(u32 i=0;i<p->guards;i++) {
        if(p->guard[i].lba>=p->minimum_capacity)return -5;
        for(u32 j=0;j<9;j++)if(p->guard[i].lba==p->target[j].lba)return -5;
        for(u32 j=0;j<i;j++)if(p->guard[i].lba==p->guard[j].lba)return -5;
    }
    if(r_identity(unit,&capacity,&cache_ok) || !eq(unit,p->unit,16) ||
       capacity<p->minimum_capacity || cache_ok!=1)return -6;
    if(r_age_ms()>=90000)return -7;
    for(u32 i=0;i<p->guards;i++) {
        if(r_read(p->guard[i].lba,data) || !hashed(data,p->guard[i].digest))return -8;
    }
    /* No data write until every capsule field and every guard has passed. */
    if(stage==0)return 0;
    if((stage==1 || stage==2) &&
       (r_read(p->target[0].lba,data) || !eq(data,p->target[0].data,512)))return -9;
    if(r_age_ms()>=90000)return -7;
    commit_attempted=1;
    const u32 order[9]={8,7,6,5,4,3,2,1,0};
    u32 count=stage==4?9:1;
    for(u32 n=0;n<count;n++) {
        u32 i=stage==4?order[n]:0;
        const u8 *replacement=stage==2?p->challenge:p->target[i].data;
        if(stage==3 || stage==4) {
            if(r_read(p->target[i].lba,data))return -10;
            if(eq(data,replacement,512)) {recovery_verified_mask|=1u<<i;continue;}
        }
        recovery_write_calls++;
        if(r_write(p->target[i].lba,replacement))return -11;
        /* Platform adapter must flush if enabled, then poll ready/status.
         * Returning success without that is not an admissible adapter. */
        if(r_sync())return -12;
        if(r_read(p->target[i].lba,data) || !eq(data,replacement,512))return -13;
        recovery_verified_mask|=1u<<i;
    }
    return 0;
}
