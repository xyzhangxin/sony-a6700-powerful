#define CSND_AUTOLOAD_DIAG_OFFSET 1664
#define CSND_STARTUP_WORDS 47
#include "boot-abi.h"
#include "loader.c"
#include "host-probe-profile.h"
static long sc(long n,long a,long b,long c,long d,long e,long f){return a1_sc(n,a,b,c,d,e,f);}
static u8 request[40];
static u32 get32(const u8 *p){return a1_u32(p);}
static void put32(u8 *p,u32 n){for(u32 i=0;i<4;i++)p[i]=n>>(8*i);}
static int same(const u8 *a,const u8 *b,u64 n){for(u64 i=0;i<n;i++)if(a[i]!=b[i])return 0;return 1;}

#define sc csnd_peek_syscall
#define memset csnd_private_memset
/* Read-only forward planner. No constructor, attach, detach, POKE or commit.
 * The loader must prove seed is a fresh, identity-checked unpublished module.
 * Retained module data pointers are permitted: this does not retire/free it.
 * Ready only describes this lease and is NOT authorization to publish later.
 */
/* Pure fixed-recipe RAM planner. No constructor, writer, attach, or detach.
 * The caller must verify module identity and own the complete stopped cohort
 * while reading and committing. A ready plan is not a lease by itself.
 */
#include <stdint.h>
#include <stddef.h>

typedef struct { uint32_t offset, before, after; } CsndUiFixup;
typedef struct {
    uint64_t rva;
    uint32_t bytes, fixups;
    const uint8_t *before, *after;
    const CsndUiFixup *pointers;
} CsndUiSpan;
#define CSND_UI_MODULE_BYTES 1118208ULL
static const uint8_t span_0_before[]={224,3,20,170,77,255,255,151};
static const uint8_t span_0_after[]={224,3,20,170,71,220,121,148};
static const CsndUiFixup span_0_pointers[]={{0,0,0}};
static const uint8_t span_1_before[]={132,32,0,145,128,4,64,249};
static const uint8_t span_1_after[]={18,161,82,20,128,4,64,249};
static const CsndUiFixup span_1_pointers[]={{0,0,0}};
static const uint8_t span_2_before[]={253,3,0,145,243,83,1,169};
static const uint8_t span_2_after[]={237,160,82,20,243,83,1,169};
static const CsndUiFixup span_2_pointers[]={{0,0,0}};
static const uint8_t span_3_before[]={192,3,95,214,253,123,189,169};
static const uint8_t span_3_after[]={192,3,95,214,123,145,82,20};
static const CsndUiFixup span_3_pointers[]={{0,0,0}};
static const uint8_t span_4_before[]={253,123,188,169,253,3,0,145};
static const uint8_t span_4_after[]={117,145,82,20,253,3,0,145};
static const CsndUiFixup span_4_pointers[]={{0,0,0}};
static const uint8_t span_5_before[]={64,0,63,214,115,122,64,249};
static const uint8_t span_5_after[]={64,0,63,214,62,145,82,20};
static const CsndUiFixup span_5_pointers[]={{0,0,0}};
static const uint8_t span_6_before[]={148,122,64,249,160,206,31,184};
static const uint8_t span_6_after[]={7,145,82,20,160,206,31,184};
static const CsndUiFixup span_6_pointers[]={{0,0,0}};
static const uint8_t span_7_before[]={149,238,1,148,166,147,64,185};
static const uint8_t span_7_after[]={24,169,13,148,166,147,64,185};
static const CsndUiFixup span_7_pointers[]={{0,0,0}};
static const uint8_t span_8_before[]={140,46,227,151,244,255,255,23};
static const uint8_t span_8_after[]={208,164,13,148,244,255,255,23};
static const CsndUiFixup span_8_pointers[]={{0,0,0}};
static const uint8_t span_9_before[]={52,234,4,2,255,255,255,255,255,255,255,255,53,234,4,2,255,255,255,255,32,8,0,0,197,1,0,0,197,1,0,0,167,2,0,0,43,4,0,0,1,1,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,11,0,0,0,0,0,0,0,0,18,120,3,0,0,0,0,255,255,255,255,97,29,0,0,11,32,0,0,0,0,0,0,88,24,53,2,0,0,0,0,140,48,120,3,0,0,0,0,148,48,120,3,0,0,0,0,152,48,120,3,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,32,8,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0};
static const uint8_t span_9_after[]={52,234,4,2,255,255,255,255,255,255,255,255,53,234,4,2,255,255,255,255,32,8,0,0,197,1,0,0,197,1,0,0,167,2,0,0,43,4,0,0,1,1,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,11,0,0,0,0,0,0,0,0,18,120,3,0,0,0,0,255,255,255,255,97,29,0,0,11,32,0,0,0,0,0,0,88,24,53,2,0,0,0,0,8,142,0,0,0,0,0,0,228,142,0,0,0,0,0,0,184,143,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,32,8,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0};
static const CsndUiFixup span_9_pointers[]={{72,1,1},{96,1,1},{104,1,2},{112,1,2},{120,1,2}};
static const uint8_t span_10_before[]={216,35,0,0,74,143,0,2,255,255,255,255,255,255,255,255,255,255,255,255,43,4,0,0,1,1,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,131,49,0,2,132,49,0,2,255,255,255,255,255,255,255,255,88,24,53,2,0,0,0,0,0,0,0,0,154,6,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,156,48,120,3,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,217,35,0,0,75,143,0,2,255,255,255,255,255,255,255,255,255,255,255,255,43,4,0,0,1,1,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,28,49,0,2,29,49,0,2,255,255,255,255,255,255,255,255,88,24,53,2,0,0,0,0,1,0,0,0,154,6,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,156,48,120,3,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,218,35,0,0,75,143,0,2,255,255,255,255,255,255,255,255,255,255,255,255,43,4,0,0,1,1,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,28,49,0,2,29,49,0,2,255,255,255,255,255,255,255,255,88,24,53,2,0,0,0,0,2,0,0,0,154,6,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,156,48,120,3,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,219,35,0,0,75,143,0,2,255,255,255,255,255,255,255,255,255,255,255,255,43,4,0,0,1,1,0,0,0,0,0,0};
static const uint8_t span_10_after[]={216,35,0,0,74,143,0,2,255,255,255,255,255,255,255,255,255,255,255,255,43,4,0,0,1,1,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,131,49,0,2,132,49,0,2,255,255,255,255,255,255,255,255,88,24,53,2,0,0,0,0,0,0,0,0,154,6,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,152,144,0,0,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,217,35,0,0,75,143,0,2,255,255,255,255,255,255,255,255,255,255,255,255,43,4,0,0,1,1,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,28,49,0,2,29,49,0,2,255,255,255,255,255,255,255,255,88,24,53,2,0,0,0,0,1,0,0,0,154,6,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,208,156,0,0,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,218,35,0,0,75,143,0,2,255,255,255,255,255,255,255,255,255,255,255,255,43,4,0,0,1,1,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,28,49,0,2,29,49,0,2,255,255,255,255,255,255,255,255,88,24,53,2,0,0,0,0,2,0,0,0,154,6,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,168,157,0,0,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,219,35,0,0,75,143,0,2,255,255,255,255,255,255,255,255,255,255,255,255,43,4,0,0,1,1,0,0,0,0,0,0};
static const CsndUiFixup span_10_pointers[]={{64,1,1},{128,1,2},{224,1,1},{288,1,2},{384,1,1},{448,1,2}};
static const uint8_t span_11_before[]={0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,28,49,0,2,29,49,0,2,255,255,255,255,255,255,255,255,88,24,53,2,0,0,0,0,3,0,0,0,154,6,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,156,48,120,3,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,220,35,0,0,75,143,0,2,255,255,255,255,255,255,255,255,255,255,255,255,43,4,0,0,1,1,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,28,49,0,2,29,49,0,2,255,255,255,255,255,255,255,255,88,24,53,2,0,0,0,0,4,0,0,0,154,6,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,156,48,120,3,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,221,35,0,0,75,143,0,2,255,255,255,255,255,255,255,255,255,255,255,255,43,4,0,0,1,1,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,28,49,0,2,29,49,0,2,255,255,255,255,255,255,255,255,88,24,53,2,0,0,0,0,5,0,0,0,154,6,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,156,48,120,3,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,222,35,0,0,75,143,0,2,255,255,255,255,255,255,255,255,255,255,255,255,43,4,0,0,1,1,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,28,49,0,2,29,49,0,2,255,255,255,255,255,255,255,255};
static const uint8_t span_11_after[]={0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,28,49,0,2,29,49,0,2,255,255,255,255,255,255,255,255,88,24,53,2,0,0,0,0,3,0,0,0,154,6,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,128,158,0,0,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,220,35,0,0,75,143,0,2,255,255,255,255,255,255,255,255,255,255,255,255,43,4,0,0,1,1,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,28,49,0,2,29,49,0,2,255,255,255,255,255,255,255,255,88,24,53,2,0,0,0,0,4,0,0,0,154,6,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,88,159,0,0,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,221,35,0,0,75,143,0,2,255,255,255,255,255,255,255,255,255,255,255,255,43,4,0,0,1,1,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,28,49,0,2,29,49,0,2,255,255,255,255,255,255,255,255,88,24,53,2,0,0,0,0,5,0,0,0,154,6,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,48,160,0,0,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,222,35,0,0,75,143,0,2,255,255,255,255,255,255,255,255,255,255,255,255,43,4,0,0,1,1,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,28,49,0,2,29,49,0,2,255,255,255,255,255,255,255,255};
static const CsndUiFixup span_11_pointers[]={{32,1,1},{96,1,2},{192,1,1},{256,1,2},{352,1,1},{416,1,2}};
static const uint8_t span_12_before[]={88,24,53,2,0,0,0,0,6,0,0,0,154,6,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,156,48,120,3,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,223,35,0,0,75,143,0,2,255,255,255,255,255,255,255,255,255,255,255,255,43,4,0,0,1,1,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,28,49,0,2,29,49,0,2,255,255,255,255,255,255,255,255,88,24,53,2,0,0,0,0,7,0,0,0,154,6,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,156,48,120,3,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,224,35,0,0,75,143,0,2,255,255,255,255,255,255,255,255,255,255,255,255,43,4,0,0,1,1,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,28,49,0,2,29,49,0,2,255,255,255,255,255,255,255,255,88,24,53,2,0,0,0,0,8,0,0,0,154,6,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,156,48,120,3,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,225,35,0,0,75,143,0,2,255,255,255,255,255,255,255,255,255,255,255,255,43,4,0,0,1,1,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,28,49,0,2,29,49,0,2,255,255,255,255,255,255,255,255,88,24,53,2,0,0,0,0,9,0,0,0,154,6,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0};
static const uint8_t span_12_after[]={88,24,53,2,0,0,0,0,6,0,0,0,154,6,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,8,161,0,0,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,223,35,0,0,75,143,0,2,255,255,255,255,255,255,255,255,255,255,255,255,43,4,0,0,1,1,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,28,49,0,2,29,49,0,2,255,255,255,255,255,255,255,255,88,24,53,2,0,0,0,0,7,0,0,0,154,6,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,224,161,0,0,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,224,35,0,0,75,143,0,2,255,255,255,255,255,255,255,255,255,255,255,255,43,4,0,0,1,1,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,28,49,0,2,29,49,0,2,255,255,255,255,255,255,255,255,88,24,53,2,0,0,0,0,8,0,0,0,154,6,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,184,162,0,0,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,225,35,0,0,75,143,0,2,255,255,255,255,255,255,255,255,255,255,255,255,43,4,0,0,1,1,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,28,49,0,2,29,49,0,2,255,255,255,255,255,255,255,255,88,24,53,2,0,0,0,0,9,0,0,0,154,6,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0};
static const CsndUiFixup span_12_pointers[]={{0,1,1},{64,1,2},{160,1,1},{224,1,2},{320,1,1},{384,1,2},{480,1,1}};
static const uint8_t span_13_before[]={0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,156,48,120,3,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,226,35,0,0,75,143,0,2,255,255,255,255,255,255,255,255,255,255,255,255,43,4,0,0,1,1,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,28,49,0,2,29,49,0,2,255,255,255,255,255,255,255,255,88,24,53,2,0,0,0,0,10,0,0,0,154,6,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,156,48,120,3,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0};
static const uint8_t span_13_after[]={0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,144,163,0,0,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,226,35,0,0,75,143,0,2,255,255,255,255,255,255,255,255,255,255,255,255,43,4,0,0,1,1,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,28,49,0,2,29,49,0,2,255,255,255,255,255,255,255,255,88,24,53,2,0,0,0,0,10,0,0,0,154,6,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,104,164,0,0,0,0,0,0,0,0,0,0,0,0,0,0,68,41,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0};
static const CsndUiFixup span_13_pointers[]={{32,1,2},{128,1,1},{192,1,2}};
static const uint8_t span_14_before[]={240,122,132,82,63,0,16,107,129,0,0,84,224,255,255,208,0,0,0,145,192,3,95,214,253,123,189,169,127,110,173,23,16,123,132,82,48,0,16,75,31,6,0,113,200,0,0,84,224,255,255,208,0,0,8,145,17,20,128,210,0,2,17,155,192,3,95,214,35,182,0,208,227,94,173,23,16,123,132,82,48,0,16,75,31,6,0,113,104,0,0,84,224,122,132,82,192,3,95,214,253,123,180,169,10,95,173,23,16,123,132,82,48,0,16,75,31,6,0,113,104,0,0,84,224,3,16,42,192,3,95,214,253,123,188,169,133,110,173,23,0,0,128,82,192,3,95,214,192,3,95,214,192,3,95,214,32,0,128,82,192,3,95,214,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0};
static const uint8_t span_14_after[]={240,122,132,82,63,0,16,107,129,0,0,84,224,255,255,208,0,0,0,145,192,3,95,214,253,123,189,169,127,110,173,23,16,123,132,82,48,0,16,75,31,42,0,113,200,0,0,84,224,255,255,208,0,0,8,145,17,20,128,210,0,2,17,155,192,3,95,214,132,32,0,145,229,94,173,23,16,123,132,82,48,0,16,75,31,42,0,113,104,4,0,84,253,123,204,168,224,122,132,82,192,3,95,214,31,32,3,213,16,123,132,82,48,0,16,75,31,42,0,113,104,0,0,84,224,3,16,42,192,3,95,214,253,123,188,169,133,110,173,23,0,0,128,82,192,3,95,214,192,3,95,214,192,3,95,214,32,0,128,82,192,3,95,214,240,122,132,82,31,0,16,107,129,0,0,84,226,255,255,208,66,0,0,145,199,110,173,23,115,122,64,249,188,110,173,23,240,122,132,82,31,0,16,107,129,0,0,84,224,255,255,208,0,0,0,145,254,110,173,23,148,122,64,249,243,110,173,23,63,0,2,107,253,3,0,145,236,94,173,23,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0};
static const CsndUiFixup span_14_pointers[]={{0,0,0}};
static const uint8_t span_15_before[]={0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0};
static const uint8_t span_15_after[]={80,0,0,88,0,2,31,214,108,145,0,0,0,0,0,0};
static const CsndUiFixup span_15_pointers[]={{8,0,2}};
static const uint8_t span_16_before[]={0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0};
static const uint8_t span_16_after[]={80,0,0,88,0,2,31,214,24,140,0,0,0,0,0,0};
static const CsndUiFixup span_16_pointers[]={{8,0,2}};
static const uint8_t span_17_before[]={0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0};
static const uint8_t span_17_after[]={80,0,0,88,0,2,31,214,128,141,0,0,0,0,0,0};
static const CsndUiFixup span_17_pointers[]={{8,0,2}};
static const CsndUiSpan csnd_ui_spans[]={
{26266848ULL,8,0,span_0_before,span_0_after,span_0_pointers},
{36547544ULL,8,0,span_1_before,span_1_after,span_1_pointers},
{36547736ULL,8,0,span_2_before,span_2_after,span_2_pointers},
{36563472ULL,8,0,span_3_before,span_3_after,span_3_pointers},
{36563608ULL,8,0,span_4_before,span_4_after,span_4_pointers},
{36563880ULL,8,0,span_5_before,span_5_after,span_5_pointers},
{36564136ULL,8,0,span_6_before,span_6_after,span_6_pointers},
{54630832ULL,8,0,span_7_before,span_7_after,span_7_pointers},
{54635232ULL,8,0,span_8_before,span_8_after,span_8_pointers},
{58200064ULL,512,5,span_9_before,span_9_after,span_9_pointers},
{58200576ULL,512,6,span_10_before,span_10_after,span_10_pointers},
{58201088ULL,512,6,span_11_before,span_11_after,span_11_pointers},
{58201600ULL,512,7,span_12_before,span_12_after,span_12_pointers},
{58202112ULL,512,3,span_13_before,span_13_after,span_13_pointers},
{58208256ULL,512,0,span_14_before,span_14_after,span_14_pointers},
{58211840ULL,16,1,span_15_before,span_15_after,span_15_pointers},
{58211856ULL,16,1,span_16_before,span_16_after,span_16_pointers},
{58211872ULL,16,1,span_17_before,span_17_after,span_17_pointers},
};


