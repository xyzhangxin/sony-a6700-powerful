/* Freestanding AArch64 SHA-512 + RFC 8032 Ed25519 signature verification.
 * Public-domain / TweetNaCl-derived field & Edwards curve arithmetic.
 * Zero libc/heap/SIMD requirements (-mgeneral-regs-only -ffreestanding safe).
 */
#ifndef PB_ED25519_H
#define PB_ED25519_H

#include "pb_format.h"

/* ---- SHA-512 ---- */
struct pb_sha512 {
    u64 h[8];
    u64 len_lo;
    u64 len_hi;
    u8  buf[128];
    u32 idx;
};

static inline u64 s512_rotr(u64 x, u32 n) { return (x >> n) | (x << (64u - n)); }

static inline u64 s512_be64(const u8 *p) {
    return ((u64)p[0] << 56) | ((u64)p[1] << 48) | ((u64)p[2] << 40) | ((u64)p[3] << 32) |
           ((u64)p[4] << 24) | ((u64)p[5] << 16) | ((u64)p[6] << 8)  | (u64)p[7];
}

static inline void s512_put_be64(u8 *p, u64 v) {
    for (u32 i = 0; i < 8; ++i) p[i] = (u8)(v >> (56u - i * 8u));
}

static const u64 s512_k[80] = {
    0x428a2f98d728ae22ULL, 0x7137449123ef65cdULL, 0xb5c0fbcfec4d3b2fULL, 0xe9b5dba58189dbbcULL,
    0x3956c25bf348b538ULL, 0x59f111f1b605d019ULL, 0x923f82a4af194f9bULL, 0xab1c5ed5da6d8118ULL,
    0xd807aa98a3030242ULL, 0x12835b0145706fbeULL, 0x243185be4ee4b28cULL, 0x550c7dc3d5ffb4e2ULL,
    0x72be5d74f27b896fULL, 0x80deb1fe3b1696b1ULL, 0x9bdc06a725c71235ULL, 0xc19bf174cf692694ULL,
    0xe49b69c19ef14ad2ULL, 0xefbe4786384f25e3ULL, 0x0fc19dc68b8cd5b5ULL, 0x240ca1cc77ac9c65ULL,
    0x2de92c6f592b0275ULL, 0x4a7484aa6ea6e483ULL, 0x5cb0a9dcbd41fbd4ULL, 0x76f988da831153b5ULL,
    0x983e5152ee66dfabULL, 0xa831c66d2db43210ULL, 0xb00327c898fb213fULL, 0xbf597fc7beef0ee4ULL,
    0xc6e00bf33da88fc2ULL, 0xd5a79147930aa725ULL, 0x06ca6351e003826fULL, 0x142929670a0e6e70ULL,
    0x27b70a8546d22ffcULL, 0x2e1b21385c26c926ULL, 0x4d2c6dfc5ac42aedULL, 0x53380d139d95b3dfULL,
    0x650a73548baf63deULL, 0x766a0abb3c77b2a8ULL, 0x81c2c92e47edaee6ULL, 0x92722c851482353bULL,
    0xa2bfe8a14cf10364ULL, 0xa81a664bbc423001ULL, 0xc24b8b70d0f89791ULL, 0xc76c51a30654be30ULL,
    0xd192e819d6ef5218ULL, 0xd69906245565a910ULL, 0xf40e35855771202aULL, 0x106aa07032bbd1b8ULL,
    0x19a4c116b8d2d0c8ULL, 0x1e376c085141ab53ULL, 0x2748774cdf8eeb99ULL, 0x34b0bcb5e19b48a8ULL,
    0x391c0cb3c5c95a63ULL, 0x4ed8aa4ae3418acbULL, 0x5b9cca4f7763e373ULL, 0x682e6ff3d6b2b8a3ULL,
    0x748f82ee5defb2fcULL, 0x78a5636f43172f60ULL, 0x84c87814a1f0ab72ULL, 0x8cc702081a6439ecULL,
    0x90befffa23631e28ULL, 0xa4506cebde82bde9ULL, 0xbef9a3f7b2c67915ULL, 0xc67178f2e372532bULL,
    0xca273eceea26619cULL, 0xd186b8c721c0c207ULL, 0xeada7dd6cde0eb1eULL, 0xf57d4f7fee6ed178ULL,
    0x06f067aa72176fbaULL, 0x0a637dc5a2c898a6ULL, 0x113f9804bef90daeULL, 0x1b710b35131c471bULL,
    0x28db77f523047d84ULL, 0x32caab7b40c72493ULL, 0x3c9ebe0a15c9bebcULL, 0x431d67c49c100d4cULL,
    0x4cc5d4becb3e42b6ULL, 0x597f299cfc657e2aULL, 0x5fcb6fab3ad6faecULL, 0x6c44198c4a475817ULL
};

