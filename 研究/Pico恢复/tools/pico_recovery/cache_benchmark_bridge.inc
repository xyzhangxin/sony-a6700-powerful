/* SPDX-License-Identifier: GPL-3.0-only. RAM receive + fixed read-only timing. */
#include "fl23_sha256.h"
#include "timer.h"
#include "cache_runtime.inc"
extern u32 full_sha_ce_supported;
extern void full_sha_probe(void);
static u32 cache_benchmark_done;
static u8 cache_read_buf[16384] DMA_SECTION;
void *memset(void *dst,int value,__SIZE_TYPE__ n){volatile u8 *p=dst;while(n--)*p++=(u8)value;return dst;}
static void cache_values(const char *prefix,u32 a,u32 b,u32 c,u32 d) {
    char line[64];u32 n=str_append(line,0,sizeof(line),prefix);u32 v[4]={a,b,c,d};
    for(u32 i=0;i<4;i++){line[n++]=' ';n+=hex_format(line+n,v[i],8);}line[n]=0;fb_info(line);
}
static void cache_digest(const char *prefix,const u8 *digest) {
    char line[64];u32 n=str_append(line,0,sizeof(line),prefix);
    for(u32 i=0;i<16;i++)n+=hex_format(line+n,digest[i],2);line[n]=0;fb_info(line);
}
static void cache_hash(const u8 *p,u32 bytes,u8 *digest) {
    u64 saved=full_sha_begin();SHA256 s;sha_init(&s);sha_add(&s,p,bytes);sha_end(&s,digest);full_sha_close(saved);
}
static int cache_read_hash(u8 *digest) {
    u64 saved=full_sha_begin();SHA256 s;sha_init(&s);
    for(u32 i=0;i<1024;i+=32) {
        if(mmc_read_blocks(FULL_USER_SECTORS-1024+i,cache_read_buf,32)!=MMC_OK){full_sha_close(saved);return -1;}
        sha_add(&s,cache_read_buf,16384);
    }
    sha_end(&s,digest);full_sha_close(saved);return 0;
}
static void cache_benchmark(void) {
    u32 user,boot,got=0,start,rx,sha0,sha1,read0=0,read1=0;u8 h0[32],h1[32],r0[32],r1[32];
    u64 entry=0,active=0,restored;int rc=0,entered=0;
    full_sha_probe();
    if(cache_benchmark_done || cache_exception_level()!=3 || !full_sha_ce_supported || full_geometry(&user,&boot)){
        fb_fail("cache probe unavailable");return;
    }
    cache_benchmark_done=1;entry=cache_control();
    if(entry&5u){fb_fail("cache probe requires MMU/data cache off");return;}
    fb_reply("DATA","00080000");start=timer_ticks();
    while(got<512*1024) {
        u32 n=512*1024-got;if(n>4096)n=4096;u32 amount=usb_bulk_recv(download_buf+got,n);
        if(!amount || amount>n){fb_fail("cache probe short receive");return;}got+=amount;
    }
    rx=timer_ticks()-start;start=timer_ticks();cache_hash(download_buf,got,h0);sha0=timer_ticks()-start;
    if(mmc_select_partition(0)!=MMC_OK){fb_fail("cache probe select failed");return;}
    start=timer_ticks();rc=cache_read_hash(r0);read0=timer_ticks()-start;
    if(rc){fb_fail("cache probe baseline read failed");return;}
    if(cache_enter(&entry)){fb_fail("cache probe enable refused");return;}
    entered=1;active=cache_control();start=timer_ticks();cache_hash(download_buf,got,h1);sha1=timer_ticks()-start;
    start=timer_ticks();rc=cache_read_hash(r1);read1=timer_ticks()-start;
    if(entered)cache_leave(entry);restored=cache_control();
    if(rc){fb_fail("cache probe accelerated read failed");return;}
    if(restored!=entry){fb_fail("cache probe control restore mismatch");return;}
    cache_values("CACHECPU",cache_exception_level(),(u32)entry,(u32)(entry>>32),full_sha_ce_supported);
    cache_values("CACHET0",rx,sha0,sha1,TIMER0_HZ);cache_values("CACHET1",read0,read1,0,0);
    cache_values("CACHECFG",(u32)entry,(u32)active,(u32)restored,0);
    cache_digest("CACHEH00 ",h0);cache_digest("CACHEH01 ",h0+16);cache_digest("CACHEH10 ",h1);cache_digest("CACHEH11 ",h1+16);
    cache_digest("CACHER00 ",r0);cache_digest("CACHER01 ",r0+16);cache_digest("CACHER10 ",r1);cache_digest("CACHER11 ",r1+16);
    fb_okay("RAM cache benchmark complete");
}
