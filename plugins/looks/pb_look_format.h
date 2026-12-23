/* PowerBox Custom Creative Look Binary Format & CP DMM Bank Layout (A6700 FW 2.00).
 *
 * Shared freestanding C contract used by:
 *   - PowerBox AP asset validator & DMM bank assembler (AArch64)
 *   - Shared CP 4-stage Creative Look router (ARMv7 Thumb-2)
 *   - Offline Python/WASM look toolchain (a6700_look_toolchain.py)
 */
#ifndef PB_LOOK_FORMAT_H
#define PB_LOOK_FORMAT_H

#include <stdint.h>
#include <stddef.h>

/* ---- Fixed 10 Independent Custom Creative Look Slot Topology ---- */
#define PB_CLOOK_STOCK_COUNT        17u   /* 0..9 standard, 10..15 custom 1..6, 16 placeholder */
#define PB_CLOOK_FL23_FIRST         17u   /* 17=FL2, 18=FL3 */
#define PB_CLOOK_FL23_COUNT         2u
#define PB_CLOOK_CUSTOM_FIRST       19u   /* 19..28 = 10 independent custom look slots */
#define PB_CLOOK_CUSTOM_SLOTS       10u
#define PB_CLOOK_TOTAL_LEAVES       (PB_CLOOK_STOCK_COUNT + PB_CLOOK_FL23_COUNT + PB_CLOOK_CUSTOM_SLOTS) /* 29 <= 96 */

/* CP Mode / CC / Gamma Allocations (zero collision with stock or FL23) */
#define PB_CLOOK_CP_MODE_FL2        19u
#define PB_CLOOK_CP_MODE_FL3        20u
#define PB_CLOOK_CP_MODE_BASE       240u  /* 240..249 -> custom slots 0..9 */

#define PB_CLOOK_CC_FL23_BASE       55u   /* 55..58 */
#define PB_CLOOK_CC_STILL_BASE      59u   /* 59..68 */
#define PB_CLOOK_CC_MOVIE_BASE      69u   /* 69..78 */

#define PB_CLOOK_GAMMA_STOCK_ROWS   47u   /* 0..46 (curve_table 0x10d8674, 28B/row) */
#define PB_CLOOK_GAMMA_FL23_BASE    47u   /* 47..50 */
#define PB_CLOOK_GAMMA_CUSTOM_BASE  51u   /* 51..70 (2 rows/slot: still + movie) */
#define PB_CLOOK_GAMMA_TOTAL_ROWS   71u

/* ---- Four-Stage Native Payload Dimensions ---- */
#define PB_LOOK_GRID_BYTES          1215u /* 5x9x9x3 signed-7 planar */
#define PB_LOOK_MATRIX_BYTES        576u  /* 3 banks * 16 axes * 6 int16 */
#define PB_LOOK_CHROMA_BYTES        64u   /* 3 banks * 8 int16 (48B) + 16B pad */
#define PB_LOOK_GAMMA_COLS          7u
#define PB_LOOK_GAMMA_COL_BYTES     576u
#define PB_LOOK_GAMMA_ROW_BYTES     (PB_LOOK_GAMMA_COLS * PB_LOOK_GAMMA_COL_BYTES) /* 4032B */
#define PB_LOOK_ICON_W              26u
#define PB_LOOK_ICON_H              19u
#define PB_LOOK_ICON_BYTES          (PB_LOOK_ICON_W * PB_LOOK_ICON_H) /* 494B */

/* ---- .pblook Pure-Data File Format (PBLF0001) ---- */
#define PB_LOOK_FILE_MAGIC_LO       0x464C4250u /* "PBLF" */
#define PB_LOOK_FILE_MAGIC_HI       0x31303030u /* "0001" */
#define PB_LOOK_FILE_VER            1u  /* existing device assets */
#define PB_LOOK_CATALOG_VER         2u  /* same offsets + trailing UTF-8 description */
#define PB_LOOK_DESC_MAX           240u

#define PB_LOOK_SRC_NATIVE_A6700    1u
#define PB_LOOK_SRC_CUBE_FIT        2u
#define PB_LOOK_SRC_DCP_FIT         3u
#define PB_LOOK_SRC_A7C2_APPROX     4u
#define PB_LOOK_SRC_HALD_FIT        5u

#define PB_LOOK_F_HAS_GRID          (1u << 0)
#define PB_LOOK_F_HAS_MATRIX        (1u << 1)
#define PB_LOOK_F_HAS_CHROMA        (1u << 2)
#define PB_LOOK_F_HAS_GAMMA         (1u << 3)
#define PB_LOOK_F_HAS_ICON          (1u << 4)