static void s512_compress(struct pb_sha512 *s, const u8 blk[128]) {
    u64 w[80];
    for (u32 i = 0; i < 16; ++i) w[i] = s512_be64(blk + i * 8u);
    for (u32 i = 16; i < 80; ++i) {
        u64 s0 = s512_rotr(w[i - 15], 1) ^ s512_rotr(w[i - 15], 8) ^ (w[i - 15] >> 7);
        u64 s1 = s512_rotr(w[i - 2], 19) ^ s512_rotr(w[i - 2], 61) ^ (w[i - 2] >> 6);
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    u64 a = s->h[0], b = s->h[1], c = s->h[2], d = s->h[3];
    u64 e = s->h[4], f = s->h[5], g = s->h[6], h = s->h[7];
    for (u32 i = 0; i < 80; ++i) {
        u64 S1 = s512_rotr(e, 14) ^ s512_rotr(e, 18) ^ s512_rotr(e, 41);
        u64 ch = (e & f) ^ ((~e) & g);
        u64 t1 = h + S1 + ch + s512_k[i] + w[i];
        u64 S0 = s512_rotr(a, 28) ^ s512_rotr(a, 34) ^ s512_rotr(a, 39);
        u64 maj = (a & b) ^ (a & c) ^ (b & c);
        u64 t2 = S0 + maj;
        h = g; g = f; f = e; e = d + t1;
        d = c; c = b; b = a; a = t1 + t2;
    }
    s->h[0] += a; s->h[1] += b; s->h[2] += c; s->h[3] += d;
    s->h[4] += e; s->h[5] += f; s->h[6] += g; s->h[7] += h;
}

static void pb_sha512_init(struct pb_sha512 *s) {
    s->h[0] = 0x6a09e667f3bcc908ULL; s->h[1] = 0xbb67ae8584caa73bULL;
    s->h[2] = 0x3c6ef372fe94f82bULL; s->h[3] = 0xa54ff53a5f1d36f1ULL;
    s->h[4] = 0x510e527fade682d1ULL; s->h[5] = 0x9b05688c2b3e6c1fULL;
    s->h[6] = 0x1f83d9abfb41bd6bULL; s->h[7] = 0x5be0cd19137e2179ULL;
    s->len_lo = 0; s->len_hi = 0; s->idx = 0;
}

static void pb_sha512_add(struct pb_sha512 *s, const u8 *p, u64 n) {
    u64 bits_lo = n << 3;
    u64 bits_hi = n >> 61;
    s->len_lo += bits_lo;
    if (s->len_lo < bits_lo) s->len_hi += 1;
    s->len_hi += bits_hi;
    while (n--) {
        s->buf[s->idx++] = *p++;
        if (s->idx == 128u) {
            s512_compress(s, s->buf);
            s->idx = 0;
        }
    }
}

static void pb_sha512_end(struct pb_sha512 *s, u8 out[64]) {
    s->buf[s->idx++] = 0x80u;
    if (s->idx > 112u) {
        while (s->idx < 128u) s->buf[s->idx++] = 0;
        s512_compress(s, s->buf);
        s->idx = 0;
    }
    while (s->idx < 112u) s->buf[s->idx++] = 0;
    s512_put_be64(s->buf + 112, s->len_hi);
    s512_put_be64(s->buf + 120, s->len_lo);
    s512_compress(s, s->buf);
    for (u32 i = 0; i < 8; ++i) s512_put_be64(out + i * 8u, s->h[i]);
}

/* ---- Field GF(2^255 - 19) using 16 x 16-bit limbs (TweetNaCl style) ---- */
typedef i64 pb_gf[16];

static const pb_gf ed_gf0 = {0};
static const pb_gf ed_gf1 = {1};
static const pb_gf ed_D  = {0x78a3, 0x1359, 0x4dca, 0x75eb, 0xd8ab, 0x4141, 0x0a4d, 0x0070,
                             0xe898, 0x7779, 0x4079, 0x8cc7, 0xfe73, 0x2b6f, 0x6cee, 0x5203};
static const pb_gf ed_D2 = {0xf159, 0x26b2, 0x9b94, 0xebd6, 0xb156, 0x8283, 0x149a, 0x00e0,
                             0xd130, 0xeef3, 0x80f2, 0x198e, 0xfce7, 0x56df, 0xd9dc, 0x2406};
static const pb_gf ed_X  = {0xd51a, 0x8f25, 0x2d60, 0xc956, 0xa7b2, 0x9525, 0xc760, 0x692c,
                             0xdc5c, 0xfdd6, 0xe231, 0xc0a4, 0x53fe, 0xcd6e, 0x36d3, 0x2169};
static const pb_gf ed_Y  = {0x6658, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666,
                             0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666, 0x6666};
static const pb_gf ed_I  = {0xa0b0, 0x4a0e, 0x1b27, 0xc4ee, 0xe478, 0xad2f, 0x1806, 0x2f43,
                             0xd7a7, 0x3dfb, 0x0099, 0x2b4d, 0xdf0b, 0x4fc1, 0x2480, 0x2b83};

static const u64 ed_L[32] = {
    0xed, 0xd3, 0xf5, 0x5c, 0x1a, 0x63, 0x12, 0x58,
    0xd6, 0x9c, 0xf7, 0xa2, 0xde, 0xf9, 0xde, 0x14,
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0x10
};

static void ed_set25519(pb_gf r, const pb_gf a) {
    for (int i = 0; i < 16; ++i) r[i] = a[i];
}

static void ed_car25519(pb_gf o) {
    for (int i = 0; i < 16; ++i) {
        o[i] += (1LL << 16);
        i64 c = o[i] >> 16;
        o[(i + 1) * (i < 15)] += c - 1 + 37 * (c - 1) * (i == 15);
        o[i] -= c << 16;
    }
}

static void ed_sel25519(pb_gf p, pb_gf q, int b) {
    i64 c = ~(b - 1);
    for (int i = 0; i < 16; ++i) {
        i64 t = c & (p[i] ^ q[i]);
        p[i] ^= t;
        q[i] ^= t;
    }
}

static void ed_A(pb_gf o, const pb_gf a, const pb_gf b) {
    for (int i = 0; i < 16; ++i) o[i] = a[i] + b[i];
}

static void ed_Z(pb_gf o, const pb_gf a, const pb_gf b) {
    for (int i = 0; i < 16; ++i) o[i] = a[i] - b[i];
}

static void ed_M(pb_gf o, const pb_gf a, const pb_gf b) {
    i64 t[31];
    for (int i = 0; i < 31; ++i) t[i] = 0;
    for (int i = 0; i < 16; ++i)
        for (int j = 0; j < 16; ++j)
            t[i + j] += a[i] * b[j];
    for (int i = 0; i < 15; ++i) t[i] += 38 * t[i + 16];
    for (int i = 0; i < 16; ++i) o[i] = t[i];
    ed_car25519(o);
    ed_car25519(o);
}

static void ed_S(pb_gf o, const pb_gf a) { ed_M(o, a, a); }

static void ed_inv25519(pb_gf o, const pb_gf i) {
    pb_gf c;
    ed_set25519(c, i);
    for (int a = 253; a >= 0; --a) {
        ed_S(c, c);
        if (a != 2 && a != 4) ed_M(c, c, i);
    }
    ed_set25519(o, c);
}

static void ed_pow2523(pb_gf o, const pb_gf i) {
    pb_gf c;
    ed_set25519(c, i);
    for (int a = 250; a >= 0; --a) {
        ed_S(c, c);
        if (a != 1) ed_M(c, c, i);
    }
    ed_set25519(o, c);
}

static void ed_pack25519(u8 o[32], const pb_gf n) {
    pb_gf m, t;
    for (int i = 0; i < 16; ++i) t[i] = n[i];
    ed_car25519(t); ed_car25519(t); ed_car25519(t);
    for (int j = 0; j < 2; ++j) {
        m[0] = t[0] - 0xffed;
        for (int i = 1; i < 15; ++i) {
            m[i] = t[i] - 0xffff - ((m[i - 1] >> 16) & 1);
            m[i - 1] &= 0xffff;
        }
        m[15] = t[15] - 0x7fff - ((m[14] >> 16) & 1);
        int b = (int)((m[15] >> 16) & 1);
        m[14] &= 0xffff;
        ed_sel25519(t, m, 1 - b);
    }
    for (int i = 0; i < 16; ++i) {
        o[2 * i]     = (u8)(t[i] & 0xff);
        o[2 * i + 1] = (u8)(t[i] >> 8);
    }
}

static void ed_unpack25519(pb_gf o, const u8 n[32]) {
    for (int i = 0; i < 16; ++i) o[i] = (i64)n[2 * i] + ((i64)n[2 * i + 1] << 8);
    o[15] &= 0x7fff;
}

static int ed_neq25519(const pb_gf a, const pb_gf b) {
    u8 c[32], d[32];
    ed_pack25519(c, a);
    ed_pack25519(d, b);
    u32 diff = 0;
    for (int i = 0; i < 32; ++i) diff |= (u32)(c[i] ^ d[i]);
    return diff != 0;
}

static u8 ed_par25519(const pb_gf a) {
    u8 d[32];
    ed_pack25519(d, a);
    return d[0] & 1u;
}

static void ed_add(pb_gf p[4], pb_gf q[4]) {
    pb_gf a, b, c, d, t, e, f, g, h;
    ed_Z(a, p[1], p[0]); ed_Z(t, q[1], q[0]); ed_M(a, a, t);
    ed_A(b, p[0], p[1]); ed_A(t, q[0], q[1]); ed_M(b, b, t);
    ed_M(c, p[3], q[3]); ed_M(c, c, ed_D2);
    ed_M(d, p[2], q[2]); ed_A(d, d, d);
    ed_Z(e, b, a); ed_Z(f, d, c); ed_A(g, d, c); ed_A(h, b, a);
    ed_M(p[0], e, f); ed_M(p[1], h, g); ed_M(p[2], g, f); ed_M(p[3], e, h);
}

static void ed_cswap(pb_gf p[4], pb_gf q[4], u8 b) {
    for (int i = 0; i < 4; ++i) ed_sel25519(p[i], q[i], b);
}

static void ed_scalarmult(pb_gf p[4], pb_gf q[4], const u8 s[32]) {
    ed_set25519(p[0], ed_gf0); ed_set25519(p[1], ed_gf1);
    ed_set25519(p[2], ed_gf1); ed_set25519(p[3], ed_gf0);
    for (int i = 255; i >= 0; --i) {
        u8 b = (s[i / 8] >> (i & 7)) & 1u;
        ed_cswap(p, q, b);
        ed_add(q, p);
        ed_add(p, p);
        ed_cswap(p, q, b);
    }
}

static void ed_scalarbase(pb_gf p[4], const u8 s[32]) {
    pb_gf q[4];
    ed_set25519(q[0], ed_X); ed_set25519(q[1], ed_Y);
    ed_set25519(q[2], ed_gf1); ed_M(q[3], ed_X, ed_Y);
    ed_scalarmult(p, q, s);
}

static void ed_pack_point(u8 r[32], pb_gf p[4]) {
    pb_gf tx, ty, zi;
    ed_inv25519(zi, p[2]);
    ed_M(tx, p[0], zi);
    ed_M(ty, p[1], zi);
    ed_pack25519(r, ty);
    r[31] ^= (u8)(ed_par25519(tx) << 7);
}

static int ed_unpackneg(pb_gf r[4], const u8 p[32]) {
    pb_gf t, chk, num, den, den2, den4, den6;
    ed_set25519(r[2], ed_gf1);
    ed_unpack25519(r[1], p);
    ed_S(num, r[1]);
    ed_M(den, num, ed_D);
    ed_Z(num, num, r[2]);
    ed_A(den, r[2], den);
    ed_S(den2, den);
    ed_S(den4, den2);
    ed_M(den6, den4, den2);
    ed_M(t, den6, num);
    ed_M(t, t, den);
    ed_pow2523(t, t);
    ed_M(t, t, num);
    ed_M(t, t, den);
    ed_M(t, t, den);
    ed_M(r[0], t, den);
    ed_S(chk, r[0]);
    ed_M(chk, chk, den);
    if (ed_neq25519(chk, num)) ed_M(r[0], r[0], ed_I);
    ed_S(chk, r[0]);
    ed_M(chk, chk, den);
    if (ed_neq25519(chk, num)) return -1;
    if (ed_par25519(r[0]) == (p[31] >> 7)) ed_Z(r[0], ed_gf0, r[0]);
    ed_M(r[3], r[0], r[1]);
    return 0;
}

static void ed_reduce(u8 r[64]) {
    i64 x[64];
    for (int i = 0; i < 64; ++i) x[i] = (i64)r[i];
    for (int i = 63; i >= 32; --i) {
        i64 carry = 0;
        for (int j = i - 32; j < i - 12; ++j) {
            x[j] += carry - 16 * x[i] * (i64)ed_L[j - (i - 32)];
            carry = (x[j] + 128) >> 8;
            x[j] -= carry << 8;
        }
        x[i - 12] += carry;
        x[i] = 0;
    }
    i64 carry = 0;
    for (int j = 0; j < 32; ++j) {
        x[j] += carry - (x[31] >> 4) * (i64)ed_L[j];
        carry = x[j] >> 8;
        x[j] &= 255;
    }
    for (int j = 0; j < 32; ++j) x[j] -= carry * (i64)ed_L[j];
    for (int i = 0; i < 32; ++i) {
        x[i + 1] += x[i] >> 8;
        r[i] = (u8)(x[i] & 255);
    }
}

/* Reject non-canonical S >= L (RFC 8032 malleability defense) */
static int ed_s_canonical(const u8 s[32]) {
    for (int i = 31; i >= 0; --i) {
        if ((u64)s[i] < ed_L[i]) return 1;
        if ((u64)s[i] > ed_L[i]) return 0;
    }
    return 0; /* s == L is non-canonical */
}

/* Returns 0 on valid RFC 8032 Ed25519 signature, negative on failure. */
static int pb_ed25519_verify(const u8 sig[64], const u8 *msg, u64 msg_len, const u8 pk[32]) {
    if (!sig || !msg || !pk) return -22;
    if (!ed_s_canonical(sig + 32)) return -74;
    pb_gf p[4], q[4];
    if (ed_unpackneg(q, pk)) return -74;

    struct pb_sha512 hctx;
    u8 h[64];
    pb_sha512_init(&hctx);
    pb_sha512_add(&hctx, sig, 32);
    pb_sha512_add(&hctx, pk, 32);
    pb_sha512_add(&hctx, msg, msg_len);
    pb_sha512_end(&hctx, h);
    ed_reduce(h);

    ed_scalarmult(p, q, h);
    ed_scalarbase(q, sig + 32);
    ed_add(p, q);
    u8 t[32];
    ed_pack_point(t, p);

    u32 diff = 0;
    for (int i = 0; i < 32; ++i) diff |= (u32)(t[i] ^ sig[i]);
    return diff == 0 ? 0 : -74;
}

#endif /* PB_ED25519_H */
