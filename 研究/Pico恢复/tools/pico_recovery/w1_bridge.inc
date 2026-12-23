/* SPDX-License-Identifier: GPL-3.0-only
 * Private W1 capsule is generated locally; one identical-ciphertext rewrite.
 * Only this bridge is included by the W1 build. Probe builds stay read-only.
 */
#include "restore_policy.c"
#include "private_w1_capsule.h"
/* The standalone SHA implementation's stack initialization can emit memset.
 * Supply the freestanding primitive without a C runtime dependency. */
void *memset(void *dst,int value,__SIZE_TYPE__ bytes)
{
    volatile u8 *p=(volatile u8 *)dst;
    while(bytes--)*p++=(u8)value;
    return dst;
}
static int w1_identity_qualified;
int r_identity(u8 *unit,u32 *capacity,u32 *cache_policy_qualified)
{
    u8 ext[512];
    int rc;
    *cache_policy_qualified=0;
    w1_identity_qualified=0;
    rc=recovery_read_identity(unit,ext);
    if(rc!=MMC_OK)return rc;
    *capacity=le32(ext+212);
    /* This candidate supports ONLY the independently observed cache-off state.
     * A cache-on result is rejected before any storage-data write. */
    if(*capacity!=W1_CAPACITY || ext[33]!=0 || !eq(unit,fixed_capsule.unit,16))return -1;
    rc=mmc_select_partition(0);
    if(rc!=MMC_OK)return rc;
    w1_identity_qualified=1;
    *cache_policy_qualified=1;
    return 0;
}
int r_read(u32 lba,u8 *data)
{
    int allowed=0;
    for(u32 i=0;i<9;i++)if(lba==fixed_capsule.target[i].lba)allowed=1;
    for(u32 i=0;i<fixed_capsule.guards;i++)if(lba==fixed_capsule.guard[i].lba)allowed=1;
    if(!w1_identity_qualified || !allowed)return -1;
    return mmc_read_blocks(lba,data,1);
}
int r_write(u32 lba,const u8 *data)
{
    /* A second independent fence below the generic nine-sector prototype. */
    if(!w1_identity_qualified || lba!=fixed_capsule.target[0].lba ||
       !eq(data,fixed_capsule.target[0].data,512) || r_age_ms()>=90000)return -1;
    return mmc_write_blocks(lba,data,1);
}
int r_sync(void)
{
    if(!w1_identity_qualified)return -1;
    return mmc_wait_ready();
}
u32 r_age_ms(void) {return timer_ticks()/(TIMER0_HZ/1000u);}
__attribute__((noinline)) static void w1_commit(void)
{
    char line[64];
    int rc=recovery_apply(&fixed_capsule,1);
    u32 n=str_append(line,0,sizeof(line),"RWSTAT ");
    n+=hex_format(line+n,recovery_write_calls,8);line[n++]=' ';
    n+=hex_format(line+n,recovery_verified_mask,8);line[n++]=' ';
    n+=hex_format(line+n,(u32)rc,8);line[n]=0;fb_info(line);
    if(rc!=0)fb_fail("W1 stopped; do not resend");
    else fb_okay("W1 identical raw sector written and verified");
}
