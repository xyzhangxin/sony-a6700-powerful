/* SPDX-License-Identifier: GPL-3.0-only
 * W2 builds select exactly one direction at compile time; no address/data API.
 */
#include "restore_policy.c"
#include "private_w2_capsule.h"
#if W2_ROLE != 2 && W2_ROLE != 3
#error "W2_ROLE must be the fixed marker or original-restore stage"
#endif
void *memset(void *dst,int value,__SIZE_TYPE__ bytes)
{
    volatile u8 *p=(volatile u8 *)dst;
    while(bytes--)*p++=(u8)value;
    return dst;
}
static int w2_identity_qualified;
int r_identity(u8 *unit,u32 *capacity,u32 *cache_policy_qualified)
{
    u8 ext[512];int rc;
    *cache_policy_qualified=0;w2_identity_qualified=0;
    rc=recovery_read_identity(unit,ext);if(rc!=MMC_OK)return rc;
    *capacity=le32(ext+212);
    if(*capacity!=W2_CAPACITY || ext[33]!=0 || !eq(unit,fixed_capsule.unit,16))return -1;
    rc=mmc_select_partition(0);if(rc!=MMC_OK)return rc;
    w2_identity_qualified=1;*cache_policy_qualified=1;return 0;
}
int r_read(u32 lba,u8 *data)
{
    int allowed=0;
    for(u32 i=0;i<9;i++)if(lba==fixed_capsule.target[i].lba)allowed=1;
    for(u32 i=0;i<fixed_capsule.guards;i++)if(lba==fixed_capsule.guard[i].lba)allowed=1;
    if(!w2_identity_qualified || !allowed)return -1;
    return mmc_read_blocks(lba,data,1);
}
int r_write(u32 lba,const u8 *data)
{
#if W2_ROLE == 2
    const u8 *expected=fixed_capsule.challenge;
#else
    const u8 *expected=fixed_capsule.target[0].data;
#endif
    if(!w2_identity_qualified || lba!=fixed_capsule.target[0].lba ||
       !eq(data,expected,512) || r_age_ms()>=90000)return -1;
    return mmc_write_blocks(lba,data,1);
}
int r_sync(void) {return w2_identity_qualified?mmc_wait_ready():-1;}
u32 r_age_ms(void) {return timer_ticks()/(TIMER0_HZ/1000u);}
__attribute__((noinline)) static void w2_commit(void)
{
    char line[64];int rc=recovery_apply(&fixed_capsule,W2_ROLE);
    u32 n=str_append(line,0,sizeof(line),"W2STAT ");
    n+=hex_format(line+n,W2_ROLE,8);line[n++]=' ';
    n+=hex_format(line+n,recovery_write_calls,8);line[n++]=' ';
    n+=hex_format(line+n,recovery_verified_mask,8);line[n++]=' ';
    n+=hex_format(line+n,(u32)rc,8);line[n]=0;fb_info(line);
    if(rc!=0)fb_fail("W2 stopped; do not resend");
#if W2_ROLE == 2
    else fb_okay("W2 marker written verified");
#else
    else fb_okay("W2 original restored verified");
#endif
}