typedef struct { uint64_t address, before, after; } CsndUiWord;
typedef struct {
    uint64_t version, count, ready;
    int64_t error;
    CsndUiWord words[64];
} CsndUiPlan;
typedef long (*CsndUiRead)(void *, uint64_t, uint8_t *, uint32_t);

static uint64_t get64(const uint8_t *p) {
    uint64_t value=0;
    for (unsigned i=0;i<8;i++) value|=(uint64_t)p[i]<<(8*i);
    return value;
}
static void put64(uint8_t *p,uint64_t value) {
    for (unsigned i=0;i<8;i++) p[i]=(uint8_t)(value>>(8*i));
}

long csnd_build_runtime_words(uint64_t app, uint64_t module, uint32_t reverse,
                             CsndUiRead read, void *context, CsndUiPlan *plan) {
    if (!plan) return -22;
    plan->version=1;plan->count=0;plan->ready=0;plan->error=-22;
    if (!read || reverse>1 || !app || (app&4095) || !module || (module&4095) ||
        app>=UINT64_C(0x8000000000)-0x15000000 ||
        module>=UINT64_C(0x8000000000)-CSND_UI_MODULE_BYTES ||
        (app<module+CSND_UI_MODULE_BYTES && module<app+0x15000000)) return -22;
    uint64_t bases[3]={0,app,module};
    for (unsigned index=0;index<sizeof(csnd_ui_spans)/sizeof(csnd_ui_spans[0]);index++) {
        const CsndUiSpan *span=&csnd_ui_spans[index];
        uint8_t old[512],next[512],observed[512];
        if (!span->bytes || span->bytes>sizeof(old) || (span->bytes&7) || (span->rva&7)) return -22;
        for (unsigned i=0;i<span->bytes;i++) {
            old[i]=(reverse?span->after:span->before)[i];
            next[i]=(reverse?span->before:span->after)[i];
        }
        for (unsigned i=0;i<span->fixups;i++) {
            const CsndUiFixup *p=&span->pointers[i];
            if ((p->offset&7) || p->offset>span->bytes-8 || p->before>2 || p->after>2) return -22;
            put64(old+p->offset,get64(old+p->offset)+bases[reverse?p->after:p->before]);
            put64(next+p->offset,get64(next+p->offset)+bases[reverse?p->before:p->after]);
        }
        long status=read(context,app+span->rva,observed,span->bytes);
        if (status) {plan->error=status;return status;}
        for (unsigned i=0;i<span->bytes;i++) if (old[i]!=observed[i]) {plan->error=-116;return -116;}
        for (unsigned i=0;i<span->bytes;i+=8) {
            uint64_t before=get64(old+i),after=get64(next+i),address=app+span->rva+i;
            if (before==after) continue;
            if (plan->count==64 || (plan->count && plan->words[plan->count-1].address>=address)) return -22;
            plan->words[plan->count++]=(CsndUiWord){address,before,after};
        }
    }
    if (!plan->count) return -22;
    plan->error=0;plan->ready=1;return 0;
}

/* enclosing loader uses its existing u64 */
typedef unsigned int u32;
typedef unsigned char u8;
static int bytes_equal(const u8 *a,const u8 *b,u32 n) {
    for(u32 i=0;i<n;i++)if(a[i]!=b[i])return 0;return 1;
}
static u64 get_value(const u8 *p){return get64(p);}
static void *memset(void *p,int value,unsigned long n) {
    volatile u8 *out=p;for(unsigned long i=0;i<n;i++)out[i]=(u8)value;return p;
}
static const struct {u64 start,length;} scope_rows[]={
    {0x22dabd0,0x28c},
    {0x22dea10,0x124},
    {0x22c0000,0x10000},
    {0x3783e10,0x10},
    {0x34199b0,0x8},
    {0x341aae0,0x8},
    {0x3783e20,0x10},
    {0x190cce0,0x14},
    {0x22deb64,0x22dec30-0x22deb64},
    {0x22dec60,0x22ded24-0x22dec60},
    {0x26d1584,0x26d20b0-0x26d1584},
    {0x3783000,0x200},{0x3783e00,16}
};
static const struct {u64 rva,length;} protected_aliases[]={
    {0x3781000,0xa00},{0x3783000,0x200},{0x3783e00,48}
};
static int active_code(u64 address,u64 bias,int is_return) {
    for(u32 delta=0;delta<=(is_return?4u:0u);delta+=4) {
        if(address<delta)continue;u64 at=address-delta;
        for(u32 j=0;j<sizeof(scope_rows)/sizeof(scope_rows[0]);j++)
            if(bias+scope_rows[j].start<=at&&at<bias+scope_rows[j].start+scope_rows[j].length)return 1;
    }
    return 0;
}
/* Generated from pinned existing source. Includes its owner ABI, map parser,
 * full stopped-cohort validator, deadline and PTRACE syscall primitive only. */
static u64 runtime_deadline;
void fl23_set_runtime_deadline(u64 deadline){runtime_deadline=deadline;}
static u64 runtime_now(void) {
    u64 time[2]={0,0};
    register long x0 __asm__("x0")=1;
    register long x1 __asm__("x1")=(long)time;
    register long x8 __asm__("x8")=113;
    __asm__ volatile("svc 0":"+r"(x0):"r"(x1),"r"(x8):"memory","cc");
    if(x0||time[1]>=1000000000UL||time[0]>0xffffffffUL)return 0;
    return time[0]*1000000000UL+time[1];
}
static int runtime_expired(void) {
    if(!runtime_deadline)return 0;
    u64 now=runtime_now();return !now||now>=runtime_deadline;
}
struct cohort_owner {
    const u8 *shared;u64 bytes,pid,tid,bias,seed,rule_page,stage;u8 nonce[16];u64 prepared;
};
#define COHORT_MAPS 256u
#define COHORT_IDS 131328u
#define COHORT_SECOND 133376u
#define COHORT_THIRD 135424u
#define COHORT_ROWS 137472u
#define COHORT_SIZE 923904u
static int parse_hex(const u8 **at,const u8 *end,u64 *value) {
    *value=0;u32 count=0;
    while(*at<end) {
        u8 c=**at;u32 digit=c>='0'&&c<='9'?c-'0':c>='a'&&c<='f'?c-'a'+10:16;
        if(digit==16)break;if(++count>16)return 0;
        *value=(*value<<4)|digit;(*at)++;
    }
    return count!=0;
}
#include "custom_sound_pb_mapping.h"
static int cohort_mapping(u64 address,u64 bytes,u32 permission,u64 app_bias) {
    if(!bytes||address>=0x8000000000UL-bytes)return 0;
    u64 low=0,high=cohort_map_count;
    while(low<high) {
        u64 mid=low+(high-low)/2;const struct map_region *m=cohort_maps+mid;
        if(address<m->start)high=mid;
        else if(address>=m->end)low=mid+1;
        else return address+bytes<=m->end&&(m->permission&permission)==permission&&(!app_bias||(m->is_app&&m->start==app_bias));
    }
    return 0;
}
static long sc(long request,long pid,long address,long data) {
    register long x0 __asm__("x0")=request;
    register long x1 __asm__("x1")=pid;
    register long x2 __asm__("x2")=address;
    register long x3 __asm__("x3")=data;
    register long x8 __asm__("x8")=117;
    __asm__ volatile("svc 0":"+r"(x0):"r"(x1),"r"(x2),"r"(x3),"r"(x8):"memory");
    return x0;
}