struct pb_look_file_hdr {
    uint8_t  magic[8];          /* "PBLF0001" */
    uint32_t version;           /* 1 */
    uint32_t flags;             /* PB_LOOK_F_* */
    uint32_t source_kind;       /* PB_LOOK_SRC_* */
    uint32_t total_bytes;       /* exact file byte length */
    uint32_t payload_crc32;     /* CRC-32 of bytes [64 .. total_bytes) */
    uint32_t reserved0;
    char     target_model[16];  /* "ILCE-6700" */
    char     target_fw[16];     /* "2.00" */
};

struct pb_look_meta {
    char     name_utf8[64];     /* 1..63 UTF-8 bytes, NUL-terminated */
    char     short_label[8];    /* 1..4 ASCII/UTF-8 icon glyph label */
    char     makernote_tag[16]; /* e.g. "PBL01_NC" for RAW/LrC matching */
    uint8_t  look_id_sha16[16]; /* first 16 bytes of logical look SHA-256 */
    uint32_t delta_e00_q100;    /* mean DE00 * 100 (0 = unmeasured) */
    uint32_t icon_bytes;        /* 0 or PB_LOOK_ICON_BYTES (494) */
    uint8_t  reserved[16];
};

/* Fixed 4-stage payload immediately following meta + icon (total 10,559B) */
struct pb_look_payload {
    uint8_t  grid_5x9x9[PB_LOOK_GRID_BYTES];            /* 1,215B */
    uint8_t  pad0;                                      /* align to 2B */
    int16_t  matrix_still[3 * 16 * 6];                  /* 576B */
    int16_t  matrix_movie[3 * 16 * 6];                  /* 576B */
    int16_t  chroma_still[32];                          /* 64B (24 active + 8 pad) */
    int16_t  chroma_movie[32];                          /* 64B */
    uint8_t  gamma_still[PB_LOOK_GAMMA_ROW_BYTES];      /* 4,032B (7 x 576B) */
    uint8_t  gamma_movie[PB_LOOK_GAMMA_ROW_BYTES];      /* 4,032B (7 x 576B) */
};

/* ---- CP DMM A/B Bank Binary Format (PBLK0001, 256 KiB per bank) ---- */
#define PB_LOOK_BANK_MAGIC_LO       0x4B4C4250u /* "PBLK" */
#define PB_LOOK_BANK_MAGIC_HI       0x31303030u /* "0001" */
#define PB_LOOK_BANK_BYTES          0x40000u    /* 256 KiB */
#define PB_LOOK_BANK_GAMMA_OFF      0x0040u     /* 71 * 28B = 1,988B */
#define PB_LOOK_BANK_DIR_OFF        0x0840u     /* 10 * 32B = 320B */
#define PB_LOOK_BANK_SLOTS_OFF      0x1000u
#define PB_LOOK_BANK_SLOT_STRIDE    0x3800u     /* 14,336B/slot * 10 = 143,360B */

struct pb_look_bank_hdr {
    uint8_t  magic[8];          /* "PBLK0001" */
    uint32_t version;           /* 1 */
    uint32_t slot_count;        /* 10 */
    uint32_t active_mask;       /* bit 0..9 */
    uint32_t bank_generation;   /* monotonically incremented on every publish */
    uint32_t crc32;             /* CRC-32 of bytes [0x40 .. used_end) */
    uint32_t reserved[9];
};

struct pb_look_slot_dir {
    uint32_t flags;             /* bit0=enabled, bit1=grid, bit2=matrix, bit3=chroma, bit4=gamma */
    uint32_t grid_va;
    uint32_t matrix_still_va;
    uint32_t matrix_movie_va;
    uint32_t chroma_still_va;
    uint32_t chroma_movie_va;
    uint32_t gamma_still_row;
    uint32_t gamma_movie_row;
};

/* Shared CP RW Control Block at 0x110000 */
struct pb_clook_cp_state {
    uint32_t publish_seq;       /* seqlock: even=stable, odd=AP updating */
    uint32_t active_bank_va;    /* 0, 0x37B80000 (Bank A), or 0x37BC0000 (Bank B) */
    uint64_t published_epoch;   /* AP boot_generation that published active_bank_va */
    uint64_t current_epoch;     /* CP boot_generation witness */
    uint32_t frame_bank_va;     /* latched once at 0x73a666 per-frame entry */
    uint32_t frame_bank_gen;    /* latched bank_generation */
    uint32_t last_applied_gen;  /* previous frame's generation (for same-slot hot-swap) */
    uint32_t fl23_enabled;      /* 1 when FL23 fixed records active */
    uint32_t fl23_matrix_va;    /* base of 4 FL23 matrix records (stride 576B) */
    uint32_t fl23_chroma_va;    /* base of 4 FL23 chroma records (stride 64B) */
};

