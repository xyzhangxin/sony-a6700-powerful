/* SPDX-License-Identifier: GPL-3.0-only. Fixed 512 KiB RAM-only benchmark. */
#include "fl23_sha256.h"
#include "timer.h"
extern u32 full_sha_force_scalar,full_sha_ce_supported,full_sha_current_el;
extern u64 full_sha_isar0;
static u32 benchmark_done;
void *memset(void *dst,int value,__SIZE_TYPE__ n){volatile u8 *p=dst;while(n--)*p++=(u8)value;return dst;}
static void benchmark_values(const char *prefix,u32 a,u32 b,u32 c,u32 d) {
    char line[64];u32 n=str_append(line,0,sizeof(line),prefix);
    u32 v[4]={a,b,c,d};for(u32 i=0;i<4;i++){line[n++]=' ';n+=hex_format(line+n,v[i],8);}line[n]=0;fb_info(line);
}
static void benchmark_digest(const char *prefix,const u8 *digest) {
    char line[64];u32 n=str_append(line,0,sizeof(line),prefix);
    for(u32 i=0;i<16;i++)n+=hex_format(line+n,digest[i],2);line[n]=0;fb_info(line);
}
static void benchmark_hash(void) {
    u32 user,boot,got=0,start,received,scalar,auto_time;u8 s[32],a[32];SHA256 ctx;u64 saved;
    if(benchmark_done || full_geometry(&user,&boot)){fb_fail("benchmark unavailable");return;}
    benchmark_done=1;fb_reply("DATA","00080000");start=timer_ticks();
    while(got<512*1024) {
        u32 n=512*1024-got;if(n>4096)n=4096;
        u32 amount=usb_bulk_recv(download_buf+got,n);
        if(!amount || amount>n){fb_fail("benchmark receive stopped");return;}got+=amount;
    }
    received=timer_ticks()-start;full_sha_force_scalar=1;start=timer_ticks();
    saved=full_sha_begin();sha_init(&ctx);sha_add(&ctx,download_buf,got);sha_end(&ctx,s);full_sha_close(saved);
    scalar=timer_ticks()-start;full_sha_force_scalar=0;start=timer_ticks();
    saved=full_sha_begin();sha_init(&ctx);sha_add(&ctx,download_buf,got);sha_end(&ctx,a);full_sha_close(saved);
    auto_time=timer_ticks()-start;
    benchmark_values("BENCHCPU",full_sha_current_el,(u32)full_sha_isar0,(u32)(full_sha_isar0>>32),full_sha_ce_supported);
    benchmark_values("BENCHTICKS",received,scalar,auto_time,TIMER0_HZ);
    benchmark_digest("BENCHS0 ",s);benchmark_digest("BENCHS1 ",s+16);
    benchmark_digest("BENCHA0 ",a);benchmark_digest("BENCHA1 ",a+16);
    fb_okay("RAM hash benchmark complete");
}