struct csnd_cohort_outcome {u64 version;long error;};
static long csnd_validate_shared_cohort(const struct cohort_owner *owner,CsndUiPlan *p,struct csnd_cohort_outcome *outcome) {
    memset(outcome,0,sizeof(*outcome));outcome->version=1;p->ready=0;
    if(!owner||!owner->shared||owner->bytes<COHORT_SIZE||owner->bytes>1048576||!owner->pid||!owner->tid||owner->stage>3){outcome->error=-22;return 1;}
    const u8 *snapshot=owner->shared;const u64 *h=(const void*)snapshot;u64 count=h[4];
    register long self __asm__("x0");register long nr __asm__("x8")=172;
    __asm__ volatile("svc 0":"=r"(self):"r"(nr):"memory","cc");
    if(h[0]!=0x0000000141333246UL||h[1]!=owner->pid||h[2]!=owner->tid||h[3]!=(u64)self||h[3]==h[1]||!count||count>512||
       !h[5]||h[5]>131072||h[6]!=count||h[7]!=count||h[8]!=count||h[9]!=count||h[10]!=count||h[11]||h[12]!=1||h[13]!=1||h[14]||
       !h[15]||h[15]>h[16]||h[16]>h[17]||h[18]||h[19]||h[20]||h[25]!=750000000UL||h[28]||h[29]||h[30]!=count||h[31]!=count||
       h[22]!=(h[21]|(1UL<<16))||!bytes_equal(snapshot+26*8,owner->nonce,16)){outcome->error=-116;return 1;}
    const u8 *maps=snapshot+COHORT_MAPS;
    if(!cache_cohort_maps_epoch(maps,h[5],h[15])||!cohort_bind_app_text(owner->bias)||!cohort_mapping(owner->bias,1,5,owner->bias)){outcome->error=-116;return 1;}
    u32 have_pid=0,have_tid=0;
    for(u32 i=0;i<count;i++) {
        const u8 *row=snapshot+COHORT_ROWS+i*1536;u32 tid=(u32)get_value(snapshot+COHORT_IDS+i*4);
        if(!tid||(i&&tid<=(u32)get_value(snapshot+COHORT_IDS+(i-1)*4))||(u32)get_value(snapshot+COHORT_SECOND+i*4)!=tid||(u32)get_value(snapshot+COHORT_THIRD+i*4)!=tid||tid==(u32)self){outcome->error=-116;return 1;}
        have_pid|=tid==owner->pid;have_tid|=tid==owner->tid;
        u32 frames=(u32)get_value(row+12);
        if((u32)get_value(row)!=tid||(u32)get_value(row+4)!=15||(u32)get_value(row+8)!=0x80057f||frames>32||
           get_value(row+16)||get_value(row+24)||get_value(row+32)!=tid||get_value(row+40)||get_value(row+48)!=(u64)-999||get_value(row+56)!=272||get_value(row+64)||get_value(row+1376)) {outcome->error=-116;return 1;}
        const u8 *regs=row+592;u64 sp=get_value(regs+31*8),pc=get_value(regs+32*8),lr=get_value(regs+30*8),fp=get_value(regs+29*8);
        if(!sp||(sp&15)||sp>=0x8000000000UL-131072||!pc||(pc&3)||get_value(regs+33*8)&15||active_code(pc,owner->bias,0)||active_code(lr,owner->bias,1)||!cohort_mapping(pc,4,4,0)){outcome->error=-16;return 1;}
        if(lr&&(!cohort_mapping(lr-4,4,4,0)||(lr&3))){outcome->error=-116;return 1;}
        for(u32 reg=0;reg<31;reg++) {
            u64 address=get_value(regs+reg*8);
            for(u32 j=0;j<sizeof(protected_aliases)/sizeof(protected_aliases[0]);j++)if(owner->bias+protected_aliases[j].rva<=address&&address<owner->bias+protected_aliases[j].rva+protected_aliases[j].length){outcome->error=-16;return 1;}
        }
        for(u32 frame=0;frame<frames;frame++) {
            const u8 *value=row+864+frame*16;u64 next=get_value(value),address=get_value(value+8);
            if(!fp||(fp&15)||fp<sp||fp>sp+131072-16||(next&&next<=fp)||active_code(address,owner->bias,1)||address&&(!cohort_mapping(address-4,4,4,0)||(address&3))){outcome->error=-16;return 1;}
            fp=next;
        }
        if(fp){outcome->error=-116;return 1;}
    }
    if(!have_pid||!have_tid){outcome->error=-116;return 1;}
    u64 observed=runtime_now();
    if(!observed||observed<h[17]||observed-h[15]>=750000000UL){outcome->error=-110;return 1;}
    fl23_set_runtime_deadline(h[15]+750000000UL);

return 0;
}

/* Bounds from the stopped process's complete maps, not a guessed SP window.
 * No memory access, syscalls or permission to skip incomplete frame chains.
 */
#ifndef FL23_STACK_BOUNDS_H
#define FL23_STACK_BOUNDS_H
#define FL23_STACK_MAP_LIMIT 131072U
#define FL23_STACK_MAX_BYTES 8388608ULL
#define FL23_STACK_USER_LIMIT 0x8000000000ULL
typedef unsigned long long fl23_sb_word;

static int fl23_sb_number(const unsigned char *s,unsigned int *at,unsigned int end,
                         unsigned int base,fl23_sb_word *out){
    fl23_sb_word value=0;unsigned int count=0;
    while(*at<end){
        unsigned int c=s[*at],digit=255;
        if(c>='0'&&c<='9')digit=c-'0';
        else if(c>='a'&&c<='f')digit=c-'a'+10;
        else if(c>='A'&&c<='F')digit=c-'A'+10;
        if(digit>=base)break;
        if(value>(~0ULL-digit)/base)return 0;
        value=value*base+digit;(*at)++;count++;
    }
    if(!count)return 0;*out=value;return 1;
}
static int fl23_sb_space(const unsigned char *s,unsigned int *at,unsigned int end){
    unsigned int before=*at;while(*at<end&&s[*at]==' ')(*at)++;
    return *at>before;
}
static int fl23_stack_bounds_many(const unsigned char *maps,unsigned int bytes,
                                 const fl23_sb_word *sp,unsigned int count,
                                 fl23_sb_word *lower,fl23_sb_word *upper){
    if(!maps||!sp||!lower||!upper||!bytes||bytes>FL23_STACK_MAP_LIMIT||!count||count>512)return 0;
    for(unsigned int i=0;i<count;i++){
        if(!sp[i]||(sp[i]&15)||sp[i]>FL23_STACK_USER_LIMIT-16)return 0;
        lower[i]=upper[i]=0;
    }
    unsigned int pos=0;fl23_sb_word previous=0;
    while(pos<bytes){
        unsigned int end=pos;
        while(end<bytes&&maps[end]!='\n'){if(!maps[end])return 0;end++;}
        if(end==bytes||end==pos)return 0;
        unsigned int at=pos;fl23_sb_word lo,hi,offset,major,minor,inode;
        if(!fl23_sb_number(maps,&at,end,16,&lo)||at>=end||maps[at++]!='-'||
           !fl23_sb_number(maps,&at,end,16,&hi)||lo>=hi||lo<previous||hi>FL23_STACK_USER_LIMIT||
           !fl23_sb_space(maps,&at,end)||end-at<4)return 0;
        previous=hi;const unsigned char *perm=maps+at;at+=4;
        if((perm[0]!='r'&&perm[0]!='-')||(perm[1]!='w'&&perm[1]!='-')||
           (perm[2]!='x'&&perm[2]!='-')||(perm[3]!='p'&&perm[3]!='s')||
           !fl23_sb_space(maps,&at,end)||!fl23_sb_number(maps,&at,end,16,&offset)||
           !fl23_sb_space(maps,&at,end)||!fl23_sb_number(maps,&at,end,16,&major)||
           at>=end||maps[at++]!=':'||!fl23_sb_number(maps,&at,end,16,&minor)||
           !fl23_sb_space(maps,&at,end)||!fl23_sb_number(maps,&at,end,10,&inode)||
           (at<end&&maps[at]!=' '))return 0;
        for(unsigned int i=0;i<count;i++)if(lo<=sp[i]&&sp[i]<=hi-16){
            if(perm[0]!='r'||perm[1]!='w'||perm[2]!='-'||perm[3]!='p'||
               offset||major||minor||inode||upper[i])return 0;
            lower[i]=lo;upper[i]=hi;
        }
        pos=end+1;
    }
    for(unsigned int i=0;i<count;i++)if(!upper[i])return 0;
    return 1;
}
static int fl23_stack_bounds(const unsigned char *maps,unsigned int bytes,fl23_sb_word sp,
                            fl23_sb_word *lower,fl23_sb_word *upper){
    return fl23_stack_bounds_many(maps,bytes,&sp,1,lower,upper);
}
static int fl23_stack_frame(fl23_sb_word sp,fl23_sb_word fp,fl23_sb_word lower,fl23_sb_word upper){
    return sp>=lower&&sp<upper&&upper>lower&&upper<=FL23_STACK_USER_LIMIT&&
           fp&&!(fp&15)&&fp>=sp&&fp-sp<=FL23_STACK_MAX_BYTES-16&&upper>=16&&fp<=upper-16;
}
#endif

static long cohort_read(void *context,uint64_t address,uint8_t *out,uint32_t size) {
    const struct cohort_owner *owner=context;
    if(!size||address>=0x8000000000UL-size||!cohort_mapping(address,size,1,0))return -116;
    for(u32 i=0;i<size;i+=8) {
        if(runtime_expired())return -110;
        u64 word=0;long rc=sc(2,owner->pid,address+i,(long)&word);
        if(rc)return rc;
        for(u32 j=0;j<8&&i+j<size;j++)out[i+j]=(u8)(word>>(j*8));
    }
    return 0;
}
long csnd_preflight_owned_cohort(const struct cohort_owner *owner,CsndUiPlan *plan) {
    if(!plan)return -22;
    plan->version=1;plan->ready=0;plan->count=0;plan->error=-22;
    runtime_deadline=0;
    if(!owner||owner->stage||owner->rule_page||owner->prepared||
       !owner->bias||(owner->bias&4095)||owner->bias>=0x8000000000UL-0x15000000||
       !owner->seed||(owner->seed&4095)||owner->seed>=0x8000000000UL-CSND_UI_MODULE_BYTES||
       (owner->bias<owner->seed+CSND_UI_MODULE_BYTES&&owner->seed<owner->bias+0x15000000))return -22;
    struct csnd_cohort_outcome outcome={0};
    if(csnd_validate_shared_cohort(owner,plan,&outcome)) {plan->error=outcome.error;return outcome.error;}
    /* Add current mapped-stack bounds to the inherited complete FP walk. */
    const u8 *raw=owner->shared;const u64 *h=(const void*)raw;
    fl23_sb_word sp[512],lower[512],upper[512];
    for(u32 i=0;i<h[4];i++)sp[i]=get_value(raw+COHORT_ROWS+i*1536+592+31*8);
    if(!fl23_stack_bounds_many(raw+COHORT_MAPS,h[5],sp,h[4],lower,upper)) {plan->error=-116;return -116;}
    for(u32 i=0;i<h[4];i++) {
        const u8 *row=raw+COHORT_ROWS+i*1536;u64 fp=get_value(row+592+29*8);
        for(u32 j=0;j<(u32)get_value(row+12);j++) {
            if(!fl23_stack_frame(sp[i],fp,lower[i],upper[i])){plan->error=-116;return -116;}
            fp=get_value(row+864+j*16);
        }
    }
    long rc=csnd_build_runtime_words(owner->bias,owner->seed,0,cohort_read,(void*)owner,plan);
    if(!rc&&runtime_expired()){rc=-110;plan->ready=0;plan->error=rc;}
    return rc;
}

#undef memset
#undef sc
static char task_root[64];
/* Read-only task census. IDs come solely from /proc/self/task getdents64.
 * No signal, ptrace, clone, or application-memory write syscall exists here.
 */
