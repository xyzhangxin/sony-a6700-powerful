/* Fixed FL23 carrier file transaction. No path/address from the host.
 * Upload is append-only into O_EXCL .new, complete SHA checked before atomic
 * rename. Unknown existing content is never replaced or deleted. A lost
 * reply is not a reason for the host to repeat this constructor.
 */
typedef unsigned char u8;
typedef unsigned int u32;
typedef unsigned long long u64;
#include "sha256.h"
#include "file-profile.h"
#define CHUNK 65536u
#define HEADER 72u
static const char exchange[]="/tmp/jiritsu/tmmc.jit";
static const char live[]="/setting/fl23";
static const char fresh[]="/setting/fl23.new";
static const char closed[]="/setting/fl23.off";
static const char gen_path[]="/setting/fl23gen";
#define GEN_PAGE 4096u
#define GEN_STRIDE 16384u
#define GEN_SLOTS 3u
#define GEN_BYTES (GEN_STRIDE*GEN_SLOTS)
#define GEN_TAG 0x314e454733324c46ULL
static u8 input[HEADER+CHUNK],output[44+CHUNK],buffer[CHUNK];
static long sc(long nr,long a,long b,long c,long d){
 register long x8 __asm__("x8")=nr,x0 __asm__("x0")=a,x1 __asm__("x1")=b,x2 __asm__("x2")=c,x3 __asm__("x3")=d;
 __asm__ volatile("svc #0":"+r"(x0):"r"(x8),"r"(x1),"r"(x2),"r"(x3):"memory","cc");return x0;
}
static int same(const u8*a,const u8*b,u32 n){u32 x=0;for(u32 i=0;i<n;i++)x|=a[i]^b[i];return !x;}
static u32 get32(u32 at){return (u32)input[at]|(u32)input[at+1]<<8|(u32)input[at+2]<<16|(u32)input[at+3]<<24;}
static void put32(u32 at,u32 v){for(u32 i=0;i<4;i++)output[at+i]=v>>(8*i);}
static int io(long nr,long fd,u8*p,u32 n,u32 off){
 for(u32 tries=0;n&&tries<1024;tries++){
  long got=sc(nr,fd,(long)p,n,off);if(got==-4)continue;
  if(got<=0||(u64)got>n)return 0;p+=got;n-=got;off+=got;
 }return !n;
}
static int sync(long fd){for(u32 i=0;i<16;i++){long rc=sc(82,fd,0,0,0);if(!rc)return 1;if(rc!=-4)return 0;}return 0;}
/* Target AArch64 UAPI: O_NOFOLLOW=0100000, O_CLOEXEC=02000000. */
static long open_file(const char*p,int writing){return sc(56,-100,(long)p,writing?0x88001:0x88000,0600);}
#ifndef FILE_VARIANT_COUNT
#define FILE_VARIANT_COUNT 1u
struct FileVariant {u32 flags,bytes;u8 digest[32];};
static const struct FileVariant FILE_VARIANTS[]={{1,FILE_BYTES,{0}}};
#define FILE_SINGLE 1
#endif
static u32 target_bytes(u32 flags){
 for(u32 i=0;i<FILE_VARIANT_COUNT;i++)if(FILE_VARIANTS[i].flags==flags)return FILE_VARIANTS[i].bytes;
 return 0;
}
static int verify(long fd){
 long end=sc(62,fd,0,2,0);if(end<0||end>FILE_BYTES)return 0;
 u32 bytes=(u32)end;int candidate=0;
 for(u32 i=0;i<FILE_VARIANT_COUNT;i++)if(bytes==FILE_VARIANTS[i].bytes)candidate=1;
 if(!candidate)return 0;SHA256 h;sha_init(&h);
 for(u32 at=0;at<bytes;){u32 n=bytes-at;if(n>CHUNK)n=CHUNK;
  if(!io(67,fd,buffer,n,at))return 0;sha_add(&h,buffer,n);at+=n;}
 u8 tail,digest[32];if(sc(67,fd,(long)&tail,1,bytes)!=0)return 0;
 sha_end(&h,digest);
#ifdef FILE_SINGLE
 return same(digest,FILE_SHA,32)?1:0;
#else
 for(u32 i=0;i<FILE_VARIANT_COUNT;i++)if(bytes==FILE_VARIANTS[i].bytes&&same(digest,FILE_VARIANTS[i].digest,32))return FILE_VARIANTS[i].flags;
 return 0;
#endif
}
static const char *const owned[]={live,fresh,closed};
static u64 get64_le(const u8 *p){u64 v=0;for(u32 i=0;i<8;i++)v|=(u64)p[i]<<(8*i);return v;}
static void put64_le(u8 *p,u64 v){for(u32 i=0;i<8;i++)p[i]=(u8)(v>>(8*i));}
static int verify_gen(long fd){
 if(sc(62,fd,0,2,0)!=GEN_BYTES)return 0;
 if(!io(67,fd,buffer,GEN_BYTES,0))return 0;
 u8 tail;if(sc(67,fd,(long)&tail,1,GEN_BYTES)!=0)return 0;
 u32 valid_slots=0;
 for(u32 s=0;s<GEN_SLOTS;s++){
  const u8 *slot=buffer+s*GEN_STRIDE;
  for(u32 i=GEN_PAGE;i<GEN_STRIDE;i++)if(slot[i])return 0;
  u64 tag=get64_le(slot),idx=get64_le(slot+8),g=get64_le(slot+16);
  if(tag==GEN_TAG&&idx==s&&g>=1&&g<(1ULL<<62)){
   int ok=1;
   for(u32 i=16;i<GEN_PAGE;i+=16){
    if(get64_le(slot+i)!=g||get64_le(slot+i+8)!=~g){ok=0;break;}
   }
   if(ok){valid_slots++;continue;}
  }
  if(tag!=0&&tag!=GEN_TAG)return 0;
 }
 return valid_slots>=1;
}
static void build_initial_gen(void){
 for(u32 i=0;i<GEN_BYTES;i++)buffer[i]=0;
 u64 g=7;
 for(u32 s=0;s<GEN_SLOTS;s++){
  u8 *slot=buffer+s*GEN_STRIDE;
  put64_le(slot,GEN_TAG);put64_le(slot+8,s);
  for(u32 i=16;i<GEN_PAGE;i+=16){put64_le(slot+i,g);put64_le(slot+i+8,~g);}
 }
}
static u32 audit(u32 *mask){
 *mask=0;
 for(u32 i=0;i<3;i++){
  long fd=open_file(owned[i],0);if(fd==-2)continue;if(fd<0)return 3;
  int ok=verify(fd);long rc=sc(57,fd,0,0,0);
  if(rc)return 9;if(!ok)return 1;*mask|=1u<<i;
 }return 0;
}
static void finish(u32 status,u32 bytes,u32 detail){
 output[0]='A';output[1]='6';output[2]='7';output[3]='F';put32(4,1);
 for(u32 i=0;i<16;i++)output[8+i]=input[8+i];
 put32(24,status);put32(28,bytes);put32(32,detail);put32(36,0);put32(40,0);
 long fd=sc(56,-100,(long)exchange,0x241,0600);
 if(fd>=0){if(io(64,fd,output,44+bytes,0))sync(fd);sc(57,fd,0,0,0);}
}
__attribute__((constructor))static void run(void){
 u32 status=0,size=0,detail=0;long fd=sc(56,-100,(long)exchange,0,0);u8 tail;
 if(fd<0)return;
 int valid=io(63,fd,input,HEADER,0);u32 op=get32(56),off=get32(60),n=get32(64),flags=get32(68);
 if(!flags)flags=1;u32 limit=target_bytes(flags);
 if(!valid||!same(input,(const u8*)"A67F",4)||get32(4)!=1||!same(input+24,PROFILE_SHA,32)||
    !limit||op>8||off>FILE_BYTES||n>CHUNK||n>FILE_BYTES-off||
    (op==2&&(off>limit||n>limit-off))||
    (op!=0&&op!=2&&(off||n))|| (op==2&&!n))valid=0;
 if(valid&&op==2)valid=io(63,fd,input+HEADER,n,0);
 if(valid&&sc(63,fd,(long)&tail,1,0)!=0)valid=0;
 if(sc(57,fd,0,0,0))valid=0;
 if(!valid){finish(2,0,0);return;}
 fd=-1;
 if(op==0){
  fd=open_file(live,0);
  if(fd==-2){finish(0,0,0);return;}
  if(fd<0){status=3;goto done;}
  int actual=verify(fd);if(!actual){status=1;goto done;}
  detail=1;
  if(off>target_bytes(actual)||n>target_bytes(actual)-off){status=2;goto done;}
#ifndef FILE_SINGLE
  detail|=(u32)actual<<8;
#endif
  if(n&&!io(67,fd,output+44,n,off)){status=4;goto done;}size=n;
 }else if(op==1){
  long old=open_file(live,0);
  if(old>=0){int ok=verify(old);long rc=sc(57,old,0,0,0);if(!ok||rc){status=1;goto done;}}
  else if(old!=-2){status=3;goto done;}
  fd=sc(56,-100,(long)fresh,0x880c1,0600); /* nofollow|cloexec|create|excl|WRONLY */
  if(fd<0){status=3;goto done;}if(!sync(fd))status=6;
 }else if(op==2){
  fd=open_file(fresh,1);if(fd<0){status=3;goto done;}
  if(sc(62,fd,0,2,0)!=off){status=1;goto done;}
  if(!io(68,fd,input+HEADER,n,off)){status=5;goto done;}
  if(!sync(fd)){status=6;goto done;}
  if(sc(57,fd,0,0,0)){fd=-1;status=9;goto done;}fd=open_file(fresh,0);
  if(fd<0||!io(67,fd,buffer,n,off)||!same(buffer,input+HEADER,n))status=7;
 }else if(op==7){
  /* Ensure /setting/fl23gen exists and is valid without rewinding existing generation. */
  fd=open_file(gen_path,0);
  if(fd>=0){
   int ok=verify_gen(fd);
   if(!ok){status=1;goto done;}
   detail=1;
  }else if(fd==-2){
   fd=sc(56,-100,(long)gen_path,0x880c1,0600);
   if(fd<0){status=3;goto done;}
   build_initial_gen();
   if(!io(68,fd,buffer,GEN_BYTES,0)){status=5;goto done;}
   if(!sync(fd)){status=6;goto done;}
   if(sc(57,fd,0,0,0)){fd=-1;status=9;goto done;}fd=-1;
   fd=sc(56,-100,(long)"/setting",0x84000,0);
   if(fd<0||!sync(fd)){status=6;goto done;}
   if(sc(57,fd,0,0,0)){fd=-1;status=9;goto done;}fd=-1;
   fd=open_file(gen_path,0);
   if(fd<0||!verify_gen(fd)){status=7;goto done;}
   detail=3;
  }else{
   status=3;goto done;
  }
 }else if(op==8){
  /* Verify /setting/fl23gen is a valid FL23GEN1 journal before unlinking. */
  fd=open_file(gen_path,0);
  if(fd==-2){detail=0;goto done;}
  if(fd<0){status=3;goto done;}
  if(!verify_gen(fd)){status=1;goto done;}
  if(sc(57,fd,0,0,0)){fd=-1;status=9;goto done;}fd=-1;
  if(sc(35,-100,(long)gen_path,0,0)){status=5;goto done;}
  fd=sc(56,-100,(long)"/setting",0x84000,0);
  if(fd<0||!sync(fd)){status=6;goto done;}
  if(sc(57,fd,0,0,0)){fd=-1;status=9;goto done;}fd=-1;
  long check=open_file(gen_path,0);
  if(check!=-2){if(check>=0)sc(57,check,0,0,0);status=7;goto done;}
  detail=0;
 }else if(op>=5){
  /* Audit every fixed path before the first unlink. Unknown content remains. */
  status=audit(&detail);if(status||op==5)goto done;
  for(u32 i=0;i<3;i++)if(detail&(1u<<i)){
   fd=open_file(owned[i],0);if(fd<0){status=3;goto done;}
   if(!verify(fd)){status=1;goto done;}
   if(sc(57,fd,0,0,0)){fd=-1;status=9;goto done;}fd=-1;
   if(sc(35,-100,(long)owned[i],0,0)){status=5;goto done;}
  }
  fd=sc(56,-100,(long)"/setting",0x84000,0);
  if(fd<0||!sync(fd)){status=6;goto done;}
  status=audit(&detail);if(!status&&detail)status=7;
 }else{
  const char *source=op==3?fresh:live,*dest=op==3?live:closed;
  fd=open_file(source,0);if(fd<0){status=3;goto done;}
  int actual=verify(fd);if(!actual||(op==3&&(u32)actual!=flags)){status=1;goto done;}
  if(sc(57,fd,0,0,0)){fd=-1;status=9;goto done;}fd=-1;
  if(op==3){
   long old=open_file(live,0);
   if(old>=0){int ok=verify(old);long rc=sc(57,old,0,0,0);if(!ok||rc){status=1;goto done;}}
   else if(old!=-2){status=3;goto done;}
  }else{
   long old=open_file(closed,0);
   if(old>=0){int ok=verify(old);long rc=sc(57,old,0,0,0);if(!ok||rc){status=1;goto done;}}
   else if(old!=-2){status=3;goto done;}
  }
  if(sc(38,-100,(long)source,-100,(long)dest)){status=5;goto done;}
  fd=sc(56,-100,(long)"/setting",0x84000,0);
  if(fd<0||!sync(fd)){status=6;goto done;}
 }
done:
 if(fd>=0&&sc(57,fd,0,0,0))status=9;
 finish(status,status?0:size,detail);
}
