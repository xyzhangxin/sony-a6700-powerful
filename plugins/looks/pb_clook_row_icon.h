#ifndef PB_CLOOK_ROW_ICON_H
#define PB_CLOOK_ROW_ICON_H

#include "pb_look_format.h"

/* ILCE-6700 2.00, 70 x 35 menu sprites. These are independent numbered
 * resources, not the capture OSD or the unnumbered SH image. The UI owns
 * both input and output. Never retain the view, the row or any image pointer. */
#define PB_ROW_SPRITE_BYTES (80u * 35u * 2u)
#define PB_SHOOT_SPRITE_BYTES (64u * 30u * 2u)
#define PB_ROW_TABLE_BYTES (8u + 6u * (1u + PB_LOOK_ICON_BYTES))

/* Returns 1 for a new private sprite, 0 to keep the original. Inputs and
 * destination must be separate. Call with the current row on each bind,
 * including reused widgets. No changes to either source or global resources. */
static inline int pb_clook_draw_row(unsigned user, unsigned focused, uint32_t id,
        const uint8_t *table, size_t table_bytes,
        const uint8_t *original, size_t original_bytes, uint8_t *out, size_t capacity) {
    static const uint32_t crc[6][2] = {
        {0x5f631b4e, 0x960dc1a5}, {0xbb2365df, 0x5e2ae875},
        {0x074034f1, 0x7b7b2a45}, {0x3b0f480b, 0xb1501b1e},
        {0x3202c793, 0x46172f34}, {0xf29dafe7, 0xa013a741}
    };
    if (!user || user > 6 || focused > 1 || !table || !out || !original ||
        table_bytes != PB_ROW_TABLE_BYTES || original_bytes != PB_ROW_SPRITE_BYTES ||
        capacity < PB_ROW_SPRITE_BYTES ||
        id != (focused ? 0x020023b8u : 0x02002393u) + 4u * (user - 1u)) return 0;
    uintptr_t dst=(uintptr_t)out, src=(uintptr_t)original, rows=(uintptr_t)table;
    if ((dst >= src ? dst-src : src-dst) < PB_ROW_SPRITE_BYTES ||
        (dst >= rows ? dst-rows < table_bytes : rows-dst < PB_ROW_SPRITE_BYTES)) return 0;
    for (size_t i=0;i<8;++i) if (table[i] != (uint8_t)"PBROW001"[i]) return 0;
    const uint8_t *row = table + 8u + (user-1u)*(1u+PB_LOOK_ICON_BYTES);
    if ((row[0]!=1 && row[0]!=2) ||
        pb_look_crc32(original,original_bytes) != crc[user-1][focused]) return 0;

    /* The PB mask carries a frame for standalone use. The native frame,
     * number and modification mark already exist on the Sony sprite. */
    uint8_t ink[19][24] = {{0}};
    unsigned lo=255, hi=0;
    for (unsigned y=0;y<19;++y) for (unsigned x=0;x<24;++x) {
        unsigned sx,sy;
        if (row[0]==1) {
            if (x<3 || x>=21 || y<2 || y>=17) continue;
            sx=2+((x-3)*22+11)/18;
            sy=2+((y-2)*14+7)/15;
        } else {
            sx=(x*26+13)/24;
            sy=y;
        }
        unsigned v=row[1+sy*26+sx];
        ink[y][x]=(uint8_t)((v*15u+127u)/255u);
        if (ink[y][x]<lo) lo=ink[y][x];
        if (ink[y][x]>hi) hi=ink[y][x];
    }
    if (!hi || lo==hi) return 0;
    for (size_t i=0;i<original_bytes;++i) out[i]=original[i];
    /* Match FL23's little-endian RGBA4444 surface. A one-pixel dark
     * outline keeps the letters readable over a live image. */
    for (unsigned y=0;y<19;++y) for (unsigned x=0;x<24;++x) {
        unsigned a=ink[y][x], edge=a;
        for (unsigned j=(y?y-1:0); j<=y+1 && j<19; ++j)
            for (unsigned i=(x?x-1:0); i<=x+1 && i<24; ++i)
                if (ink[j][i]>edge) edge=ink[j][i];
        unsigned r=(13*a+7)/15, g=focused?(6*a+7)/15:r, b=focused?(3*a+7)/15:r;
        size_t pos=2*((10+y)*80+26+x);
        out[pos]=(uint8_t)((b<<4)|edge);
        out[pos+1]=(uint8_t)((r<<4)|g);
    }
    return 1;
}

/* ILCE-6700 2.00, 58 x 30 shooting OSD sprites (view_creative_look size_mode==1,
 * Bank 1 UXC 0x02003b95+4*u white, 0x02003bb4+4*u orange, stride 128B = 64 px).
 * Preserves Sony's native 1..6 badge, border, top-right sparkle and shadow;
 * replaces only the 22 x 16 inner label box (x=22..43, y=8..23). */