#define MAX_TASKS 512u
#define ROW_BYTES 896u
#define STATUS_AT 256u
#define MAPS_AT (STATUS_AT+4096u)
#define ROWS_AT (MAPS_AT+131072u)
#define SECOND_AT (ROWS_AT+MAX_TASKS*ROW_BYTES)
static u8 dents[4096];static u32 first[MAX_TASKS],second[MAX_TASKS];
static void finish(u32 status);
static void census_u64(u8 *p,u64 value){for(u32 i=0;i<8;i++)p[i]=(u8)(value>>(8*i));}
static long read_text(const char *path,u8 *dest,u32 capacity){
    long fd=sc(56,-100,(long)path,0x80000,0,0,0);
    if(fd<0)return fd;
    u32 length=0;long answer=-75;
    for(u32 attempt=0;attempt<128;attempt++){
        if(length==capacity){u8 tail;long n=sc(63,fd,(long)&tail,1,0,0,0);answer=n==0?(long)length:-75;break;}
        long n=sc(63,fd,(long)(dest+length),capacity-length,0,0,0);
        if(n==-4)continue;
        if(n<0){answer=n;break;}if(!n){answer=length;break;}
        if((u64)n>capacity-length){answer=-75;break;}length+=(u32)n;
    }
    long closed=sc(57,fd,0,0,0,0,0);return closed?closed:answer;
}
static int enum_error(int code,u64 phase,u64 bytes,u64 at,u64 size){
    return code;
}
static int enumerate(u32 *ids){
    /* ARM64 UAPI O_DIRECTORY=040000, O_CLOEXEC=02000000. */
    long fd=sc(56,-100,(long)task_root,0x84000,0,0,0);
    if(fd<0)return enum_error((int)fd,1,0,0,0);
    u32 count=0;int result=-75;
    for(u32 batch=0;batch<64;batch++){
        long n=sc(61,fd,(long)dents,sizeof(dents),0,0,0);
        if(n==-4)continue;
        if(n<0){result=enum_error((int)n,2,0,0,0);break;}
        if(!n){result=(int)count;break;}
        if((u64)n>sizeof(dents)){result=enum_error(-75,3,n,0,0);break;}
        u32 at=0;
        while(at<(u32)n){
            if((u32)n-at<20){result=enum_error(-22,4,n,at,0);goto done;}
            u32 size=dents[at+16]|((u32)dents[at+17]<<8);
            if(size<20||size%8||size>(u32)n-at){result=enum_error(-22,5,n,at,size);goto done;}
            u8 *name=dents+at+19;u32 available=size-19,tid=0,used=0;
            if(name[0]=='.'&&available>=2&&(name[1]==0||(available>=3&&name[1]=='.'&&name[2]==0))){at+=size;continue;}
            for(;used<available&&name[used];used++){
                u32 digit=name[used]-'0';if(digit>9||used>=10||tid>(2147483647u-digit)/10){result=enum_error(-22,6,n,at,size);goto done;}
                tid=tid*10+digit;
            }
            if(!used||used==available||!tid||count==MAX_TASKS){result=enum_error(-75,7,n,at,size);goto done;}
            ids[count++]=tid;at+=size;
        }
    }
done:
    if(sc(57,fd,0,0,0,0,0))return -5;
    if(result<0)return result;
    for(u32 i=1;i<count;i++){u32 value=ids[i],j=i;while(j&&ids[j-1]>value){ids[j]=ids[j-1];j--;}ids[j]=value;}
    for(u32 i=1;i<count;i++)if(ids[i-1]==ids[i])return -22;
    return result;
}
static void task_path(char *dest,u32 tid,const char *suffix){
    const char root[]="/proc/self/task/";u32 at=0;for(;at<sizeof(root)-1;at++)dest[at]=root[at];
    char reverse[10];u32 n=0;do{reverse[n++]='0'+tid%10;tid/=10;}while(tid);
    while(n)dest[at++]=reverse[--n];for(u32 i=0;suffix[i];i++)dest[at++]=suffix[i];dest[at]=0;
}

#define FL23_AUDIT_EXTRA 4096u
#define FL23_AUDIT_KIND 68u
#define FL23_AUDIT_EXTENSION
/* Snapshot only. No POKEDATA, register writes, app calls or host PID input.
 * Child and parent communicate through a new shared anonymous mapping, never
 * a second writer to the service file. The parent alone encodes the response.
 */
#define AT_HEADER 256u
#define AT_MAPS 256u
#define AT_IDS (AT_MAPS+131072u)
#define AT_SECOND (AT_IDS+MAX_TASKS*4u)
#define AT_THIRD (AT_SECOND+MAX_TASKS*4u)
#define AT_ROWS (AT_THIRD+MAX_TASKS*4u)
#define AT_ROW 1536u
#ifndef FL23_AUDIT_EXTRA
#define FL23_AUDIT_EXTRA 0u
#endif
#ifndef FL23_AUDIT_KIND
#define FL23_AUDIT_KIND 18u
#endif
#define AT_SIZE (AT_ROWS+MAX_TASKS*AT_ROW+FL23_AUDIT_EXTRA)
#define AT_ALLOC ((AT_SIZE+4095u)&~4095u)
#define AT_BUDGET 750000000ULL
static u8 *shared;
static u64 target_pid,target_tid;
static char maps_path[64];
static u32 third[MAX_TASKS];
#ifdef FL23_AUDIT_EXTENSION
static long audit_extension(u64 *h,long count);
#endif
static void set64(u8 *p,u64 value){for(u32 i=0;i<8;i++)p[i]=(u8)(value>>(8*i));}
static u64 load64(const u8 *p){u64 v=0;for(u32 i=0;i<8;i++)v|=(u64)p[i]<<(8*i);return v;}
static u64 now(void){
    u64 ts[2]={0,0};if(sc(113,1,(long)ts,0,0,0,0)||ts[1]>=1000000000ULL||ts[0]>0xffffffffULL)return 0;
    return ts[0]*1000000000ULL+ts[1];
}
static int expired(u64 start){u64 n=now();return !n||n<start||n-start>=AT_BUDGET;}
static void delay(u64 ns){u64 ts[2]={0,ns};sc(101,(long)ts,0,0,0,0,0);}
static u32 decimal(char *out,u32 value){char rev[10];u32 n=0;do{rev[n++]='0'+value%10;value/=10;}while(value);u32 length=n;while(n)*out++=rev[--n];return length;}
static void process_path(char *out,u32 pid,const char *suffix){
    const char prefix[]="/proc/";u32 n=0;for(;n<6;n++)out[n]=prefix[n];n+=decimal(out+n,pid);
    for(u32 i=0;suffix[i];i++)out[n++]=suffix[i];out[n]=0;
}
static void stat_path(char *out,u32 tid){
    u32 n=0;while(task_root[n]){out[n]=task_root[n];n++;}out[n++]='/';n+=decimal(out+n,tid);
    const char suffix[]="/stat";for(u32 i=0;i<sizeof(suffix);i++)out[n+i]=suffix[i];
}
static int same_ids(u32 *other,long count,long expected){if(count!=expected)return 0;for(u32 i=0;i<(u32)count;i++)if(first[i]!=other[i])return 0;return 1;}
__attribute__((noreturn,noinline)) static void controller(void){
    u64 *h=(void*)shared;u32 status=0;long count=0;
    h[0]=0x0000000141333246ULL;h[1]=target_pid;h[2]=target_tid;h[3]=sc(172,0,0,0,0,0,0);h[25]=AT_BUDGET;
    for(u32 i=0;i<16;i++)shared[26*8+i]=request[8+i];
    {
        u64 action[4]={0},clean[4]={0},confirm[4]={0},block=1ULL<<16,old=0,current=0;
        if(sc(134,17,0,(long)action,8,0,0)||sc(134,17,(long)clean,0,8,0,0)||
           sc(134,17,0,(long)confirm,8,0,0)||confirm[0]||confirm[1]||confirm[2]||confirm[3]||
           sc(135,0,(long)&block,(long)&old,8,0,0)||sc(135,0,0,(long)&current,8,0,0)||current!=(old|block)){
            status=1;goto done;
        }
        h[21]=old;h[22]=current;h[23]=action[0];h[24]=action[1];
    }
    count=enumerate(first);h[28]=count<0?count:0;
    if(count<=0){status=2;goto done;}h[4]=count;
    {
        u32 have_pid=0,have_tid=0;
        for(u32 i=0;i<(u32)count;i++){have_pid|=first[i]==target_pid;have_tid|=first[i]==target_tid;if(first[i]==h[3]){status=3;goto done;}}
        if(!have_pid||!have_tid){status=3;goto done;}
    }
    for(u32 i=0;i<(u32)count;i++){
        char path[64];u8 *row=shared+AT_ROWS+i*AT_ROW;put32(row,first[i]);put32(shared+AT_IDS+i*4,first[i]);
        for(u32 j=0;j<5;j++)set64(row+16+j*8,-999);
        stat_path(path,first[i]);long n=read_text(path,row+80,512);if(n<=0){h[28]=n;status=5;goto done;}put32(row+72,n);h[6]++;
        u32 close=0;for(u32 j=0;j<(u32)n;j++)if(row[80+j]==')')close=j;
        u8 state=close+3<(u32)n?row[80+close+2]:0;
        if(!close||row[80+close+1]!=' '||(state!='R'&&state!='S'&&state!='D')){h[28]=-22;status=5;goto done;}
    }
    h[15]=now();if(!h[15]){status=6;goto done;}
    for(u32 i=0;i<(u32)count;i++){
        if(expired(h[15])){status=7;h[29]=1;goto cleanup;}
        u8 *row=shared+AT_ROWS+i*AT_ROW;long rc=sc(117,0x4206,first[i],0,0,0,0);set64(row+16,rc);
        if(rc){status=8;goto cleanup;}put32(row+4,1);h[7]++;
    }
    h[16]=now();
    for(u32 i=0;i<(u32)count;i++){
        if(expired(h[15])){status=7;h[29]=1;goto cleanup;}
        u8 *row=shared+AT_ROWS+i*AT_ROW;long rc=sc(117,0x4207,first[i],0,0,0,0);set64(row+24,rc);
        if(rc){status=9;goto cleanup;}put32(row+4,get32(row+4)|2);h[8]++;
    }
    for(u32 i=0;i<(u32)count;i++){
        u8 *row=shared+AT_ROWS+i*AT_ROW;int event=0;long rc=0;
        for(u32 attempt=0;attempt<250;attempt++){
            if(expired(h[15])){status=7;h[29]=1;goto cleanup;}
            rc=sc(260,first[i],(long)&event,0x40000001,0,0,0);
            if(rc==first[i]||(rc<0&&rc!=-4))break;
            delay(1000000);
        }
        set64(row+32,rc);put32(row+8,event);
        if(rc==first[i]&&((u32)event&255)==127){put32(row+4,get32(row+4)|4);h[9]++;}
        if(rc!=first[i]||(u32)event!=0x80057f){status=10;goto cleanup;}
    }
    h[17]=now();
    {
        long n=enumerate(second);h[30]=n<0?0:n;
        for(u32 i=0;n>0&&i<(u32)n;i++)put32(shared+AT_SECOND+i*4,second[i]);
        if(!same_ids(second,n,count)){h[28]=n<0?n:0;status=11;goto cleanup;}h[12]=1;
    }
    {
        long n=read_text(maps_path,shared+AT_MAPS,131072);if(n<=0){h[28]=n;status=4;goto cleanup;}h[5]=n;
    }
    for(u32 i=0;i<(u32)count;i++){
        if(expired(h[15])){status=7;h[29]=1;goto cleanup;}
        u8 *row=shared+AT_ROWS+i*AT_ROW;struct {u64 base,length;} iov={(u64)(row+592),272};
        long rc=sc(117,0x4204,first[i],1,(long)&iov,0,0);set64(row+40,rc);set64(row+56,iov.length);
        if(rc||iov.length!=272){status=12;goto cleanup;}put32(row+4,get32(row+4)|8);h[10]++;
    }
    for(u32 i=0;i<(u32)count;i++){
        u8 *row=shared+AT_ROWS+i*AT_ROW;u64 sp=load64(row+592+31*8),fp=load64(row+592+29*8);
        u32 frames=0,reason=0;
        if(!sp||sp&15||sp>=0x8000000000ULL){put32(row+64,2);continue;}
        for(;fp&&frames<32;frames++){
            if(expired(h[15])){put32(row+64,4);status=7;h[29]=1;goto cleanup;}
            if(fp&15||fp<sp||fp>sp+131072-16){reason=2;break;}
            u64 next=0,lr=0;
            long a=sc(117,2,first[i],fp,(long)&next,0,0),b=sc(117,2,first[i],fp+8,(long)&lr,0,0);
            if(a||b){reason=3;set64(row+1376,a?a:b);break;}
            set64(row+864+frames*16,next);set64(row+872+frames*16,lr);put32(row+12,frames+1);
            if(next&&next<=fp){reason=2;break;}fp=next;
        }
        if(frames==32&&fp)reason=1;put32(row+64,reason);
    }
    {
        if(expired(h[15])){status=7;h[29]=1;goto cleanup;}
        long n=enumerate(third);h[31]=n<0?0:n;
        for(u32 i=0;n>0&&i<(u32)n;i++)put32(shared+AT_THIRD+i*4,third[i]);
        if(!same_ids(third,n,count)){h[28]=n<0?n:0;status=13;goto cleanup;}h[13]=1;
    }
    if(expired(h[15])){status=7;h[29]=1;goto cleanup;}
#ifdef FL23_AUDIT_EXTENSION
    {long rc=audit_extension(h,count);if(rc){h[28]=rc;status=15;goto cleanup;}}
#endif
cleanup:
    h[18]=now();
    /* Resume the constructor last. It cannot publish a response until this
     * controller exits and is reaped. Never block cleanup on a deadline. */
    for(u32 pass=0;pass<2;pass++)for(u32 i=0;i<(u32)count;i++){
        if((first[i]==target_tid)!=(pass==1))continue;
        u8 *row=shared+AT_ROWS+i*AT_ROW;
        if(get32(row+4)&4){long rc=sc(117,17,first[i],0,0,0,0);set64(row+48,rc);
            if(rc){if(!status)status=14;}else{put32(row+4,get32(row+4)|16);h[11]++;}}
    }
    h[19]=now();if(h[16]&&h[19]>=h[16])h[20]=h[19]-h[16];
done:
    h[14]=status;__asm__ volatile("dmb ish":::"memory");
    /* No EXITKILL. Any still-seized relation is explicitly visible in rows;
     * tracer exit unlinks it. No target memory/register content was written. */
    sc(93,status?1:0,0,0,0,0,0);__builtin_unreachable();
}
/* Read-only fixed-recipe preflight. Generated unit supplies the unchanged
 * bounded context scanner, A1 loader, census/controller and cohort bridge.
 * No host function is called: no acquire/startup/bind/retain/DMM/publish.
 */