/* Compile-time ABI checks */
_Static_assert(sizeof(struct pb_look_file_hdr) == 64u, "pb_look_file_hdr must be 64B");
_Static_assert(sizeof(struct pb_look_meta) == 128u, "pb_look_meta must be 128B");
_Static_assert(sizeof(struct pb_look_payload) == 10560u, "pb_look_payload must be 10560B");
_Static_assert(sizeof(struct pb_look_bank_hdr) == 64u, "pb_look_bank_hdr must be 64B");
_Static_assert(sizeof(struct pb_look_slot_dir) == 32u, "pb_look_slot_dir must be 32B");
_Static_assert(sizeof(struct pb_clook_cp_state) == 48u, "pb_clook_cp_state must be 48B");

static inline uint32_t pb_look_crc32(const uint8_t *data, size_t len) {
    uint32_t crc = 0xFFFFFFFFu;
    for (size_t i = 0; i < len; ++i) {
        crc ^= (uint32_t)data[i];
        for (int b = 0; b < 8; ++b) {
            uint32_t mask = (uint32_t)-(int32_t)(crc & 1u);
            crc = (crc >> 1) ^ (0xEDB88320u & mask);
        }
    }
    return ~crc;
}

static inline int pb_look_streq_n(const char *a, const char *b, size_t maxn) {
    for (size_t i = 0; i < maxn; ++i) {
        if (a[i] != b[i]) return 0;
        if (a[i] == '\0') return 1;
    }
    return 1;
}

/* Strict on-camera validator for uploaded .pblook pure-data assets.
 * Returns 0 on valid file, negative errno on rejection. Never runs heavy math. */
/* PBLF v2 is opt-in for new readers. The filename, look ID and all color
 * table offsets are unchanged. The description occupies the exact remainder
 * of the CRC-covered body, no padding or terminator. */
static inline int pb_look_text_valid(const uint8_t *s, size_t n, int need_han) {
    int han=0, visible=0;
    for (size_t i=0; i<n;) {
        uint32_t c=s[i++], min=0, count=0;
        if (c<128u) {}
        else if (c>=194u && c<=223u) { c&=31; min=128; count=1; }
        else if (c>=224u && c<=239u) { c&=15; min=2048; count=2; }
        else if (c>=240u && c<=244u) { c&=7; min=65536; count=3; }
        else return 0;
        if (count>n-i) return 0;
        for (uint32_t j=0;j<count;j++) {
            if ((s[i]&192)!=128) return 0;
            c=(c<<6)|(s[i++]&63);
        }
        if (c<min || c>0x10ffff || (c>=0xd800 && c<=0xdfff) ||
            c<32 || (c>=127 && c<=159) || (c>=0x200b && c<=0x200f) ||
            (c>=0x2028 && c<=0x202e) || (c>=0x2060 && c<=0x206f) || c==0xfeff) return 0;
        if ((c>=0x3400 && c<=0x4dbf) || (c>=0x4e00 && c<=0x9fff) ||
            (c>=0x20000 && c<=0x2fa1f)) han=1;
        if (c!=32 && c!=160 && c!=0x1680 && (c<0x2000 || c>0x200a) &&
            c!=0x202f && c!=0x205f && c!=0x3000) visible=1;
    }
    return visible && (!need_han || han);
}
static inline int pb_look_catalog_valid(const struct pb_look_meta *m, size_t nlen,
                                        const uint8_t *icon, const uint8_t *desc, size_t n) {
    if (!icon || !n || n>PB_LOOK_DESC_MAX ||
        !pb_look_text_valid((const uint8_t *)m->name_utf8,nlen,1) ||
        !pb_look_text_valid(desc,n,0)) return 0;
    size_t k=0;
    while (k<sizeof m->short_label && m->short_label[k]) {
        uint8_t c=(uint8_t)m->short_label[k++];
        if (!((c>='A' && c<='Z') || (c>='0' && c<='9') ||
              (k>1 && (c=='+' || c=='=' || c=='-')))) return 0;
    }
    if (!k || k>4) return 0;
    for (size_t i=1;i<PB_LOOK_ICON_BYTES;i++) if (icon[i]!=icon[0]) return 1;
    return 0;
}

