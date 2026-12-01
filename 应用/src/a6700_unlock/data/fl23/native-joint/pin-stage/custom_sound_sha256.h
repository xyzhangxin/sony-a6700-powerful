#ifndef CUSTOM_SOUND_SHA256_H
#define CUSTOM_SOUND_SHA256_H

/* FIPS 180-4, standalone. Adapted from the project's MIT-licensed
 * a7c2_fl23_preview/native/sha256.h with Csnd-prefixed public types. */
#include <stddef.h>
#include <stdint.h>

typedef struct { uint32_t h[8]; uint64_t bytes; uint8_t block[64]; uint32_t used; } CsndSha256;
static uint32_t csnd_sha_rr(uint32_t x, uint32_t n) { return (x >> n) | (x << (32 - n)); }
static void csnd_sha_block(CsndSha256 *s, const uint8_t *p) {
    static const uint32_t k[64] = {
        0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
        0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
        0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
        0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
        0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
        0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
        0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
        0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2};
    uint32_t w[64];
    for (uint32_t i = 0; i < 16; ++i)
        w[i] = ((uint32_t)p[4*i]<<24)|((uint32_t)p[4*i+1]<<16)|((uint32_t)p[4*i+2]<<8)|p[4*i+3];
    for (uint32_t i = 16; i < 64; ++i)
        w[i] = w[i-16]+(csnd_sha_rr(w[i-15],7)^csnd_sha_rr(w[i-15],18)^(w[i-15]>>3))+w[i-7]+
               (csnd_sha_rr(w[i-2],17)^csnd_sha_rr(w[i-2],19)^(w[i-2]>>10));
    uint32_t a=s->h[0],b=s->h[1],c=s->h[2],d=s->h[3],e=s->h[4],f=s->h[5],g=s->h[6],h=s->h[7];
    for (uint32_t i = 0; i < 64; ++i) {
        uint32_t t=h+(csnd_sha_rr(e,6)^csnd_sha_rr(e,11)^csnd_sha_rr(e,25))+((e&f)^((~e)&g))+k[i]+w[i];
        uint32_t v=(csnd_sha_rr(a,2)^csnd_sha_rr(a,13)^csnd_sha_rr(a,22))+((a&b)^(a&c)^(b&c));
        h=g;g=f;f=e;e=d+t;d=c;c=b;b=a;a=t+v;
    }
    s->h[0]+=a;s->h[1]+=b;s->h[2]+=c;s->h[3]+=d;s->h[4]+=e;s->h[5]+=f;s->h[6]+=g;s->h[7]+=h;
}
static void csnd_sha_init(CsndSha256 *s) {
    static const uint32_t h[8] = {0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,
                                  0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19};
    for (uint32_t i = 0; i < 8; ++i) s->h[i] = h[i];
    s->bytes = 0; s->used = 0;
}
static void csnd_sha_add(CsndSha256 *s, const uint8_t *p, size_t n) {
    s->bytes += n;
    while (n) {
        size_t count = 64-s->used; if (count > n) count = n;
        for (size_t i = 0; i < count; ++i) s->block[s->used+i] = p[i];
        s->used += (uint32_t)count; p += count; n -= count;
        if (s->used == 64) { csnd_sha_block(s, s->block); s->used = 0; }
    }
}
static void csnd_sha_end(CsndSha256 *s, uint8_t *out) {
    uint64_t bits = s->bytes*8; uint8_t pad[64] = {0x80};
    size_t n = s->used < 56 ? 56-s->used : 120-s->used;
    csnd_sha_add(s, pad, n);
    uint8_t tail[8]; for (uint32_t i = 0; i < 8; ++i) tail[7-i] = (uint8_t)(bits>>(i*8));
    csnd_sha_add(s, tail, 8);
    for (uint32_t i = 0; i < 8; ++i)
        for (uint32_t j = 0; j < 4; ++j) out[4*i+j] = (uint8_t)(s->h[i]>>(24-8*j));
}

#endif