#define CSND_PREFLIGHT_SNAPSHOT 8192u
static u64 preflight_module,preflight_bias;
#define sc activation_core_sc
#define expired dependency_expired
/* OFFLINE adapter: no attach/detach, loader, USB entry or start operation.
 * The attestor must prove the exact recipe/boot/cohort/owner and completed
 * kernel cache semantics for every executable after-word in the supplied mask.
 * No production attestor is provided. Core uncertain flags remain untouched. */
#include <stdint.h>
#include <stddef.h>
typedef int (*DependencyAttest)(void *, unsigned long);
static DependencyAttest active_attest;
static void *active_context;
/* A lease check is distinct from attesting the wholly-before image (mask 0). */
#define DEP_CHECK_LEASE (~0UL)
static int expired(void) { return !active_attest || active_attest(active_context,DEP_CHECK_LEASE); }
#define FL23_COMMIT_EXPIRED() expired()
/* Native transaction core only. No constructor, USB entry, attach or detach.
 * Caller owns the stopped cohort and has checked complete structure guards.
 * On uncertain=true it MUST NOT treat this result as permission to resume.
 */
/* enclosing A1 loader u64 */
typedef unsigned int u32;
struct word { u64 address,before,after; };
struct outcome {
    u64 version,phase,checked,confirmed_after,rollback_verified,uncertain;
    u64 failed_index,poke_calls,peek_calls,committed;
    long error;
    u64 restored;
};
static long sc(long request,long pid,long address,long data) {
    register long x0 __asm__("x0")=request;
    register long x1 __asm__("x1")=pid;
    register long x2 __asm__("x2")=address;
    register long x3 __asm__("x3")=data;
    register long x8 __asm__("x8")=117;
    __asm__ volatile("svc 0":"+r"(x0):"r"(x1),"r"(x2),"r"(x3),"r"(x8):"memory");
    return x0;
}
static long peek(long pid,u64 address,u64 *data,struct outcome *r) {
    r->peek_calls++;
    return sc(2,pid,address,(long)data);
}
static long poke(long pid,u64 address,u64 data,struct outcome *r) {
    r->poke_calls++;
    return sc(5,pid,address,data);
}
long fl23_commit_words(long pid,const struct word *words,u32 count,struct outcome *r) {
    for(u32 i=0;i<sizeof(*r)/8;i++)((u64*)r)[i]=0;
    r->version=1;r->failed_index=(u64)-1;
    if(pid<=0||pid>=0x80000000L||!words||!count||count>2048){r->error=-22;return 1;}
    r->phase=1;
    for(u32 i=0;i<count;i++) {
#ifdef FL23_COMMIT_EXPIRED
        if(!(i&31)&&FL23_COMMIT_EXPIRED()){r->error=-110;r->failed_index=i;return 2;}
#endif
        if(!words[i].address||(words[i].address&7)||words[i].address>=0x8000000000UL-8){r->error=-22;r->failed_index=i;return 1;}
        if(i&&words[i-1].address>=words[i].address){r->error=-22;r->failed_index=i;return 1;}
        u64 value=0;long rc=peek(pid,words[i].address,&value,r);
        if(rc||value!=words[i].before){r->error=rc?rc:-116;r->failed_index=i;return 2;}
        r->checked++;
    }
    r->phase=2;
    for(u32 i=0;i<count;i++) {
#ifdef FL23_COMMIT_EXPIRED
        if(FL23_COMMIT_EXPIRED()){r->error=-110;r->failed_index=i;goto rollback;}
#endif
        long rc=poke(pid,words[i].address,words[i].after,r);u64 value=0;
        long pr=peek(pid,words[i].address,&value,r);
        if(!pr&&value==words[i].after)r->confirmed_after=i+1;
        if(rc||pr||value!=words[i].after) {
            r->error=rc?rc:(pr?pr:-5);r->failed_index=i;
            if(pr||(value!=words[i].before&&value!=words[i].after))r->uncertain=1;
            goto rollback;
        }
    }
    r->committed=1;r->phase=3;return 0;
rollback:
    r->phase=4;
    /* Check the entire confirmed prefix before undoing any word. */
    for(u32 i=0;i<r->confirmed_after;i++) {
        u64 value=0;long rc=peek(pid,words[i].address,&value,r);
        if(rc||value!=words[i].after){r->uncertain=1;r->phase=6;return 4;}
    }
    for(u32 n=r->confirmed_after;n;n--) {
        u32 i=n-1;u64 value=0;
        poke(pid,words[i].address,words[i].before,r);
        long rc=peek(pid,words[i].address,&value,r);
        if(rc||value!=words[i].before)r->uncertain=1;
        else r->restored++;
    }
    r->rollback_verified=!r->uncertain&&r->restored==r->confirmed_after;
    r->phase=r->uncertain?6:5;return r->uncertain?4:3;
}

#undef FL23_COMMIT_EXPIRED
static const unsigned long dependency_rvas[47]={0x190cce0UL,0x22dabd8UL,0x22dac98UL,0x22dea10UL,0x22dea98UL,0x22deba8UL,0x22deca8UL,0x34199b0UL,0x341aae0UL,0x3781068UL,0x3781070UL,0x3781078UL,0x3781280UL,0x3781320UL,0x37813c0UL,0x3781460UL,0x3781500UL,0x37815a0UL,0x3781640UL,0x37816e0UL,0x3781780UL,0x3781820UL,0x37818c0UL,0x3783028UL,0x3783040UL,0x3783048UL,0x3783050UL,0x3783058UL,0x3783060UL,0x3783068UL,0x3783070UL,0x37830a0UL,0x37830a8UL,0x37830b0UL,0x37830b8UL,0x37830c0UL,0x37830c8UL,0x37830d0UL,0x37830d8UL,0x37830e0UL,0x37830e8UL,0x3783e00UL,0x3783e08UL,0x3783e10UL,0x3783e18UL,0x3783e20UL,0x3783e28UL};
static const unsigned long dependency_before[47]={0x97ffff4daa1403e0UL,0xf940048091002084UL,0xa90153f3910003fdUL,0xa9bd7bfdd65f03c0UL,0x910003fda9bc7bfdUL,0xf9407a73d63f0040UL,0xb81fcea0f9407a94UL,0xb94093a69401ee95UL,0x17fffff497e32e8cUL,0x378308cUL,0x3783094UL,0x3783098UL,0x378309cUL,0x378309cUL,0x378309cUL,0x378309cUL,0x378309cUL,0x378309cUL,0x378309cUL,0x378309cUL,0x378309cUL,0x378309cUL,0x378309cUL,0x540000c87100061fUL,0xd000b623d65f03c0UL,0x52847b1017ad5ee3UL,0x7100061f4b100030UL,0x52847ae054000068UL,0xa9b47bfdd65f03c0UL,0x52847b1017ad5f0aUL,0x7100061f4b100030UL,0xd65f03c0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL};
static const unsigned long dependency_after[47]={0x9479dc47aa1403e0UL,0xf94004801452a112UL,0xa90153f31452a0edUL,0x1452917bd65f03c0UL,0x910003fd14529175UL,0x1452913ed63f0040UL,0xb81fcea014529107UL,0xb94093a6940da918UL,0x17fffff4940da4d0UL,0x8e08UL,0x8ee4UL,0x8fb8UL,0x9098UL,0x9cd0UL,0x9da8UL,0x9e80UL,0x9f58UL,0xa030UL,0xa108UL,0xa1e0UL,0xa2b8UL,0xa390UL,0xa468UL,0x540000c871002a1fUL,0x91002084d65f03c0UL,0x52847b1017ad5ee5UL,0x71002a1f4b100030UL,0xa8cc7bfd54000468UL,0xd65f03c052847ae0UL,0x52847b10d503201fUL,0x71002a1f4b100030UL,0x52847af0d65f03c0UL,0x540000816b10001fUL,0x91000042d0ffffe2UL,0xf9407a7317ad6ec7UL,0x52847af017ad6ebcUL,0x540000816b10001fUL,0x91000000d0ffffe0UL,0xf9407a9417ad6efeUL,0x6b02003f17ad6ef3UL,0x17ad5eec910003fdUL,0xd61f020058000050UL,0x916cUL,0xd61f020058000050UL,0x8c18UL,0xd61f020058000050UL,0x8d80UL};
static const unsigned long dependency_before_domain[47]={0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x1UL,0x1UL,0x1UL,0x1UL,0x1UL,0x1UL,0x1UL,0x1UL,0x1UL,0x1UL,0x1UL,0x1UL,0x1UL,0x1UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL};
static const unsigned long dependency_after_domain[47]={0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x2UL,0x2UL,0x2UL,0x2UL,0x2UL,0x2UL,0x2UL,0x2UL,0x2UL,0x2UL,0x2UL,0x2UL,0x2UL,0x2UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x0UL,0x2UL,0x0UL,0x2UL,0x0UL,0x2UL};
#define ALL ((1UL<<47)-1)
#define A (ALL & ~8388607UL)
#define B (8388096UL)
#define C (511UL)
enum { DEP_UNKNOWN=0, DEP_SAFE_INACTIVE_MIXED=1, DEP_READY_FOR_START=2 };
struct dependency_report {
 u64 status,keep_module,no_start,resume_authorized,attempted_groups,classified_mask;
 long core_rc[3];
 struct outcome cores[3];
};
/* Pure exhaustive-testable predicate. An exact mask is not itself evidence. */
long csnd_dependency_classify_mask(u64 mask) {
 if(mask & ~ALL)return DEP_UNKNOWN;
 if((mask&B) && (mask&A)!=A)return DEP_UNKNOWN;
 if((mask&C) && ((mask&A)!=A || (mask&B)!=B))return DEP_UNKNOWN;
 return mask==ALL?DEP_READY_FOR_START:DEP_SAFE_INACTIVE_MIXED;
}
static long classify(long pid,const struct word *words,u64 *mask) {
 *mask=0;
 if(expired())return DEP_UNKNOWN;
 for(u32 i=0;i<47;i++) {
  u64 value=0;
  if(sc(2,pid,words[i].address,(long)&value))return DEP_UNKNOWN;
  if(value==words[i].after)*mask|=1UL<<i;
  else if(value!=words[i].before)return DEP_UNKNOWN;
 }
 if(active_attest(active_context,*mask))return DEP_UNKNOWN;
 return csnd_dependency_classify_mask(*mask);
}
long csnd_dependency_transaction(long pid,u64 app,u64 module,
                                DependencyAttest attest,void *context,
                                struct dependency_report *r) {
 if(!r)return DEP_UNKNOWN;
 for(size_t i=0;i<sizeof(*r)/8;i++)((u64*)r)[i]=0;
 r->keep_module=1;r->no_start=1;
 if(active_attest||!attest||pid<=0||pid>=0x80000000L||!app||!module||
    (app&4095)||(module&4095)||app>0x8000000000UL-0x3784000UL||
    module>0x8000000000UL-1118208UL)return DEP_UNKNOWN;
 struct word words[47];
 for(u32 i=0;i<47;i++) {
  words[i]=(struct word){app+dependency_rvas[i],dependency_before[i],dependency_after[i]};
  if(dependency_before_domain[i]==1)words[i].before+=app;
  if(dependency_after_domain[i]==1)words[i].after+=app;
  if(dependency_after_domain[i]==2)words[i].after+=module;
 }
 active_attest=attest;active_context=context;
 /* Start only from wholly before. A mixed initial image is observational,
  * not a retry invitation, even if it belongs to a known legal phase. */
 u64 mask=0;long state=classify(pid,words,&mask);
 if(state==DEP_UNKNOWN || mask)goto observed;
 const u32 starts[3]={23,9,0},counts[3]={24,14,9};
 for(u32 g=0;g<3;g++) {
  if(expired()){state=DEP_UNKNOWN;goto observed;}
  r->attempted_groups=g+1;
  r->core_rc[g]=fl23_commit_words(pid,words+starts[g],counts[g],r->cores+g);
  /* This independent full read never resets the core's uncertain history.
   * No group retry, cross-group rollback or further POKE after an error. */
  state=classify(pid,words,&mask);
  if(r->core_rc[g] || state==DEP_UNKNOWN)goto observed;
  u64 expected=g==0?A:g==1?(A|B):ALL;
  if(mask!=expected){state=DEP_UNKNOWN;goto observed;}
 }
 r->status=DEP_READY_FOR_START;r->no_start=0;goto done;
observed:
 r->status=state==DEP_UNKNOWN?DEP_UNKNOWN:DEP_SAFE_INACTIVE_MIXED;
done:
 r->classified_mask=mask;
 active_attest=0;active_context=0;
 return r->status;
}