static inline long pb_look_validate(const uint8_t *buf, size_t len,
                                    const struct pb_look_file_hdr **out_hdr,
                                    const struct pb_look_meta **out_meta,
                                    const uint8_t **out_icon,
                                    const struct pb_look_payload **out_payload) {
    if (!buf || len < sizeof(struct pb_look_file_hdr) + sizeof(struct pb_look_meta) + sizeof(struct pb_look_payload)) {
        return -22;
    }
    const struct pb_look_file_hdr *hdr = (const struct pb_look_file_hdr *)buf;
    static const uint8_t magic[8] = {'P','B','L','F','0','0','0','1'};
    for (int i = 0; i < 8; ++i) {
        if (hdr->magic[i] != magic[i]) return -22;
    }
    if (hdr->total_bytes != len) return -22;
#ifdef PB_LOOK_CATALOG_READER
    if (hdr->version!=PB_LOOK_FILE_VER && hdr->version!=PB_LOOK_CATALOG_VER) return -22;
#else
    if (hdr->version!=PB_LOOK_FILE_VER) return -22;
#endif
    if (!pb_look_streq_n(hdr->target_model, "ILCE-6700", 16u)) return -22;
    if (!pb_look_streq_n(hdr->target_fw, "2.00", 16u)) return -22;

    const struct pb_look_meta *meta = (const struct pb_look_meta *)(buf + sizeof(*hdr));
    /* Name must be 1..63 UTF-8 bytes without ASCII control characters */
    size_t nlen = 0;
    while (nlen < 64u && meta->name_utf8[nlen] != '\0') {
        if ((uint8_t)meta->name_utf8[nlen] < 0x20u) return -22;
        ++nlen;
    }
    if (nlen == 0u || nlen >= 64u) return -22;

    /* Icon size consistency */
    if (hdr->flags & PB_LOOK_F_HAS_ICON) {
        if (meta->icon_bytes != PB_LOOK_ICON_BYTES) return -22;
    } else if (meta->icon_bytes != 0u) {
        return -22;
    }
    size_t expected_len = sizeof(*hdr) + sizeof(*meta) + meta->icon_bytes + sizeof(struct pb_look_payload);
#ifdef PB_LOOK_CATALOG_READER
    if (hdr->version==PB_LOOK_CATALOG_VER) {
        if (meta->icon_bytes!=PB_LOOK_ICON_BYTES || len<=expected_len ||
            len-expected_len>PB_LOOK_DESC_MAX ||
            (hdr->flags & 31u)!=31u) return -22;
    } else
#endif
    if (expected_len != len) return -22;

    /* Integrity CRC-32 over everything after header */
    uint32_t calc = pb_look_crc32(buf + sizeof(*hdr), len - sizeof(*hdr));
    if (calc != hdr->payload_crc32) return -74; /* EBADMSG */

    const uint8_t *icon = meta->icon_bytes ? (buf + sizeof(*hdr) + sizeof(*meta)) : NULL;
    const struct pb_look_payload *pl = (const struct pb_look_payload *)(
        buf + sizeof(*hdr) + sizeof(*meta) + meta->icon_bytes);

#ifdef PB_LOOK_CATALOG_READER
    if (hdr->version==PB_LOOK_CATALOG_VER &&
        !pb_look_catalog_valid(meta,nlen,icon,buf+expected_len,len-expected_len)) return -22;
#endif

    /* Validate signed-7 5x9x9 planar grid values (signed7 range -63..+63 => no 64..191) */
    if (hdr->flags & PB_LOOK_F_HAS_GRID) {
        for (size_t i = 0; i < PB_LOOK_GRID_BYTES; ++i) {
            uint8_t v = pl->grid_5x9x9[i];
            if (v >= 64u && v < 192u) return -34; /* ERANGE */
        }
    }

    /* Validate Gamma monotonicity on 129 u32 ordinates (0x000..0x203) per 576B column */
    if (hdr->flags & PB_LOOK_F_HAS_GAMMA) {
        for (uint32_t mode = 0; mode < 2u; ++mode) {
            const uint8_t *row = mode ? pl->gamma_movie : pl->gamma_still;
            for (uint32_t c = 0; c < PB_LOOK_GAMMA_COLS; ++c) {
                const uint32_t *pts = (const uint32_t *)(row + c * PB_LOOK_GAMMA_COL_BYTES);
                uint32_t prev = 0;
                for (uint32_t k = 0; k < 129u; ++k) {
                    if (pts[k] < prev || pts[k] > 0x3FFFFu) return -34;
                    prev = pts[k];
                }
            }
        }
    }

    if (out_hdr) *out_hdr = hdr;
    if (out_meta) *out_meta = meta;
    if (out_icon) *out_icon = icon;
    if (out_payload) *out_payload = pl;
    return 0;
}

#endif /* PB_LOOK_FORMAT_H */
