/* Fixed language/custom-key observer. No setter or device writes. */
#include "choice-state-profile.h"
static void finish(u32 status);
static u8 second[DATA_SIZE],guard[64],digest[32];
static long read_maps(void) {
 long fd=sc(56,-100,(long)"/proc/self/maps",0x80000,0,0,0);if(fd<0)return -1;
 u32 used=0;long rc=-1;
 for(u32 i=0;i<1024&&used<sizeof(maps);i++) {
  long n=sc(63,fd,(long)(maps+used),sizeof(maps)-used,0,0,0);
  if(n==-4)continue;if(n<0||(u64)n>sizeof(maps)-used)break;
  if(!n){rc=used;break;}used+=n;
 }
 return sc(57,fd,0,0,0,0,0)?-1:rc;
}
__attribute__((constructor)) static void run(void) {
 long fd=sc(56,-100,(long)exchange,0,0,0,0);if(fd<0)return;
 u8 tail;int ok=io(63,fd,request,40,0);
 long extra=sc(63,fd,(long)&tail,1,0,0,0),closed=sc(57,fd,0,0,0,0,0);
 if(!ok||extra||closed||!same(request,(const u8*)"A67P",4)||get32(request+4)!=1||
    get32(request+24)!=77||get32(request+28)||get32(request+32)||get32(request+36)!=DATA_SIZE){finish(2);return;}
 words[0]=1;words[1]=sc(172,0,0,0,0,0,0);words[2]=sc(178,0,0,0,0,0,0);
 long n=read_maps();u64 bias=0,hint=0;
 if(n<=0||!locate(n,&bias,&hint)||bias>=0x8000000000ULL-0x15000000ULL){finish(3);return;}
 words[3]=bias;
 fd=sc(56,-100,(long)"/proc/self/mem",0x80000,0,0,0);if(fd<0){finish(4);return;}
 u32 status=0;
 for(u32 pass=0;pass<2;pass++) {
  for(u32 i=0;i<CHOICE_GUARDS;i++) {
   if(!io(67,fd,guard,choice_guards[i].size,bias+choice_guards[i].address)){status=4;goto done;}
   SHA256 s;sha_init(&s);sha_add(&s,guard,choice_guards[i].size);sha_end(&s,digest);
   if(!same(digest,choice_guards[i].digest,32)){status=5;goto done;}
  }
  for(u32 i=0;i<CHOICE_FIELDS;i++) {
   u8 *row=(pass?second:result+44+256)+i*16;
   put32(row,choice_fields[i].id);put32(row+4,4);
   if(!io(67,fd,row+8,8,bias+choice_fields[i].address)){status=4;goto done;}
  }
  words[4]++;
 }
 if(!same(second,result+44+256,CHOICE_FIELDS*16)){status=6;goto done;}
 words[5]=CHOICE_FIELDS;words[6]=CHOICE_GUARDS;
done:
 if(sc(57,fd,0,0,0,0,0)){words[7]=1;status=7;}
 finish(status);
}