/* Explicit recovery transaction: original entry points first, callbacks next,
 * dependencies last. The caller must provide a NEW, fully recaptured stopped
 * cohort, not renew timestamps in the old publication snapshot. This report
 * is separate from, and never clears, the original uncertain history.
 * Status 3 proves all-before under this attestor; it grants no detach itself. */
long csnd_dependency_restore(long pid,u64 app,u64 module,
                            DependencyAttest attest,void *context,
                            struct dependency_report *r) {
 if(!r)return DEP_UNKNOWN;
 for(size_t i=0;i<sizeof(*r)/8;i++)((u64*)r)[i]=0;
 r->keep_module=1;r->no_start=1;
 if(active_attest||!attest||pid<=0||pid>=0x80000000L||!app||!module||
    (app&4095)||(module&4095)||app>0x8000000000UL-0x3784000UL||
    module>0x8000000000UL-1118208UL)return DEP_UNKNOWN;
 struct word words[47],undo[24];
 for(u32 i=0;i<47;i++) {
  words[i]=(struct word){app+dependency_rvas[i],dependency_before[i],dependency_after[i]};
  if(dependency_before_domain[i]==1)words[i].before+=app;
  if(dependency_after_domain[i]==1)words[i].after+=app;
  if(dependency_after_domain[i]==2)words[i].after+=module;
 }
 active_attest=attest;active_context=context;
 u64 mask=0;long state=classify(pid,words,&mask);
 if(state==DEP_UNKNOWN)goto done;
 const u32 starts[3]={0,9,23},counts[3]={9,14,24};
 for(u32 g=0;g<3;g++) {
  if(expired()){state=DEP_UNKNOWN;goto done;}
  u32 count=0;u64 removed=0;
  for(u32 i=starts[g];i<starts[g]+counts[g];i++)if(mask&(1UL<<i)) {
   undo[count++]=(struct word){words[i].address,words[i].after,words[i].before};removed|=1UL<<i;
  }
  r->attempted_groups=g+1;
  u64 expected=mask&~removed;
  if(count)r->core_rc[g]=fl23_commit_words(pid,undo,count,r->cores+g);
  state=classify(pid,words,&mask);
  if(r->core_rc[g]||state==DEP_UNKNOWN||mask!=expected)goto done;
 }
done:
 /* Even a failed core cannot authorize resume. Only a separate full
  * all-before attestation can establish completed recovery here. */
 r->classified_mask=mask;
 r->status=state!=DEP_UNKNOWN&&!mask&&!active_attest(active_context,0)?3:DEP_UNKNOWN;
 active_attest=0;active_context=0;
 return r->status;
}

#undef expired
#undef sc
#undef ALL
#undef A
#undef B
#undef C

static const u64 *activation_api;
static long activation_prepare(u64 module,u64 bytes,u64 context,u64 *r) {
 r[23]=1;
 if(((long(*)(u64,u64))(module+ACT_PIN))(module,bytes))return -22;
 r[23]=2;
 struct {u32 abi,bytes;u64 boot,bindings,a6700;} request={2,32,context,0,0};
 u64 started=now();
 if(!started)return -110;
 for(u32 i=0;i<60;i++) {
  u64 current=now();
  if(!current||current<started||current-started>=60000000000ULL)return -110;
  activation_api=((const u64 *(*)(void*))(module+ACT_ENTRY))(&request);
  if((u64)activation_api!=module+ACT_API||activation_api[0]!=((72ULL<<32)|2)||
     activation_api[8]!=module+ACT_REPORT)return -116;
  const u32 *report=(const void*)activation_api[8];
  r[24]=report[0];r[25]=report[2];r[26]=report[6];r[27]=report[5];r[28]=i;
  if(report[0]!=1||report[6]||report[5])return -116;
  if(report[2]==1) {
   const u64 *ui=(const void*)(module+ACT_UI);
   if(ui[0]!=preflight_bias||ui[3]||ui[4]||ui[5]||*(const u32*)((const u8*)ui+48)!=1)return -116;
   r[23]=3;return 0;
  }
  long interval[2]={1,0};
  if(sc(101,(long)interval,0,0,0,0,0))return -4;
 }
 return -110;
}
static long activation_start(u64 context,u64 *r) {
 struct {u32 abi,bytes;u64 boot,bindings,a6700;} request={2,32,context,0,0};
 if(!activation_api)return -116;
 for(u32 i=0;i<150;i++) {
  const u32 *report=(const void*)activation_api[8];
  if(!report[6]) {
   if(((const u64 *(*)(void*))activation_api[3])(&request)!=activation_api)return -116;
  } else ((long(*)(void))activation_api[4])();
  r[24]=report[0];r[25]=report[2];r[26]=report[6];r[27]=report[5];r[29]=report[1];r[30]=i;
  if(report[0]!=1)return (long)(int)report[0];
  delay(100000000);
 }
 return -110;
}
/* Fixed module lifecycle layout, exact recipe and the still-owned stopped
 * cohort are independently checked before any resume decision. */
static long activation_guard_read(void *context,uint64_t at,uint8_t *out,uint32_t n) {
 u64 bias=*(u64*)context;
 if(at<bias||at+n>bias+0x4489000ULL)return -22;
 int fd[2];
 if(n>4096||sc(59,(long)fd,0x80000,0,0,0,0))return -116;
 long written=sc(64,fd[1],at,n,0,0,0);
 long read=written==n?sc(63,fd[0],(long)out,n,0,0,0):-1;
 long a=sc(57,fd[0],0,0,0,0,0),b=sc(57,fd[1],0,0,0,0,0);
 return written==n&&read==n&&!a&&!b?0:-116;
}
static long activation_guard_initial(u64 module) {
 CsndUiPlan p={0};
 return csnd_build_runtime_words(preflight_bias,module,0,activation_guard_read,&preflight_bias,&p)||!p.ready||p.count!=47;
}
struct activation_attestation {struct cohort_owner *owner;CsndUiPlan *plan;};
#include "custom_sound_autoload_pin.h"
#include "custom_sound_autoload_adaptive_pin.h"
static int activation_inactive(struct cohort_owner *owner) {
 if(adaptive_pin_active&&activation_pin_stopped(owner))return -116;
 for(u32 i=0;i<sizeof(act_fields)/sizeof(act_fields[0]);i++) {
  const struct act_field *f=act_fields+i;
  if(!f->bytes||f->bytes>8||f->offset>HOST_EXPECT_BYTES-f->bytes)return -116;
  u64 at=owner->seed+f->offset,value=0;
  if(!cohort_mapping(at,f->bytes,1,0))return -116;
  for(u32 j=0;j<f->bytes;) {
   u64 word=0;u32 shift=(at+j)&7;
   if(activation_core_sc(2,owner->pid,(at+j)&~7UL,(long)&word))return -116;
   for(;shift<8&&j<f->bytes;shift++,j++)value|=((word>>(shift*8))&255UL)<<(j*8);
  }
  u64 expected=adaptive_pin_active?pin_snapshot[i]:(f->expected==2?owner->seed:f->expected==3?HOST_EXPECT_BYTES:f->expected);
  if(value!=expected)return -116;
 }
 return 0;
}
static int activation_attest(void *context,unsigned long mask) {
 struct activation_attestation *a=context;
 if(!a||!a->owner||!a->plan||runtime_expired())return -110;
 /* The transaction owns its fixed inputs; this callback only checks the
  * deadline between writes. Full classification always uses a real mask. */
 if(mask==DEP_CHECK_LEASE)return (adaptive_pin_active&&activation_pin_stopped(a->owner))?-116:0;
 if(mask>=(1UL<<47))return -116;
 struct csnd_cohort_outcome validated={0};CsndUiPlan check={0};
 if(csnd_validate_shared_cohort(a->owner,&check,&validated)||activation_inactive(a->owner))return -116;
 CsndUiPlan *plan=a->plan;u32 index=0;
 if(plan->version!=1||plan->count!=47||!plan->ready||plan->error)return -116;
 u64 bases[3]={0,a->owner->bias,a->owner->seed};
 for(u32 n=0;n<sizeof(csnd_ui_spans)/sizeof(csnd_ui_spans[0]);n++) {
  const CsndUiSpan *span=csnd_ui_spans+n;u8 before[512],after[512];
  if(!span->bytes||span->bytes>512||(span->bytes&7)||!cohort_mapping(bases[1]+span->rva,span->bytes,5,0))return -116;
  for(u32 j=0;j<span->bytes;j++){before[j]=span->before[j];after[j]=span->after[j];}
  for(u32 j=0;j<span->fixups;j++) {
   const CsndUiFixup *f=span->pointers+j;
   if(f->offset>span->bytes-8||f->before>2||f->after>2)return -116;
   put64(before+f->offset,get64(before+f->offset)+bases[f->before]);
   put64(after+f->offset,get64(after+f->offset)+bases[f->after]);
  }
  for(u32 j=0;j<span->bytes;j+=8) {
   u64 at=bases[1]+span->rva+j,old=get64(before+j),next=get64(after+j),want=old,value=0;
   if(old!=next) {
    if(index>=47||plan->words[index].address!=at||plan->words[index].before!=old||plan->words[index].after!=next)return -116;
    if(mask&(1UL<<index))want=next;
    index++;
   }
   if(activation_core_sc(2,a->owner->pid,at,(long)&value)||value!=want)return -116;
  }
 }
 if(index!=47||activation_inactive(a->owner)||csnd_validate_shared_cohort(a->owner,&check,&validated))return -116;
 __asm__ volatile("dmb ish\nisb":::"memory");
 return runtime_expired()?-110:0;
}
/* Explicit restore-to-original only. A fresh stopped snapshot is collected in
 * private controller memory; the publication snapshot and error history stay
 * immutable. Never extend the old lease by changing its timestamps. */
