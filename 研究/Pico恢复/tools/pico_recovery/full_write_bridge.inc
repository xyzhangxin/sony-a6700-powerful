/* SPDX-License-Identifier: GPL-3.0-only
 * Fixed-unit, fixed-backup batch writer. No arbitrary address/data command.
 * Generic flash, sparse images, encryption, erase and boot config setters
 * are not exposed. Chunk data must match the compiled full-snapshot hash.
 */
#include "fl23_sha256.h"
#include "timer.h"
#include "private_full_batch.h"
static u8 full_verify_buf[16384] DMA_SECTION;
static u32 full_index,full_writes,full_staged,full_resumed,full_stopped,full_table_valid;
void *memset(void *dst,int value,__SIZE_TYPE__ bytes)
{
    volatile u8 *p=(volatile u8 *)dst;while(bytes--)*p++=(u8)value;return dst;
}
static u32 full_age_ms(void) {return timer_ticks()/(TIMER0_HZ/1000u);}
static int full_same(const u8 *a,const u8 *b,u32 n)
{
    u32 different=0;for(u32 i=0;i<n;i++)different|=a[i]^b[i];return !different;
}
static int full_hash_ok(const u8 *data,u32 bytes,const u8 *expected)
{
    SHA256 s;u8 digest[32];sha_init(&s);sha_add(&s,data,bytes);sha_end(&s,digest);
    return full_same(digest,expected,32);
}
static int full_write_identity(void)
{
    u8 cid[16],ext[512];
    if(recovery_read_identity(cid,ext)!=MMC_OK || !full_same(cid,full_expected_cid,16))return -1;
    if(le32(ext+212)!=FULL_USER_SECTORS || ext[226]!=32 || ext[33]!=0 ||
        ext[171]!=0 || ext[173]!=0 || ext[174]!=0 || (ext[179]&0xf8u)!=FULL_BOOT_CONFIG)return -2;
    if(!full_table_valid) {
        if(!full_hash_ok((const u8 *)full_chunks,sizeof(full_chunks),full_table_digest))return -3;
        for(u32 i=0;i<FULL_CHUNK_COUNT;i++) {
            const struct full_chunk *c=full_chunks+i;
            u32 limit=c->dev==0?FULL_USER_SECTORS:FULL_BOOT_SECTORS;
            if(c->dev>2 || !c->sectors || c->sectors>1024 || c->start>=limit || c->sectors>limit-c->start)return -4;
        }
        full_table_valid=1;
    }
    return 0;
}
static void full_receipt(int rc)
{
    char line[64];u32 n=str_append(line,0,sizeof(line),"FULLSTAT ");
    n+=hex_format(line+n,FULL_BATCH_NUMBER,8);line[n++]=' ';
    n+=hex_format(line+n,full_index,8);line[n++]=' ';
    n+=hex_format(line+n,full_writes,8);line[n++]=' ';
    n+=hex_format(line+n,(u32)rc,8);line[n]=0;fb_info(line);
}
static void full_resume(const char *args)
{
    u32 value=0;
    if(full_resumed || full_staged || full_writes || full_stopped || full_age_ms()>=75000) {
        fb_fail("full resume unavailable");return;
    }
    for(u32 i=0;i<8;i++) {
        u8 c=args[i];u32 digit;
        if(c>='0'&&c<='9')digit=c-'0';else if(c>='a'&&c<='f')digit=c-'a'+10;
        else {fb_fail("full resume format");return;}
        value=(value<<4)|digit;
    }
    if(args[8] || value>=FULL_CHUNK_COUNT || full_write_identity()) {fb_fail("full resume scope/unit");return;}
    full_resumed=1;full_index=value;full_receipt(0);fb_okay("full resume fixed index accepted");
}
static void full_stage(void)
{
    char line[16];u32 got=0,n,want;
    if(!full_resumed || full_stopped || full_staged || full_index>=FULL_CHUNK_COUNT || full_age_ms()>=75000 || full_write_identity()) {
        fb_fail("full stage unavailable");return;
    }
    want=full_chunks[full_index].sectors*512;
    if(want>DOWNLOAD_MAX) {full_stopped=1;fb_fail("full staging bound");return;}
    n=hex_format(line,want,8);line[n]=0;fb_reply("DATA",line);
    while(got<want) {
        u32 chunk=want-got;if(chunk>BULK_MAXPACKET*8)chunk=BULK_MAXPACKET*8;
        u32 amount=usb_bulk_recv(download_buf+got,chunk);
        if(!amount || amount>chunk || full_age_ms()>=85000) {full_stopped=1;fb_fail("full receive stopped");return;}
        got+=amount;
    }
    if(!full_hash_ok(download_buf,want,full_chunks[full_index].digest)) {
        full_stopped=1;fb_fail("full snapshot data hash mismatch");return;
    }
    full_staged=1;full_receipt(0);fb_okay("full fixed chunk staged");
}
static int full_readback(const struct full_chunk *c)
{
    SHA256 s;u8 digest[32];u32 done=0;sha_init(&s);
    while(done<c->sectors) {
        u32 count=c->sectors-done;if(count>32)count=32;
        if(mmc_read_blocks(c->start+done,full_verify_buf,count)!=MMC_OK)return -7;
        sha_add(&s,full_verify_buf,count*512);done+=count;
    }
    sha_end(&s,digest);return full_same(digest,c->digest,32)?0:-8;
}
__attribute__((noinline)) static void full_commit(void)
{
    int rc=0;
    if(!full_resumed || full_stopped || !full_staged || full_index>=FULL_CHUNK_COUNT ||
        full_age_ms()>=90000 || full_write_identity()) {fb_fail("full commit unavailable; never resend");return;}
    const struct full_chunk *c=full_chunks+full_index;
    full_staged=0;
    if(mmc_select_partition(c->dev)!=MMC_OK)rc=-5;
    else {
        full_writes++;
        if(mmc_write_blocks(c->start,download_buf,c->sectors)!=MMC_OK)rc=-6;
        else if(mmc_wait_ready()!=MMC_OK)rc=-9;
        else rc=full_readback(c);
    }
    if(rc)full_stopped=1;else full_index++;
    full_receipt(rc);
    if(rc)fb_fail("full write stopped; never resend");else fb_okay("full raw chunk written verified");
}
static void full_pause(void)
{
    if(full_stopped || full_staged || !full_resumed) {fb_fail("full pause unavailable");return;}
    if(mmc_select_partition(0)!=MMC_OK || mmc_wait_ready()!=MMC_OK) {
        full_stopped=1;full_receipt(-10);fb_fail("full pause status failed");return;
    }
    full_stopped=1;full_receipt(0);fb_okay("full boot batch closed ready");
}