static inline int pb_clook_draw_shoot_row(unsigned user, unsigned focused, uint32_t id,
        const uint8_t *table, size_t table_bytes,
        const uint8_t *original, size_t original_bytes, uint8_t *out, size_t capacity) {
    static const uint32_t crc[6][2] = {
        {0x2d88f8bfu, 0x9c4aa31au}, {0x19f057f8u, 0x1fbc8061u},
        {0x41fa0ea3u, 0xb9108e56u}, {0x24c9db62u, 0x88f45af1u},
        {0x4b7504a3u, 0xa524bc32u}, {0xed7b8db7u, 0xf384c714u}
    };
    if (!user || user > 6 || focused > 1 || !table || !out || !original ||
        table_bytes != PB_ROW_TABLE_BYTES || original_bytes != PB_SHOOT_SPRITE_BYTES ||
        capacity < PB_SHOOT_SPRITE_BYTES ||
        id != (focused ? 0x02003bb4u : 0x02003b95u) + 4u * (user - 1u)) return 0;
    uintptr_t dst=(uintptr_t)out, src=(uintptr_t)original, rows=(uintptr_t)table;
    if ((dst >= src ? dst-src : src-dst) < PB_SHOOT_SPRITE_BYTES ||
        (dst >= rows ? dst-rows < table_bytes : rows-dst < PB_SHOOT_SPRITE_BYTES)) return 0;
    for (size_t i=0;i<8;++i) if (table[i] != (uint8_t)"PBROW001"[i]) return 0;
    const uint8_t *row = table + 8u + (user-1u)*(1u+PB_LOOK_ICON_BYTES);
    if ((row[0]!=1 && row[0]!=2) ||
        pb_look_crc32(original,original_bytes) != crc[user-1][focused]) return 0;

    unsigned fits_1to1 = 0u;
    if (row[0] == 2) {
        unsigned x0 = 26u, x1 = 0u, y0 = 19u, y1 = 0u;
        for (unsigned sy = 0u; sy < 19u; ++sy) {
            for (unsigned sx = 0u; sx < 26u; ++sx) {
                if (row[1u + sy * 26u + sx]) {
                    if (sx < x0) x0 = sx;
                    if (sx > x1) x1 = sx;
                    if (sy < y0) y0 = sy;
                    if (sy > y1) y1 = sy;
                }
            }
        }
        if (x0 <= x1 && x0 >= 2u && x1 < 24u && y0 >= 1u && y1 < 17u) fits_1to1 = 1u;
    }

    uint8_t ink[16][22] = {{0}};
    unsigned lo = 255u, hi = 0u;
    for (unsigned y = 0u; y < 16u; ++y) {
        for (unsigned x = 0u; x < 22u; ++x) {
            unsigned v = 0u;
            if (row[0] == 1) {
                if (x >= 3u && x < 19u && y >= 2u && y < 14u) {
                    unsigned sx = 2u + ((x - 3u) * 22u + 8u) / 16u;
                    unsigned sy = 2u + ((y - 2u) * 14u + 6u) / 12u;
                    v = row[1u + sy * 26u + sx];
                }
            } else if (fits_1to1) {
                v = row[1u + (y + 1u) * 26u + (x + 2u)];
            } else {
                unsigned sy0 = y * 19u, sy1 = (y + 1u) * 19u;
                unsigned sx0 = x * 26u, sx1 = (x + 1u) * 26u;
                unsigned acc = 0u, wt = 0u;
                for (unsigned sy = sy0 / 16u; sy < 19u && sy * 16u < sy1; ++sy) {
                    unsigned lo_y = sy * 16u > sy0 ? sy * 16u : sy0;
                    unsigned hi_y = (sy + 1u) * 16u < sy1 ? (sy + 1u) * 16u : sy1;
                    unsigned wy = hi_y - lo_y;
                    for (unsigned sx = sx0 / 22u; sx < 26u && sx * 22u < sx1; ++sx) {
                        unsigned lo_x = sx * 22u > sx0 ? sx * 22u : sx0;
                        unsigned hi_x = (sx + 1u) * 22u < sx1 ? (sx + 1u) * 22u : sx1;
                        unsigned wx = hi_x - lo_x;
                        unsigned wxy = wx * wy;
                        acc += (unsigned)row[1u + sy * 26u + sx] * wxy;
                        wt += wxy;
                    }
                }
                v = wt ? (acc + wt / 2u) / wt : 0u;
            }
            ink[y][x] = (uint8_t)((v * 15u + 127u) / 255u);
            if (ink[y][x] < lo) lo = ink[y][x];
            if (ink[y][x] > hi) hi = ink[y][x];
        }
    }
    if (!hi || lo == hi) return 0;
    for (size_t i = 0u; i < original_bytes; ++i) out[i] = original[i];
    /* Match Sony's 58x30 shooting OSD RGBA4444 palette: white=0xaaaf,
     * orange=0xa50f, with a 1-pixel dark outline for live-view contrast. */
    for (unsigned y = 0u; y < 16u; ++y) {
        for (unsigned x = 0u; x < 22u; ++x) {
            unsigned a = ink[y][x], edge = a;
            for (unsigned j = (y ? y - 1u : 0u); j <= y + 1u && j < 16u; ++j)
                for (unsigned i = (x ? x - 1u : 0u); i <= x + 1u && i < 22u; ++i)
                    if (ink[j][i] > edge) edge = ink[j][i];
            unsigned r = (10u * a + 7u) / 15u;
            unsigned g = focused ? (5u * a + 7u) / 15u : r;
            unsigned b = focused ? 0u : r;
            size_t pos = 2u * ((8u + y) * 64u + 22u + x);
            out[pos] = (uint8_t)((b << 4) | edge);
            out[pos + 1u] = (uint8_t)((r << 4) | g);
        }
    }
    return 1;
}
#endif