static int recovery_expired(u64 began) {
 u64 t=runtime_now();return !t||t<began||t-began>=750000000UL;
}
static long recovery_recapture(const struct cohort_owner *old,u8 *fresh,u64 *record) {
 const u64 *previous=(const void*)old->shared;u64 count=previous[4];
 if(!count||count>512||previous[1]!=old->pid||previous[2]!=old->tid||
    previous[3]!=(u64)sc(172,0,0,0,0,0,0)||previous[11]||previous[18]||
    !bytes_equal(old->shared+208,old->nonce,16))return -116;
 u64 began=runtime_now();if(!began||began<previous[17])return -110;record[3]=began;
 for(u32 i=0;i<COHORT_SIZE;i++)fresh[i]=old->shared[i];
 u64 *h=(void*)fresh;h[15]=h[16]=h[17]=began;
 long n=enumerate(second);record[4]=n;
 if(!same_ids(second,n,count)||recovery_expired(began))return -116;
 n=read_text(maps_path,fresh+COHORT_MAPS,131072);
 if(n<=0||recovery_expired(began))return -116;h[5]=n;record[5]=n;
 for(u32 i=0;i<count;i++) {
  if(recovery_expired(began))return -110;
  u32 tid=get32(old->shared+COHORT_IDS+i*4);u8 *row=fresh+COHORT_ROWS+i*1536;
  struct {u64 base,length;} iov={(u64)(row+592),272};
  long rc=sc(117,0x4204,tid,1,(long)&iov,0,0);
  if(rc||iov.length!=272)return -116;record[6]++;
  const u8 *old_row=old->shared+COHORT_ROWS+i*1536;
  /* These threads have never been resumed. Any changed register/frame is
   * evidence that this is no longer the continuously owned parked cohort. */
  if(!bytes_equal(row+592,old_row+592,272))return -116;
  put32(row+12,0);put32(row+64,0);set64(row+1376,0);
  for(u32 j=864;j<1376;j++)row[j]=0;
  u64 sp=load64(row+592+31*8),fp=load64(row+592+29*8);
  if(!sp||(sp&15)||sp>=0x8000000000ULL-131072)return -116;
  u32 frames=0;
  while(fp&&frames<32) {
   if(recovery_expired(began))return -110;
   if((fp&15)||fp<sp||fp>sp+131072-16)return -116;
   u64 next=0,lr=0;
   if(sc(117,2,tid,fp,(long)&next,0,0)||sc(117,2,tid,fp+8,(long)&lr,0,0)||
      (next&&next<=fp))return -116;
   set64(row+864+frames*16,next);set64(row+872+frames*16,lr);
   frames++;put32(row+12,frames);fp=next;
  }
  if(fp)return -116;
  if(get32(row+12)!=get32(old_row+12)||!bytes_equal(row+864,old_row+864,512))return -116;
 }
 n=enumerate(third);record[7]=n;
 if(!same_ids(third,n,count)||recovery_expired(began))return -116;
 h[17]=runtime_now();record[8]=h[17];
 struct cohort_owner owner=*old;owner.shared=fresh;
 struct csnd_cohort_outcome validated={0};CsndUiPlan unused={0};
 if(csnd_validate_shared_cohort(&owner,&unused,&validated))return validated.error?validated.error:-116;
 fl23_sb_word sp[512],lower[512],upper[512];
 for(u32 i=0;i<count;i++)sp[i]=get_value(fresh+COHORT_ROWS+i*1536+592+31*8);
 if(!fl23_stack_bounds_many(fresh+COHORT_MAPS,h[5],sp,count,lower,upper))return -116;
 for(u32 i=0;i<count;i++) {
  const u8 *row=fresh+COHORT_ROWS+i*1536;u64 fp=get_value(row+592+29*8);
  for(u32 j=0;j<get32(row+12);j++) {
   if(!fl23_stack_frame(sp[i],fp,lower[i],upper[i]))return -116;
   fp=get_value(row+864+j*16);
  }
 }
 return recovery_expired(began)?-110:0;
}
__attribute__((noinline)) static long activation_restore_stopped(struct cohort_owner *old,CsndUiPlan *plan,u64 *r) {
 /* One attempt per original publication. Repeated requests only observe
  * this durable result; they never replay a POKE or reset an error record. */
 if(r[0])return (long)r[12];
 r[0]=1;r[2]=(u64)-999;r[12]=(u64)-116;
 long region=sc(222,0,COHORT_SIZE,3,0x22,-1,0);
 if((u64)region>=(u64)-4095){r[2]=region;r[12]=(u64)-12;return -12;}
 u8 *fresh=(void*)region;
 long rc=recovery_recapture(old,fresh,r);r[2]=rc;
 if(!rc) {
  struct cohort_owner owner=*old;owner.shared=fresh;
  struct activation_attestation attestor={&owner,plan};
  struct dependency_report *report=(void*)(r+16);
  r[9]=csnd_dependency_restore(owner.pid,owner.bias,owner.seed,activation_attest,&attestor,report);
  if(r[9]==3&&!activation_attest(&attestor,0))r[1]=1;
 }
 r[10]=sc(215,region,COHORT_SIZE,0,0,0,0);r[11]=runtime_now();
 /* This is a private controller mapping, never reachable by target code.
  * A failed unmap remains recorded; controller exit owns final reclamation. */
 r[12]=r[1]?0:(u64)-116;return (long)r[12];
}
/* Included after the fixed, independently verified publication core. */
#include "custom_sound_storage.h"
static const char pending_name[] = ".shutter-autoload-pending";
static const char quarantine_name[] = ".shutter-autoload-quarantine";

static long autoload_open_directory(u64 *step) {
    *step = 1;
    long dir = sc(56, -100, (long)"/setting/csnd", CSND_A6700_DIR_FLAGS, 0, 0, 0);
    if (dir != -CSND_A6700_ENOENT) return dir;

    /* A new install may have no slots and therefore no sound directory.
     * Persist the directory entry before relying on the pending marker. */
    *step = 7;
    long parent = sc(56, -100, (long)"/setting", CSND_A6700_DIR_FLAGS, 0, 0, 0);
    if (parent < 0) return parent;
    *step = 8;
    long rc = sc(34, parent, (long)"csnd", CSND_A6700_DIR_MODE, 0, 0, 0);
    if (!rc || rc == -CSND_A6700_EEXIST) {
        *step = 9;
        rc = sc(82, parent, 0, 0, 0, 0, 0);
    }
    long closed = sc(57, parent, 0, 0, 0, 0, 0);
    if (rc) return rc;
    *step = 10;
    if (closed) return closed;
    *step = 11;
    return sc(56, -100, (long)"/setting/csnd", CSND_A6700_DIR_FLAGS, 0, 0, 0);
}

/* A previously interrupted publication must not stop the application again
 * on every boot. Promote a first interrupted marker to quarantine so one
 * clean cold reboot auto-heals, while two failures stay safely quarantined. */
static long autoload_arm(u64 *step) {
    long dir = autoload_open_directory(step);
    if (dir < 0) return dir;
    *step = 2;
    long marker = sc(56, dir, (long)pending_name, 0x800c1, 0600, 0, 0);
    long rc = marker;
    if (marker >= 0) {
        *step = 3;
        rc = sc(82, marker, 0, 0, 0, 0, 0);
        long closed = sc(57, marker, 0, 0, 0, 0, 0);
        if (!rc) {
            *step = 4;
            rc = closed;
        }
        if (!rc) {
            *step = 5;
            rc = sc(82, dir, 0, 0, 0, 0, 0);
        }
    } else if (marker == -CSND_A6700_EEXIST) {
        long quarantine = sc(56, dir, (long)quarantine_name, CSND_A6700_READ_FLAGS, 0, 0, 0);
        if (quarantine == -CSND_A6700_ENOENT) {
            long moved = sc(38, dir, (long)pending_name, dir, (long)quarantine_name, 0, 0);
            if (!moved) moved = sc(82, dir, 0, 0, 0, 0, 0);
            *step = moved ? 14 : 12;
        } else if (quarantine >= 0) {
            sc(57, quarantine, 0, 0, 0, 0, 0);
            *step = 13;
        } else {
            *step = 14;
            rc = quarantine;
        }
    }
    if (!rc) {
        *step = 6;
        return dir;
    }
    sc(57, dir, 0, 0, 0, 0, 0);
    return rc;
}

static long autoload_finish(long dir, int unresolved) {
    long rc = 0;
    if (!unresolved) {
        rc = sc(35, dir, (long)pending_name, 0, 0, 0, 0);
        if (!rc) {
            long qrc = sc(35, dir, (long)quarantine_name, 0, 0, 0, 0);
            if (qrc && qrc != -CSND_A6700_ENOENT) rc = qrc;
        }
        if (!rc) rc = sc(82, dir, 0, 0, 0, 0, 0);
    }
    long closed = sc(57, dir, 0, 0, 0, 0, 0);
    return rc ? rc : closed;
}

#define CSND_TX_DIAG_OFFSET 1536u
#define CSND_TX_DIAG_MAGIC  0x3147494458545343ULL /* "CSTXDIG1" */
#define CSND_TX_DIAG_WORDS  16u
#define CSND_TX_SHARED_OFF  (COHORT_SIZE + 2560u)
#define CSND_TIMEOUT_RETRY_LIMIT 4u

static long autoload_sleep_sec(long seconds) {
    long req[2] = {seconds, 0}, rem[2] = {0, 0};
    for (u32 tries = 0; tries < 16u; ++tries) {
        long rc = sc(101, (long)req, (long)rem, 0, 0, 0, 0);
        if (!rc) return 0;
        if (rc != -4) return rc;
        if (rem[0] <= 0 && rem[1] <= 0) return 0;
        req[0] = rem[0];
        req[1] = rem[1];
        rem[0] = rem[1] = 0;
    }
    return -4;
}

static long activation_publish_stopped(struct cohort_owner *owner, CsndUiPlan *plan) {
    u64 *state = (void *)(shared + COHORT_SIZE + 2496);
    u64 *tx = (void *)(shared + CSND_TX_SHARED_OFF);
    struct dependency_report *report = (void *)(shared + COHORT_SIZE + 2048);
    struct activation_attestation attestor = {owner, plan};
    const u64 *sh = (const void *)owner->shared;
    for (u32 i = 0; i < CSND_TX_DIAG_WORDS; ++i) tx[i] = 0;
    tx[0] = CSND_TX_DIAG_MAGIC;

    long status = csnd_preflight_owned_cohort(owner, plan);
    state[0] = 1;
    state[1] = status;
    tx[10] = (u64)status;
    if (status) {
        u64 t_pf = runtime_now();
        tx[1] = (t_pf && t_pf >= sh[15]) ? (t_pf - sh[15]) : 0;
        return status;
    }
    status = activation_attest(&attestor, 0);
    if (status) {
        u64 t_at = runtime_now();
        tx[1] = (t_at && t_at >= sh[15]) ? (t_at - sh[15]) : 0;
        tx[10] = (u64)status;
        return status;
    }

    state[2] = 1;
    status = csnd_dependency_transaction(owner->pid, owner->bias, owner->seed,
                                         activation_attest, &attestor, report);
    u64 t_after_tx = runtime_now();
    state[3] = status;
    state[4] = report->classified_mask;
    tx[1] = (t_after_tx && t_after_tx >= sh[15]) ? (t_after_tx - sh[15]) : 0;
    tx[2] = report->attempted_groups;
    tx[3] = (u64)report->cores[0].error;
    tx[4] = (u64)report->cores[1].error;
    tx[5] = (u64)report->cores[2].error;
    tx[11] = (u64)status;

    int pin_changed = 0;
#ifdef CSND_ADAPTIVE_PIN
    pin_changed = (adaptive_pin_active && activation_pin_stopped(owner)) ? 1 : 0;
#elif defined(CSND_PIN_JOURNAL_RVA)
    pin_changed = activation_pin_stopped(owner) ? 1 : 0;
#endif
    int budget_expired = (!t_after_tx || t_after_tx < sh[15] ||
                          t_after_tx - sh[15] >= AT_BUDGET) ? 1 : 0;
    u64 uncertain_mask = 0;
    int non_timeout_err = 0;
    for (u32 g = 0; g < 3u; ++g) {
        if (report->cores[g].uncertain) uncertain_mask |= (1ULL << g);
        if ((report->cores[g].error && report->cores[g].error != -110) ||
            (report->core_rc[g] && report->cores[g].error != -110))
            non_timeout_err = 1;
    }
    tx[6] = uncertain_mask | ((u64)pin_changed << 8) |
            ((u64)budget_expired << 9) | ((u64)non_timeout_err << 10);
    int pure_timeout = budget_expired && !pin_changed && !uncertain_mask && !non_timeout_err;

    if (status == DEP_READY_FOR_START && report->keep_module == 1 &&
        !report->resume_authorized && !report->no_start &&
        report->classified_mask == (1UL << CSND_STARTUP_WORDS) - 1 &&
        !activation_attest(&attestor, report->classified_mask)) {
        state[5] = state[6] = 1;
        return 0;
    }
    if (status == DEP_SAFE_INACTIVE_MIXED && !report->classified_mask &&
        !activation_attest(&attestor, 0)) {
        if (pure_timeout) tx[7] = 1;
        state[5] = 1;
        return -125;
    }

    /* One separate attempt on a freshly recaptured, continuously stopped
     * cohort. The original transaction outcome remains in the report. */
    u64 *recovery = (void *)(shared + COHORT_SIZE + 3472);
    if (!activation_restore_stopped(owner, plan, recovery) && recovery[1]) {
        tx[8] = recovery[2];
        tx[9] = recovery[9];
        if (pure_timeout) tx[7] = 1;
        state[5] = 1;
        state[7] = 1;
        return -125;
    }
    tx[8] = recovery[2];
    tx[9] = recovery[9];
    /* An unclassified executable image may still reference the host. The
     * tracer keeps ownership rather than resuming or unloading it. */
    state[7] = 2;
    for (;;) delay(100000000);
}

static void autoload_diagnostic(struct a1_boot_context *context, u64 *diagnostic,
                                long status, const u64 *detail) {
    context->reserved[9] = status;
    diagnostic[1] = 1;
    diagnostic[2] = status;
    for (u32 i = 0; i < 32; ++i) diagnostic[3 + i] = detail[i];
    __atomic_store_n(diagnostic, 0x314c444e554f5343ULL, __ATOMIC_RELEASE);
}

long csnd_autoload_start(struct a1_boot_context *context) {
    if (!context || context->version != 1 || context->worker_state != 5 ||
        context->parent_state != 2 || context->create_rc || context->detach_rc ||
        !context->app_this || !context->creator_tid ||
        !context->bias || (context->bias & 4095) ||
        context->pid != (u64)sc(172, 0, 0, 0, 0, 0, 0)) return -22;
#if !defined(CSND_PIN_JOURNAL_RVA) || defined(CSND_ADAPTIVE_PIN)
    if (context->reserved[6] || context->reserved[7] || context->reserved[10])
        return -22;
#else
    if (!context->reserved[6] || !context->reserved[7] || !context->reserved[10] || context->reserved[14])
        return -22;
#endif

    u64 *diagnostic = (void *)((u8 *)context + CSND_AUTOLOAD_DIAG_OFFSET);
    /* Reopening the stage on the same boot is not a retry. */
    if (__atomic_load_n(diagnostic, __ATOMIC_ACQUIRE)) return -16;
    __atomic_store_n(diagnostic, 1, __ATOMIC_RELEASE);

    const u8 *nonce = (const u8 *)context + 1120 + 224;
    u32 nonzero = 0;
    for (u32 i = 0; i < 16; ++i) {
        request[8 + i] = nonce[i];
        nonzero |= nonce[i];
    }
    u64 detail[32] = {0};
    u64 tx_out[CSND_TX_DIAG_WORDS] = {0};
    long status = -22;
    long pending_dir = -1;
    if (!nonzero) goto done;
    preflight_bias = context->bias;
    detail[6] = preflight_bias;
    detail[7] = (u64)context;

#if defined(CSND_PIN_JOURNAL_RVA) && !defined(CSND_ADAPTIVE_PIN)
    preflight_module = context->reserved[6];
    detail[3] = preflight_module;
    detail[4] = context->reserved[7];
    status = activation_prepare_pin(context, detail);
    if (!status && activation_guard_initial(preflight_module)) status = -116;
    if (status) goto done;
#else
    struct a1_loaded host = {0};
    status = fl23_a1_load(host_package, sizeof(host_package), host_digest, &host);
    detail[2] = status;
    detail[3] = host.mapping;
    detail[4] = host.bytes;
    detail[5] = host.cleanup_error;
    if (status) goto done;

    /* Pin and retain before any callback can reference the host image. */
    context->reserved[6] = preflight_module = host.mapping;
    context->reserved[7] = host.bytes;
    if (!host.mapping || (host.mapping & 4095) || host.bytes != HOST_EXPECT_BYTES ||
        activation_guard_initial(host.mapping)) {
        status = -116;
        goto done;
    }
#ifdef CSND_ADAPTIVE_PIN
    if (csnd_adaptive_pin_ready_present(context->bias)) {
        status = activation_prepare_adaptive_pin(host.mapping, host.bytes, context, detail);
        if (status == -110 && !detail[27]) {
            if (!sc(215, host.mapping, host.bytes, 0, 0, 0, 0)) {
                context->reserved[6] = 0;
                context->reserved[7] = 0;
            }
            goto done;
        }
    } else {
#ifdef CSND_REQUIRE_PIN
        /* Paired FL23 variant: never silently publish a nonpersistent route. */
        status = -116;
#else
        status = activation_prepare(host.mapping, host.bytes, (u64)context, detail);
#endif
    }
#else
    status = activation_prepare(host.mapping, host.bytes, (u64)context, detail);
#endif
    if (status || activation_guard_initial(host.mapping)) {
        if (!status) status = -116;
        goto done;
    }
    context->reserved[10] = (u64)activation_api;
#endif

    target_pid = context->pid;
    target_tid = sc(178, 0, 0, 0, 0, 0, 0);
    detail[20] = target_pid;
    detail[21] = target_tid;
    if (!target_tid || target_tid >= (1UL << 31)) {
        status = -116;
        goto done;
    }
    process_path(task_root, target_pid, "/task");
    process_path(maps_path, target_pid, "/maps");
    pending_dir = autoload_arm(&detail[0]);
    if (pending_dir < 0) {
        status = pending_dir;
        goto done;
    }
    long region = sc(222, 0, AT_ALLOC, 3, 0x21, -1, 0);
    if (!region || (u64)region >= (u64)-4095) {
        status = -12;
        goto done;
    }
    shared = (void *)region;
    detail[8] = region;
    int published = 0;
    u32 timeout_retries = 0;
    u64 first_timeout_mask = 0;
    for (u32 publish_attempts = 0; publish_attempts < 12u; ++publish_attempts) {
        if (!publish_attempts) {
            for (u32 i = 0; i < AT_ALLOC; i += 4096) ((volatile u8 *)shared)[i] = 0;
        } else {
            volatile u64 *z = (volatile u64 *)shared;
            for (u32 i = 0; i < AT_ALLOC / 8u; ++i) z[i] = 0;
        }
        long child = sc(220, 0, 0, 0, 0, 0, 0);
        if (!child) controller();
        detail[9] = child;
        if (child < 0) {
            detail[12] = sc(215, region, AT_ALLOC, 0, 0, 0, 0);
            status = child;
            goto done;
        }
        int exit_status = 0;
        long waited = 0;
        for (u32 attempt = 0; attempt < 1000; ++attempt) {
            waited = sc(260, child, (long)&exit_status, 0x40000001, 0, 0, 0);
            if (waited == child || (waited < 0 && waited != -4)) break;
            delay(5000000);
        }
        detail[10] = waited;
        detail[11] = (u32)exit_status;
        if (waited != child || ((u32)exit_status & 255)) {
            detail[15] = 1;
            status = -115;
            goto done;
        }
        __asm__ volatile("dmb ish" ::: "memory");
        const u64 *snapshot = (const void *)shared;
        const u64 *publication = (const void *)(shared + COHORT_SIZE + 2496);
        const u64 *tx = (const void *)(shared + CSND_TX_SHARED_OFF);
        int tx_valid = (tx[0] == CSND_TX_DIAG_MAGIC) ? 1 : 0;
        detail[1] = snapshot[28];
        detail[13] = publish_attempts + 1u;
        detail[16] = snapshot[14];
        detail[17] = snapshot[7];
        detail[18] = snapshot[11];
        detail[19] = publication[4];
        detail[22] = publication[7];
        tx_out[0] = CSND_TX_DIAG_MAGIC;
        for (u32 ti = 1; ti < 12u; ++ti) tx_out[ti] = tx_valid ? tx[ti] : 0;
        tx_out[12] = (snapshot[18] && snapshot[15] && snapshot[18] >= snapshot[15]) ? (snapshot[18] - snapshot[15]) : 0;
        tx_out[13] = snapshot[20];
        tx_out[14] = ((u64)timeout_retries << 32) | (u64)(publish_attempts + 1u);
        tx_out[15] = first_timeout_mask;
        int retryable = !publication[2] && !publication[4] && !publication[7] &&
                        (snapshot[14] == 7 || (!publication[0] && snapshot[14] == 10) ||
                         snapshot[14] == 11 || snapshot[14] == 13 || snapshot[14] == 15);
        int timeout_retryable = !retryable &&
                                snapshot[14] == 15 &&
                                snapshot[7] == snapshot[11] &&
                                publication[5] == 1 &&
                                tx_valid && tx[7] == 1 &&
                                timeout_retries < CSND_TIMEOUT_RETRY_LIMIT;
        if (snapshot[7] != snapshot[11] && !retryable) {
            detail[15] = 1;
            status = -115;
            goto done;
        }
        published = !exit_status && !snapshot[14] && snapshot[7] == snapshot[11] &&
                    publication[5] == 1 && publication[6] == 1 &&
                    publication[4] == (1UL << CSND_STARTUP_WORDS) - 1;
        if (published) break;
        /* Retry after either a zero-write transient refusal before the
         * transaction started, OR a proven pure-deadline (-110) abort that
         * was cleanly restored and re-attested all-before (tx[7] == 1).
         * Never retry guard mismatches, Pin epoch changes, or uncertain writes. */
        if ((!retryable && !timeout_retryable) || publish_attempts + 1u >= 12u) break;
        long backoff_sec = 1;
        if (timeout_retryable) {
            ++timeout_retries;
            if (!first_timeout_mask) first_timeout_mask = publication[4] ? publication[4] : (1ULL << 63);
            tx_out[14] = ((u64)timeout_retries << 32) | (u64)(publish_attempts + 1u);
            tx_out[15] = first_timeout_mask;
            backoff_sec = 2;
        }
        if (autoload_sleep_sec(backoff_sec)) break;
    }
    detail[12] = sc(215, region, AT_ALLOC, 0, 0, 0, 0);
    if (detail[12]) {
        detail[15] = 1;
        status = detail[12];
        goto done;
    }
    status = -125;
    if (published) {
        status = activation_start((u64)context, detail);
        /* A failed audio initialization after publication needs the same
         * next-boot bypass as an incomplete controller. */
        if (status || detail[26] != 1 || detail[27] != 1 || detail[29] != 2)
            detail[14] = 1;
    }
    if (!status && (detail[26] != 1 || detail[27] != 1 || detail[29] != 2)) status = -116;
done:
    if (tx_out[0] == CSND_TX_DIAG_MAGIC) {
        u64 *tx_page = (void *)((u8 *)context + CSND_TX_DIAG_OFFSET);
        for (u32 ti = 1; ti < CSND_TX_DIAG_WORDS; ++ti) tx_page[ti] = tx_out[ti];
        __atomic_store_n(&tx_page[0], CSND_TX_DIAG_MAGIC, __ATOMIC_RELEASE);
    }
    if (pending_dir >= 0) {
        detail[31] = autoload_finish(pending_dir, detail[14] || detail[15]);
        if (!status && detail[31]) status = detail[31];
    }
    autoload_diagnostic(context, diagnostic, status, detail);
    return status;
}

static long audit_extension(u64 *h,long count) {
 (void)h;(void)count;
 CsndUiPlan *plan=(void*)(shared+COHORT_SIZE);
 struct cohort_owner owner={shared,COHORT_SIZE,target_pid,target_tid,
   preflight_bias,preflight_module,0,0,{0},0};
 for(u32 i=0;i<16;i++)owner.nonce[i]=request[8+i];
 return activation_publish_stopped(&owner,plan);
}
