/* ILCE-6700 2.00 live still XMP injection & native playback per-photo LUT icon.
 *
 * Hook surface (zero overlap with FL23 1.6.9):
 *   appFw.so:
 *     - GOT 0x04f205b0 (RW .got.plt): mpr::Capture -> exposure-time immutable LUT snapshot
 *     - RX  0x02c91e68 (single 4B B -> cave 0x03783f20, orig stub 0x03783f30):
 *       translator_icon_content_info_creative_look::translate (FL23 hooks 0x02c91f38)
 *   libmpr.so (located via /proc/self/maps + 6x 4-word prologue verification, fail-closed):
 *     - GOT 0x002aa6e0 (RW .got.plt): mpr::stillrecord::_record_still -> bind LocalTime + formats
 *     - GOT 0x002aa130 (RW .got.plt): mpr::stillrecord::_make_transfer_image -> pre-card XMP stamp
 *     - GOT 0x002a9b18 (.got, auto RW/RO): mpr::stillplay::_read_data -> track playback DCF path
 *     - GOT 0x002aaf90 (RW .got.plt): mpr::stillplay::getRecordInfo -> track record-info DCF path
 *     - GOT 0x002acd80 (RW .got.plt): libstill::ana_if -> validate on-card XMP into per-photo cache
 */
#ifndef PB_C6_PHOTO_HOOK_H
#define PB_C6_PHOTO_HOOK_H

#include "pb_clook_photo.c"

/* appFw.so addresses (ILCE-6700 FW 2.00) */
#define RVA_GOT_APPFW_CAPTURE        0x04f205b0ULL
#define RVA_APPFW_PLT_START          0x01769df0ULL
#define RVA_APPFW_PLT_END            0x0176d090ULL
#define RVA_FN_PB_TRANSLATOR         0x02c91e68ULL
#define RVA_FN_PB_TRANSLATOR_RESUME  0x02c91e6cULL
#define RVA_TRAMP_PB_ICON            0x03783f20ULL /* 16B tramp */
#define RVA_STUB_PB_ORIG             0x03783f30ULL /* 8B displaced insn + B resume */
#define RVA_PTR_ON_CENTER_OK         0x04ecf238ULL /* scr7036_0030_controller physical Center/OK key */
#define RVA_FN_ON_CENTER_OK          0x02a12894ULL

/* libmpr.so addresses (ILCE-6700 FW 2.00) */
#define MPR_PLT_START                0x0006f3f0ULL
#define MPR_PLT_END                  0x000767c0ULL
#define MPR_FN_CAPTURE               0x000d3da0ULL
#define MPR_FN_RECORD_STILL          0x000d241cULL
#define MPR_FN_MAKE_TRANSFER         0x000cc3b4ULL
#define MPR_FN_PLAY_READ_DATA        0x000b46a4ULL
#define MPR_FN_GET_RECORD_INFO       0x000b229cULL
#define MPR_FN_LIBSTILL_ANA_IF       0x002304a0ULL

#define MPR_GOT_FIFO_PTR             0x002a9a50ULL /* -> std::deque<recordStillParam_t*> mpr::fifo */
#define MPR_GOT_PLAY_READ_DATA       0x002a9b18ULL /* .got (RELRO or RW) */
#define MPR_GOT_MAKE_TRANSFER        0x002aa130ULL /* .got.plt (RW) */
#define MPR_GOT_RECORD_STILL         0x002aa6e0ULL /* .got.plt (RW) */
#define MPR_GOT_GET_RECORD_INFO      0x002aaf90ULL /* .got.plt (RW) */
#define MPR_GOT_LIBSTILL_ANA_IF      0x002acd80ULL /* .got.plt (RW) */

#define C6_PB_STOCK_ST_ID            0x02000709u
#define C6_PB_STOCK_ST_CRC           0x448db751u
#define C6_PHOTO_JOB_CAP             16u
#define C6_PB_CACHE_CAP              64u
#define C6_PB_SPRITE_CAP             8u
#define C6_PHOTO_MPR_HOOKS           6u /* 1 appFw GOT + 5 libmpr GOT */

struct c6_photo_slot {
    u32 active; /* 0=free, 1=captured, 2=begun */
    u32 ms;
    void *param;
    u64 exposure;
    u32 user;
    u32 slot;
    u32 cp_mode;
    u8 asset_sha[32];
    int8_t tunes[8];
    struct pb_photo_look prepared;
    struct pb_photo_job job;
};

struct c6_pb_cache_entry {
    u8 valid;
    u8 has_lut;
    u8 pad[2];
    u32 seq;
    u32 mask_crc;
    char folder[9];   /* e.g. "102MSDCF" */
    char stem[9];     /* e.g. "M6708837" */
    char date[20];    /* "YYYY:MM:DD HH:MM:SS" */
    u8 mask[PB_LOOK_ICON_BYTES];
    u8 pad2[2];
};

struct c6_pb_sprite {
    u8 allocated;
    u8 valid;
    u8 pad[2];
    u32 seq;
    u32 mask_crc;
    u32 res_id;
    u8 mask[PB_LOOK_ICON_BYTES];
    u8 pad2[2];
    u64 img_data[2];
};

struct c6_photo_state {
    u64 libmpr_base;
    u32 photo_hooks_ready;
    u32 pb_hook_ready;
    u32 center_ok_hook_ready;
    u32 mpr_hook_count;
    int init_err;
    u32 in_flight;
    u32 job_lock;
    u32 cache_lock;
    u32 pb_sprite_lock;
    u32 xmp_lock;
    u32 validate_lock;
    u64 next_exposure;
    u32 cache_seq;
    u32 sprite_seq;

    /* Prepared per-slot immutable LUT assets (indexed 0..9 for slot 1..10) */
    u8 asset_ready[C_MAX_SLOTS];
    struct pb_photo_look assets[C_MAX_SLOTS];

    /* Active exposure jobs keyed by recordStillParam_t* */
    struct c6_photo_slot jobs[C6_PHOTO_JOB_CAP];

    /* Playback reader thread-local path tracker (single stillplay thread + getRecordInfo) */
    long read_tid;
    char read_folder[9];
    char read_stem[9];

    /* Playback validated per-photo cache (strictly file-backed) */
    struct c6_pb_cache_entry cache[C6_PB_CACHE_CAP];

    /* Private dynamic 70x35 unnumbered white playback sprites */
    struct c6_pb_sprite sprites[C6_PB_SPRITE_CAP];
    u8 stock_st_loaded;
    u8 pb_enc_buf[4096];
    u8 stock_st_bmp[PB_ROW_SPRITE_BYTES];
    u8 pb_out_bmp[PB_ROW_SPRITE_BYTES];
    u8 validate_out_bmp[PB_ROW_SPRITE_BYTES];
    struct pb_photo_text xmp_work;

    /* Telemetry */
    u32 capture_calls;
    u32 capture_lut_armed;
    u32 capture_stock_skipped;
    u32 record_begun;
    u32 record_skipped;
    u32 xmp_stamped_jpg;
    u32 xmp_stamped_arw;
    u32 xmp_finish_failed;
    u32 xmp_skipped;
    u32 pb_ana_reads;
    u32 pb_ana_lut_hits;
    u32 pb_ana_stock_hits;
    u32 pb_icon_queries;
    u32 pb_icon_hits;
    u32 pb_icon_misses;
    u32 pb_icon_created;
    u32 pb_icon_errors;
    int pb_icon_last_err;
    u32 center_ok_commits;

    /* Patch records (reverted atomically on PB_OP_STOP) */
    struct pb_patch_record pb_tramps[2]; /* 0: tramp 16B, 1: orig stub 8B */
    struct pb_patch_record pb_hook_rec;  /* 4B branch at 0x02c91e68 */
    struct pb_patch_record center_ok_rec; /* 8B RELRO ptr at 0x04ecf238 */
    struct pb_patch_record mpr_hooks[C6_PHOTO_MPR_HOOKS];
};

static struct c6_photo_state g_photo;

static inline void c6_spin_lock(u32 *lk) {
    while (__atomic_exchange_n(lk, 1u, __ATOMIC_ACQUIRE) != 0u) {
        __asm__ volatile("yield" ::: "memory");
    }
}
static inline void c6_spin_unlock(u32 *lk) {
    __atomic_store_n(lk, 0u, __ATOMIC_RELEASE);
}

static long c6_gettid(void) {
    return pb_sc(178 /* __NR_gettid */, 0, 0, 0, 0, 0, 0);
}

static u32 encode_b(u64 from_rva, u64 to_rva) {
    i64 delta = (i64)to_rva - (i64)from_rva;
    return 0x14000000u | ((u32)(delta >> 2) & 0x03ffffffu);
}

/* Parse DCF folder + 8-char stem from path like "A:/DCIM/102MSDCF/M6708837.JPG"
 * or "102MSDCF/M6708837.ARW". Case-normalized to ASCII uppercase. */
static int c6_parse_dcf_path(const char *path, char folder[9], char stem[9]) {
    if (!path || !path[0]) return 0;
    const char *last_slash = 0;
    const char *prev_slash = 0;
    for (const char *p = path; *p; ++p) {
        if (*p == '/' || *p == '\\') {
            prev_slash = last_slash;
            last_slash = p;
        }
    }
    if (!last_slash || !prev_slash || last_slash <= prev_slash + 1) return 0;
    u32 flen = (u32)(last_slash - (prev_slash + 1));
    if (flen < 3u || flen > 8u) return 0;
    for (u32 i = 0; i < flen; ++i) {
        char c = prev_slash[1 + i];
        if (c >= 'a' && c <= 'z') c = (char)(c - 'a' + 'A');
        folder[i] = c;
    }
    folder[flen] = 0;

    const char *fn = last_slash + 1;
    u32 slen = 0;
    while (fn[slen] && fn[slen] != '.' && slen < 8u) {
        char c = fn[slen];
        if (c >= 'a' && c <= 'z') c = (char)(c - 'a' + 'A');
        stem[slen] = c;
        ++slen;
    }
    if (slen < 7u) return 0;
    stem[slen] = 0;
    return 1;
}

static void c6_fmt_2d(char *dst, u32 v) {
    dst[0] = (char)('0' + (v / 10u) % 10u);
    dst[1] = (char)('0' + (v % 10u));
}

static int c6_fmt_datetime(char out[20], u32 year, u32 mon, u32 day, u32 hr, u32 min, u32 sec) {
    if (year < 2000u || year > 2099u || mon < 1u || mon > 12u || day < 1u || day > 31u ||
        hr > 23u || min > 59u || sec > 59u) return 0;
    out[0] = (char)('0' + (year / 1000u) % 10u);
    out[1] = (char)('0' + (year / 100u) % 10u);
    out[2] = (char)('0' + (year / 10u) % 10u);
    out[3] = (char)('0' + (year % 10u));
    out[4] = ':';
    c6_fmt_2d(out + 5, mon);
    out[7] = ':';
    c6_fmt_2d(out + 8, day);
    out[10] = ' ';
    c6_fmt_2d(out + 11, hr);
    out[13] = ':';
    c6_fmt_2d(out + 14, min);
    out[16] = ':';
    c6_fmt_2d(out + 17, sec);
    out[19] = 0;
    return 1;
}

/* Prepare a slot's photo metadata right after c6_scan_disk_slots validates the .pblook file. */
static void c6_photo_on_slot_loaded(u32 slot_1_to_10, const u8 *file_bytes, u32 n, const u8 sha32[32]) {
    if (slot_1_to_10 < 1u || slot_1_to_10 > C_MAX_SLOTS) return;
    u32 idx = slot_1_to_10 - 1u;
    struct pb_photo_look prepared;
    memset(&prepared, 0, sizeof(prepared));
    if (pb_photo_prepare(&prepared, file_bytes, n, sha32, slot_1_to_10)) {
        g_photo.assets[idx] = prepared;
        g_photo.asset_ready[idx] = 1u;
    } else {
        g_photo.asset_ready[idx] = 0u;
    }
}

/* ---- /proc/self/maps parser to locate libmpr.so base & check .got page perms ---- */
static int c6_hex_nibble(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

static int c6_str_ends_with_libmpr(const char *p, u32 len) {
    /* Match ".../libmpr.so" or ".../libmpr.so.<ver>" */
    static const char needle[] = "/libmpr.so";
    const u32 nlen = 10u;
    if (len < nlen) return 0;
    for (u32 i = 0; i + nlen <= len; ++i) {
        u32 j = 0;
        for (; j < nlen; ++j) if (p[i + j] != needle[j]) break;
        if (j == nlen) {
            if (i + nlen == len || p[i + nlen] == '.') return 1;
        }
    }
    return 0;
}

static int c6_find_libmpr_maps(u64 *base_out, u32 *got_is_ro_out) {
    long fd = pb_sc(56 /* openat */, -100 /* AT_FDCWD */, (long)"/proc/self/maps", 0 /* O_RDONLY */, 0, 0, 0);
    if (fd < 0) return -1;
    char buf[4096];
    char line[320];
    u32 llen = 0;
    u64 found_base = 0;
    u32 got_ro = 1u; /* conservative default if not seen */
    int got_seen = 0;

    for (;;) {
        long nr = pb_sc(63 /* read */, fd, (long)buf, (long)sizeof(buf), 0, 0, 0);
        if (nr <= 0) break;
        for (long i = 0; i < nr; ++i) {
            char ch = buf[i];
            if (ch == '\n' || llen + 1u >= sizeof(line)) {
                line[llen] = 0;
                /* Parse: start-end perms offset dev inode [pathname] */
                u64 vstart = 0, vend = 0, foff = 0;
                u32 k = 0;
                while (k < llen && c6_hex_nibble(line[k]) >= 0) {
                    vstart = (vstart << 4) | (u64)c6_hex_nibble(line[k++]);
                }
                if (k < llen && line[k] == '-') {
                    ++k;
                    while (k < llen && c6_hex_nibble(line[k]) >= 0) {
                        vend = (vend << 4) | (u64)c6_hex_nibble(line[k++]);
                    }
                    while (k < llen && line[k] == ' ') ++k;
                    char p0 = (k + 0u < llen) ? line[k + 0u] : 0;
                    char p1 = (k + 1u < llen) ? line[k + 1u] : 0;
                    char p2 = (k + 2u < llen) ? line[k + 2u] : 0;
                    while (k < llen && line[k] != ' ') ++k;
                    while (k < llen && line[k] == ' ') ++k;
                    while (k < llen && c6_hex_nibble(line[k]) >= 0) {
                        foff = (foff << 4) | (u64)c6_hex_nibble(line[k++]);
                    }
                    /* Find path starting with '/' */
                    while (k < llen && line[k] != '/') ++k;
                    if (k < llen && c6_str_ends_with_libmpr(line + k, llen - k)) {
                        if (p0 == 'r' && p2 == 'x' && foff == 0 && !found_base) {
                            found_base = vstart;
                        }
                        if (found_base && vstart <= found_base + MPR_GOT_PLAY_READ_DATA &&
                            found_base + MPR_GOT_PLAY_READ_DATA < vend) {
                            got_ro = (p1 == 'w') ? 0u : 1u;
                            got_seen = 1;
                        }
                    }
                }
                llen = 0;
            } else {
                line[llen++] = ch;
            }
        }
    }
    (void)pb_sc(57 /* close */, fd, 0, 0, 0, 0, 0);
    if (!found_base) return -2;
    *base_out = found_base;
    if (got_is_ro_out) *got_is_ro_out = got_seen ? got_ro : 1u;
    return 0;
}

static int c6_verify_words4(const struct pb_host_api *host, u64 va, const u32 exp[4]) {
    u32 got[4] = {0, 0, 0, 0};
    if (!host || !host->mem_read_safe || host->mem_read_safe(va, got, sizeof(got)) != 0) return 0;
    return got[0] == exp[0] && got[1] == exp[1] && got[2] == exp[2] && got[3] == exp[3];
}

/* ---- Read-only EXIF DateTimeOriginal extractor for cache indexing ---- */
static u32 c6_le16(const u8 *p) { return (u32)p[0] | ((u32)p[1] << 8); }
static u32 c6_le32(const u8 *p) { return c6_le16(p) | (c6_le16(p + 2) << 16); }

static int c6_tiff_field(const u8 *t, size_t size, size_t at, u16 tag, u16 kind, u32 count, u32 *out) {
    if (at < 8u || at > size || size - at < 6u) return 0;
    u32 n = c6_le16(t + at);
    if (!n || n > 1024u || n > (size - at - 6u) / 12u) return 0;
    int found = 0;
    for (u32 i = 0; i < n; ++i) {
        const u8 *p = t + at + 2u + 12u * i;
        if (c6_le16(p) != tag) continue;
        if (found || c6_le16(p + 2) != kind || (count && c6_le32(p + 4) != count)) return 0;
        *out = c6_le32(p + 8);
        found = 1;
    }
    return found;
}

static int c6_extract_still_date_and_xmp_bounds(const u8 *buf, size_t n, char date_out[20],
                                                size_t *xmp_off_out, size_t *xmp_len_out,
                                                int *is_complete_out) {
    if (!buf || n < 64u) return 0;
    const u8 *t = buf;
    size_t size = n;
    int jpeg = (buf[0] == 0xffu && buf[1] == 0xd8u) ? 1 : 0;
    if (jpeg) {
        if (buf[2] != 0xffu || buf[3] != 0xe1u || !pb_memeq(buf + 6, (const u8 *)"Exif\0\0", 6)) return 0;
        size_t next = 4u + (size_t)buf[4] * 256u + (size_t)buf[5];
        if (next < 20u || next > n) return 0;
        t = buf + 12u;
        size = next - 12u;
        if (xmp_off_out) *xmp_off_out = next + 4u + 29u;
        if (xmp_len_out) *xmp_len_out = 57315u;
        if (is_complete_out) *is_complete_out = (n >= next + 4u + 29u + 57315u) ? 1 : 0;
    } else {
        if (xmp_off_out) *xmp_off_out = 374u;
        if (xmp_len_out) *xmp_len_out = 4096u;
        if (is_complete_out) *is_complete_out = (n >= 4470u + 38224u) ? 1 : 0;
    }
    if (size < 64u || !pb_memeq(t, (const u8 *)"II*\0\x08\0\0\0", 8)) return 0;
    u32 exif = 0, date = 0;
    if (!c6_tiff_field(t, size, 8u, 0x8769u, 4u, 1u, &exif)) return 0;
    if (!c6_tiff_field(t, size, exif, 0x9003u, 2u, 20u, &date) || date > size - 20u || t[date + 19u] != 0) return 0;
    memcpy(date_out, t + date, 20u);
    return 1;
}

/* ---- Stock 70x35 unnumbered white ST (0x02000709) loader from bank 0 ---- */
static int c6_read_bank0_st0709(u8 out[PB_ROW_SPRITE_BYTES]) {
    const u32 rid = C6_PB_STOCK_ST_ID;
    long fd = pb_sc(SYS_OPENAT, AT_FDCWD, (long)"/usr/share/app/image_00_32_IPSX.uxc",
                    O_RDONLY | O_CLOEXEC, 0, 0, 0);
    if (fd < 0) return -211;
    u8 hdr[16];
    if (c6_pread_exact(fd, hdr, 16u, 0u) != 0) { pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0); return -212; }
    if (!pb_memeq(hdr, (const u8 *)"uxd\x07\0\0\0\0", 8u)) { pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0); return -213; }
    u32 header = c6_u32_le(hdr + 8u);
    u32 desc   = c6_u32_le(hdr + 12u);
    if ((header & 3u) != 0u || (header & 0x7cu) != 8u) { pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0); return -214; }
    u32 count = desc & 0x1fffu;
    u32 idx   = rid & 0x1fffu;
    u32 base  = 16u + ((desc >> 11) & 0x7ffcu);
    if (idx >= count || 16u + count * 2u > base) { pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0); return -215; }
    u8 rel_b[2];
    if (c6_pread_exact(fd, rel_b, 2u, 16u + (u64)idx * 2u) != 0) { pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0); return -216; }
    u16 rel = c6_u16_le(rel_b);
    if (rel == 0xffffu) { pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0); return -217; }
    u64 at = (u64)base + (u64)rel * 4u;
    u8 rec[20];
    if (c6_pread_exact(fd, rec, 20u, at) != 0) { pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0); return -218; }
    u32 tag     = c6_u32_le(rec + 0u);
    u32 fmt     = c6_u32_le(rec + 4u);
    u32 size    = c6_u32_le(rec + 8u);
    u32 enc_len = c6_u32_le(rec + 12u);
    u32 offset  = c6_u32_le(rec + 16u);
    u32 w = size & 0xffffu;
    u32 h = size >> 16;
    if (tag != (0x18000000u | rid) || fmt != 0xc0000000u ||
        w != 70u || h != 35u || !enc_len || enc_len > sizeof(g_photo.pb_enc_buf)) {
        pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
        return -219;
    }
    if (c6_pread_exact(fd, g_photo.pb_enc_buf, enc_len, at + 4u + (u64)offset) != 0) {
        pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
        return -220;
    }
    pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
    return c6_inflate_sony_lz77(g_photo.pb_enc_buf, enc_len, out, PB_ROW_SPRITE_BYTES);
}

static int c6_photo_ensure_stock_st(void) {
    if (g_photo.stock_st_loaded) return 1;
    int err = c6_read_bank0_st0709(g_photo.stock_st_bmp);
    if (err != 0) {
        g_photo.pb_icon_last_err = err;
        return 0;
    }
    if (pb_look_crc32(g_photo.stock_st_bmp, PB_ROW_SPRITE_BYTES) != C6_PB_STOCK_ST_CRC) {
        g_photo.pb_icon_last_err = -201;
        return 0;
    }
    g_photo.stock_st_loaded = 1u;
    return 1;
}

/* Decode validated 26x19 mask directly from a photo's verified XMP (using pb_photo_present_original). */
static int c6_photo_validate_header_for_cache(const u8 *buf, size_t n,
                                              char date_out[20], u8 *has_lut_out,
                                              u8 mask_out[PB_LOOK_ICON_BYTES], u32 *crc_out) {
    size_t xmp_off = 0, xmp_len = 0;
    int complete = 0;
    if (!c6_extract_still_date_and_xmp_bounds(buf, n, date_out, &xmp_off, &xmp_len, &complete)) return 0;
    if (!complete) return 0; /* Truncated thumbnail chunk; never overwrite full-header cache */

    *has_lut_out = 0u;
    if (crc_out) *crc_out = 0u;
    c6_spin_lock(&g_photo.validate_lock);
    if (!c6_photo_ensure_stock_st()) {
        c6_spin_unlock(&g_photo.validate_lock);
        return 1; /* Cache date as non-LUT if stock sprite unreadable */
    }

    /* Run the exact audited validator pb_photo_present_original on the file header! */
    int ok = pb_photo_present_original(1ULL, 1ULL, buf, n, 1u, C6_PB_STOCK_ST_ID,
                                       g_photo.stock_st_bmp, PB_ROW_SPRITE_BYTES,
                                       g_photo.validate_out_bmp, sizeof(g_photo.validate_out_bmp));
    c6_spin_unlock(&g_photo.validate_lock);
    if (!ok) return 1; /* Valid full header, genuine stock photo (or invalid XMP) -> has_lut = 0 */

    /* Reconstruct the exact 26x19 mask via pb_clook_photo.c's own read_mask() on the
     * already-validated XMP node so playback rendering uses strictly the photo's own
     * embedded pb:Mask (never any current menu or disk slot!). */
    if (xmp_off + INSERT + LEN(node) + MASK64 > n) return 1;
    if (!read_mask(buf + xmp_off + INSERT, mask_out)) return 1;
    *has_lut_out = 1u;
    if (crc_out) *crc_out = pb_look_crc32(mask_out, PB_LOOK_ICON_BYTES);
    return 1;
}

static void c6_pb_cache_put(const char folder[9], const char stem[9], const char date[20],
                            u8 has_lut, const u8 mask[PB_LOOK_ICON_BYTES], u32 mask_crc) {
    if (!folder[0] || !stem[0] || !date[0]) return;
    c6_spin_lock(&g_photo.cache_lock);
    u32 seq = ++g_photo.cache_seq;
    u32 target = C6_PB_CACHE_CAP;
    u32 oldest = 0u;
    u32 oldest_seq = 0xffffffffu;
    for (u32 i = 0; i < C6_PB_CACHE_CAP; ++i) {
        struct c6_pb_cache_entry *e = &g_photo.cache[i];
        if (e->valid &&
            pb_streq(e->folder, folder, 9u) &&
            pb_streq(e->stem, stem, 9u) &&
            pb_memeq((const u8 *)e->date, (const u8 *)date, 20u)) {
            target = i;
            break;
        }
        if (!e->valid && target == C6_PB_CACHE_CAP) {
            target = i;
        } else if (e->valid && e->seq < oldest_seq) {
            oldest_seq = e->seq;
            oldest = i;
        }
    }
    if (target == C6_PB_CACHE_CAP) target = oldest;
    struct c6_pb_cache_entry *dst = &g_photo.cache[target];
    dst->valid = 1u;
    dst->has_lut = has_lut;
    dst->seq = seq;
    dst->mask_crc = has_lut ? mask_crc : 0u;
    memcpy(dst->folder, folder, 9u);
    memcpy(dst->stem, stem, 9u);
    memcpy(dst->date, date, 20u);
    if (has_lut && mask) {
        memcpy(dst->mask, mask, PB_LOOK_ICON_BYTES);
    } else {
        memset(dst->mask, 0, PB_LOOK_ICON_BYTES);
    }
    c6_spin_unlock(&g_photo.cache_lock);
}

static int c6_pb_cache_get(const char folder[9], const char stem[9], const char date[20],
                           u8 *has_lut_out, u8 mask_out[PB_LOOK_ICON_BYTES], u32 *crc_out) {
    int found = 0;
    c6_spin_lock(&g_photo.cache_lock);
    for (u32 i = 0; i < C6_PB_CACHE_CAP; ++i) {
        struct c6_pb_cache_entry *e = &g_photo.cache[i];
        if (e->valid &&
            pb_streq(e->folder, folder, 9u) &&
            pb_streq(e->stem, stem, 9u) &&
            pb_memeq((const u8 *)e->date, (const u8 *)date, 20u)) {
            e->seq = ++g_photo.cache_seq;
            *has_lut_out = e->has_lut;
            *crc_out = e->mask_crc;
            if (e->has_lut) memcpy(mask_out, e->mask, PB_LOOK_ICON_BYTES);
            found = 1;
            break;
        }
    }
    c6_spin_unlock(&g_photo.cache_lock);
    return found;
}

/* ---- Private dynamic 70x35 unnumbered white playback sprite cache ---- */
static void c6_photo_release_pb_sprites(void) {
    c6_spin_lock(&g_photo.pb_sprite_lock);
    for (u32 i = 0; i < C6_PB_SPRITE_CAP; ++i) {
        if (g_photo.sprites[i].allocated) {
            c6_detach_image_data(g_photo.sprites[i].img_data);
            g_photo.sprites[i].allocated = 0u;
            g_photo.sprites[i].valid = 0u;
            g_photo.sprites[i].res_id = 0u;
        }
    }
    c6_spin_unlock(&g_photo.pb_sprite_lock);
}

static u32 c6_photo_ensure_pb_sprite(const u8 mask[PB_LOOK_ICON_BYTES], u32 mask_crc) {
    if (!mask || !mask_crc) return 0u;
    c6_spin_lock(&g_photo.pb_sprite_lock);

    u32 slot_idx = C6_PB_SPRITE_CAP;
    u32 oldest = 0u;
    u32 oldest_seq = 0xffffffffu;
    for (u32 i = 0; i < C6_PB_SPRITE_CAP; ++i) {
        struct c6_pb_sprite *sp = &g_photo.sprites[i];
        if (sp->valid && sp->mask_crc == mask_crc &&
            pb_memeq(sp->mask, mask, PB_LOOK_ICON_BYTES) &&
            sp->res_id != 0u && sp->res_id != 0xffffffffu) {
            sp->seq = ++g_photo.sprite_seq;
            u32 rid = sp->res_id;
            c6_spin_unlock(&g_photo.pb_sprite_lock);
            return rid;
        }
        if (!sp->valid && slot_idx == C6_PB_SPRITE_CAP) {
            slot_idx = i;
        } else if (sp->valid && sp->seq < oldest_seq) {
            oldest_seq = sp->seq;
            oldest = i;
        }
    }
    if (slot_idx == C6_PB_SPRITE_CAP) slot_idx = oldest;

    if (!c6_photo_ensure_stock_st()) {
        __atomic_fetch_add(&g_photo.pb_icon_errors, 1u, __ATOMIC_RELAXED);
        c6_spin_unlock(&g_photo.pb_sprite_lock);
        return 0u;
    }

    /* Render unnumbered 70x35 white glyph using the exact same formula as pb_photo_icon() */
    memcpy(g_photo.pb_out_bmp, g_photo.stock_st_bmp, PB_ROW_SPRITE_BYTES);
    for (u32 y = 0; y < 19u; ++y) {
        for (u32 x = 0; x < 24u; ++x) {
            u32 a = 0u, edge = 0u;
            u32 j0 = y ? (y - 1u) : 0u;
            u32 j1 = (y + 1u < 19u) ? (y + 1u) : 18u;
            u32 i0 = x ? (x - 1u) : 0u;
            u32 i1 = (x + 1u < 24u) ? (x + 1u) : 23u;
            for (u32 j = j0; j <= j1; ++j) {
                for (u32 i = i0; i <= i1; ++i) {
                    u32 v = ((u32)mask[j * 26u + (i * 26u + 13u) / 24u] * 15u + 127u) / 255u;
                    if (i == x && j == y) a = v;
                    if (v > edge) edge = v;
                }
            }
            u32 c = (13u * a + 7u) / 15u;
            size_t at = 2u * ((size_t)(y + 10u) * 80u + 22u + x);
            g_photo.pb_out_bmp[at] = (u8)((c << 4) | edge);
            g_photo.pb_out_bmp[at + 1u] = (u8)(17u * c);
        }
    }

    typedef void  (*img_ctor_fn)(void *);
    typedef void  (*param_ctor_fn)(void *, u16, u16, int);
    typedef u8    (*resmgr_create_fn)(const void *, void *);
    typedef u16   (*img_dim_fn)(const void *);
    typedef u32   (*img_resid_fn)(const void *);
    typedef void *(*img_sys_fn)(void *);
    typedef void *(*gfx_int_fn)(void *);
    typedef int   (*grm_size_fn)(void *, u64 *);
    typedef int   (*bmp_lock_fn)(void *, int, void **);
    typedef int   (*bmp_unlock_fn)(void *);

    u64 new_img[2] = {0u, 0u};
    u8 param[64];
    memset(param, 0, sizeof(param));
    ((img_ctor_fn)(g_c6.bias + RVA_PLT_IMG_CTOR))(new_img);
    ((param_ctor_fn)(g_c6.bias + RVA_PLT_CREATE_PARAM))(param, 70u, 35u, 7);
    if (!((resmgr_create_fn)(g_c6.bias + RVA_PLT_RESMGR_CREATE))(param, new_img)) {
        c6_detach_image_data(new_img);
        g_photo.pb_icon_last_err = -202;
        __atomic_fetch_add(&g_photo.pb_icon_errors, 1u, __ATOMIC_RELAXED);
        c6_spin_unlock(&g_photo.pb_sprite_lock);
        return 0u;
    }
    u16 w = ((img_dim_fn)(g_c6.bias + RVA_PLT_IMG_GET_W))(new_img);
    u16 h = ((img_dim_fn)(g_c6.bias + RVA_PLT_IMG_GET_H))(new_img);
    void *gfx = (w == 70u && h == 35u) ? ((img_sys_fn)(g_c6.bias + RVA_PLT_IMG_SYS_GET))(new_img) : 0;
    void *bmp = gfx ? ((gfx_int_fn)(g_c6.bias + RVA_PLT_GFX_SYS_INT))(gfx) : 0;
    u64 bmp_sz = 0u;
    u64 stride = 0u;
    if (bmp && ((grm_size_fn)(g_c6.bias + RVA_PLT_GRM_GET_SIZE))(bmp, &bmp_sz) == 0) {
        if (bmp_sz == 5760u || bmp_sz == 5600u) stride = 160u;
        else if (bmp_sz == 4900u) stride = 140u;
    }
    void *bits = 0;
    if (!stride || ((bmp_lock_fn)(g_c6.bias + RVA_PLT_BMP_LOCK))(bmp, -1, &bits) != 0 || !bits) {
        c6_detach_image_data(new_img);
        g_photo.pb_icon_last_err = -203;
        __atomic_fetch_add(&g_photo.pb_icon_errors, 1u, __ATOMIC_RELAXED);
        c6_spin_unlock(&g_photo.pb_sprite_lock);
        return 0u;
    }
    memset(bits, 0, (unsigned long)bmp_sz);
    for (u32 y = 0; y < 35u; ++y) {
        memcpy((u8 *)bits + (u64)y * stride, g_photo.pb_out_bmp + y * 160u, 140u);
    }
    (void)((bmp_unlock_fn)(g_c6.bias + RVA_PLT_BMP_UNLOCK))(bmp);

    u32 dyn_id = ((img_resid_fn)(g_c6.bias + RVA_PLT_IMG_GET_RES_ID))(new_img);
    if (dyn_id == 0u || dyn_id == 0xffffffffu) {
        c6_detach_image_data(new_img);
        g_photo.pb_icon_last_err = -204;
        __atomic_fetch_add(&g_photo.pb_icon_errors, 1u, __ATOMIC_RELAXED);
        c6_spin_unlock(&g_photo.pb_sprite_lock);
        return 0u;
    }

    struct c6_pb_sprite *sp = &g_photo.sprites[slot_idx];
    if (sp->allocated) c6_detach_image_data(sp->img_data);
    sp->img_data[0] = new_img[0];
    sp->img_data[1] = new_img[1];
    sp->allocated = 1u;
    sp->valid = 1u;
    sp->seq = ++g_photo.sprite_seq;
    sp->mask_crc = mask_crc;
    sp->res_id = dyn_id;
    memcpy(sp->mask, mask, PB_LOOK_ICON_BYTES);
    g_photo.pb_icon_last_err = 0;
    __atomic_fetch_add(&g_photo.pb_icon_created, 1u, __ATOMIC_RELAXED);
    c6_spin_unlock(&g_photo.pb_sprite_lock);
    return dyn_id;
}

/* ---- Helper: Read last pushed recordStillParam_t* from libmpr's mpr::fifo deque ---- */
static void *c6_mpr_fifo_back(void) {
    if (!g_photo.libmpr_base || !g_c6.host || !g_c6.host->mem_read_safe) return 0;
    u64 fifo_ptr = 0;
    if (g_c6.host->mem_read_safe(g_photo.libmpr_base + MPR_GOT_FIFO_PTR, &fifo_ptr, 8u) != 0 || !fifo_ptr)
        return 0;
    /* libstdc++ std::deque<void*>:
     *   +0x30: _M_finish._M_cur
     *   +0x38: _M_finish._M_first
     *   +0x48: _M_finish._M_node */
    u64 fin[4] = {0, 0, 0, 0};
    if (g_c6.host->mem_read_safe(fifo_ptr + 0x30u, fin, sizeof(fin)) != 0) return 0;
    u64 cur = fin[0], first = fin[1], node = fin[3];
    if (!cur) return 0;
    u64 slot_va = 0;
    if (cur != first) {
        slot_va = cur - 8u;
    } else if (node) {
        u64 prev_chunk = 0;
        if (g_c6.host->mem_read_safe(node - 8u, &prev_chunk, 8u) != 0 || !prev_chunk) return 0;
        slot_va = prev_chunk + 63u * 8u;
    } else {
        return 0;
    }
    void *param = 0;
    if (g_c6.host->mem_read_safe(slot_va, &param, 8u) != 0) return 0;
    return param;
}

static void c6_photo_evict_param_locked(void *param) {
    if (!param) return;
    for (u32 i = 0; i < C6_PHOTO_JOB_CAP; ++i) {
        if (g_photo.jobs[i].active && g_photo.jobs[i].param == param) {
            if (g_photo.jobs[i].active == 2u) (void)pb_photo_cancel(&g_photo.jobs[i].job);
            g_photo.jobs[i].active = 0u;
            g_photo.jobs[i].param = 0;
        }
    }
}

/* ---- Hook 1: mpr::Capture (appFw GOT 0x04f205b0) ---- */
__attribute__((used, noinline))
static int c6_mpr_capture_hook(const void *in_param, void *out_param) {
    __atomic_fetch_add(&g_photo.in_flight, 1u, __ATOMIC_ACQ_REL);
    __atomic_fetch_add(&g_photo.capture_calls, 1u, __ATOMIC_RELAXED);

    /* Snapshot exposure-time LUT state BEFORE calling mpr::Capture (never guess post-shot!) */
    int want_lut = 0;
    u32 snap_user = 0u, snap_slot = 0u, snap_cp_mode = 0u;
    int8_t snap_tunes[8];
    struct pb_photo_look snap_asset;
    memset(&snap_asset, 0, sizeof(snap_asset));

    if (__atomic_load_n(&g_c6.hooks_installed, __ATOMIC_ACQUIRE) &&
        !__atomic_load_n(&g_c6.editor_open, __ATOMIC_ACQUIRE)) {
        int u = c6_main_user();
        if (u >= 0 && u < (int)C_USER_COUNT) {
            u32 slot = __atomic_load_n(&g_c6.committed_slot[u], __ATOMIC_ACQUIRE);
            if (slot >= 1u && slot <= C_MAX_SLOTS && g_photo.asset_ready[slot - 1u] &&
                c6_looks_slot_cp_ready(slot)) {
                /* Cross-check registry label & tag against prepared asset */
                const struct pb_clook_registry *reg = g_c6.host->service_query(
                    PB_CLOOK_REG_SERVICE_NAME, PB_CLOOK_REG_SERVICE_VER);
                const struct pb_clook_reg_entry *e = (reg && reg->version == PB_CLOOK_REG_SERVICE_VER)
                    ? pb_clook_reg_lookup(reg, (u8)(PB_CLOOK_CUSTOM_FIRST + slot - 1u)) : 0;
                const struct pb_photo_look *pa = &g_photo.assets[slot - 1u];
                if (e && (e->flags & PB_CLOOK_SLOT_F_ACTIVE) &&
                    e->owner_kind == PB_CLOOK_OWNER_CUSTOM &&
                    e->cp_mode == (u8)(PB_CLOOK_CP_MODE_BASE + slot - 1u) &&
                    pb_streq(e->short_label, pa->label, 8u) &&
                    pb_streq(e->makernote_tag, pa->tag, 16u)) {
                    int ok_tunes = 1;
                    for (u32 k = 0; k < 8u; ++k) {
                        int val = 0;
                        if (g_c6.host->mem_read_safe(
                                g_c6.bias + RVA_BSS_C1_OPT0 + k * RVA_BSS_C1_OPT_STRIDE + (u32)u * 4u,
                                &val, 4u) != 0 || val < -9 || val > 9) {
                            ok_tunes = 0;
                            break;
                        }
                        snap_tunes[k] = (int8_t)val;
                    }
                    if (ok_tunes) {
                        snap_asset = *pa;
                        snap_user = (u32)u + 1u;
                        snap_slot = slot;
                        snap_cp_mode = PB_CLOOK_CP_MODE_BASE + slot - 1u;
                        want_lut = 1;
                    }
                }
            }
        }
    }

    typedef int (*orig_cap_fn)(const void *, void *);
    int rc = ((orig_cap_fn)(g_photo.libmpr_base + MPR_FN_CAPTURE))(in_param, out_param);

    if (rc == 0) {
        void *param = c6_mpr_fifo_back();
        if (param) {
            c6_spin_lock(&g_photo.job_lock);
            /* Always clear any recycled param pointer first! */
            c6_photo_evict_param_locked(param);
            if (want_lut) {
                u32 dst_i = C6_PHOTO_JOB_CAP;
                for (u32 i = 0; i < C6_PHOTO_JOB_CAP; ++i) {
                    if (!g_photo.jobs[i].active) { dst_i = i; break; }
                }
                if (dst_i == C6_PHOTO_JOB_CAP) {
                    /* Evict oldest exposure */
                    u64 oldest_exp = ~0ULL;
                    dst_i = 0u;
                    for (u32 i = 0; i < C6_PHOTO_JOB_CAP; ++i) {
                        if (g_photo.jobs[i].exposure < oldest_exp) {
                            oldest_exp = g_photo.jobs[i].exposure;
                            dst_i = i;
                        }
                    }
                    if (g_photo.jobs[dst_i].active == 2u) (void)pb_photo_cancel(&g_photo.jobs[dst_i].job);
                }
                struct c6_photo_slot *s = &g_photo.jobs[dst_i];
                memset(s, 0, sizeof(*s));
                s->active = 1u;
                s->param = param;
                s->exposure = ++g_photo.next_exposure;
                s->user = snap_user;
                s->slot = snap_slot;
                s->cp_mode = snap_cp_mode;
                memcpy(s->asset_sha, snap_asset.asset_sha, 32u);
                memcpy(s->tunes, snap_tunes, 8u);
                s->prepared = snap_asset;
                __atomic_fetch_add(&g_photo.capture_lut_armed, 1u, __ATOMIC_RELAXED);
            } else {
                __atomic_fetch_add(&g_photo.capture_stock_skipped, 1u, __ATOMIC_RELAXED);
            }
            c6_spin_unlock(&g_photo.job_lock);
        }
    }

    __atomic_fetch_sub(&g_photo.in_flight, 1u, __ATOMIC_ACQ_REL);
    return rc;
}

/* ---- Hook 2: mpr::stillrecord::_record_still (libmpr GOT 0x002aa6e0) ---- */
__attribute__((used, noinline))
static int c6_mpr_record_still_hook(const void *in_param, void *param) {
    __atomic_fetch_add(&g_photo.in_flight, 1u, __ATOMIC_ACQ_REL);

    if (param && __atomic_load_n(&g_c6.hooks_installed, __ATOMIC_ACQUIRE)) {
        const u8 *p = (const u8 *)param;
        u32 mode_flag = *(const u32 *)(p + 0x0cu);
        c6_spin_lock(&g_photo.job_lock);
        for (u32 i = 0; i < C6_PHOTO_JOB_CAP; ++i) {
            struct c6_photo_slot *s = &g_photo.jobs[i];
            if (s->active != 1u || s->param != param) continue;
            if (mode_flag == 2u) {
                /* Dummy/pseudo still: drop */
                s->active = 0u;
                s->param = 0;
                __atomic_fetch_add(&g_photo.record_skipped, 1u, __ATOMIC_RELAXED);
                break;
            }
            /* Read DefStruct::LocalTime at param + 0x00:
             *   +0x00 i16 tz_min, +0x02 u16 year, +0x04 u8 mon, +0x05 u8 day,
             *   +0x06 u8 hr, +0x07 u8 min, +0x08 u8 sec, +0x0a u16 msec */
            u32 year = *(const u16 *)(p + 2u);
            u32 mon  = p[4];
            u32 day  = p[5];
            u32 hr   = p[6];
            u32 min  = p[7];
            u32 sec  = p[8];
            u32 msec = *(const u16 *)(p + 10u);

            u32 formats = 0u;
            for (u32 k = 0; k < 2u; ++k) {
                const u8 *slot_b = p + 0x1e4u + k * 0x588u;
                int32_t active_id = -1;
                u32 stype = 0u;
                memcpy(&active_id, slot_b + 0x18u, 4u);
                if (active_id == -1) continue;
                memcpy(&stype, slot_b + 0x00u, 4u);
                if (stype == 1u) formats |= PB_PHOTO_JPEG;
                else if (stype == 2u) formats |= PB_PHOTO_ARW;
            }

            struct pb_photo_event ev;
            memset(&ev, 0, sizeof(ev));
            ev.generation = g_c6.boot_generation ? g_c6.boot_generation : 1ULL;
            ev.exposure = s->exposure;
            ev.formats = formats;
            ev.user = s->user;
            ev.cp_mode = s->cp_mode;
            ev.preview = 0u;
            memcpy(ev.asset_sha, s->asset_sha, 32u);
            memcpy(ev.tunes, s->tunes, 8u);

            if (formats && msec <= 999u && c6_fmt_datetime(ev.taken, year, mon, day, hr, min, sec) &&
                pb_photo_capture(&s->job, &s->prepared, &ev)) {
                s->ms = msec;
                s->active = 2u;
                __atomic_fetch_add(&g_photo.record_begun, 1u, __ATOMIC_RELAXED);
            } else {
                s->active = 0u;
                s->param = 0;
                __atomic_fetch_add(&g_photo.record_skipped, 1u, __ATOMIC_RELAXED);
            }
            break;
        }
        c6_spin_unlock(&g_photo.job_lock);
    }

    typedef int (*orig_rec_fn)(const void *, void *);
    int rc = ((orig_rec_fn)(g_photo.libmpr_base + MPR_FN_RECORD_STILL))(in_param, param);
    __atomic_fetch_sub(&g_photo.in_flight, 1u, __ATOMIC_ACQ_REL);
    return rc;
}

/* ---- Hook 3: mpr::stillrecord::_make_transfer_image (libmpr GOT 0x002aa130) ---- */
__attribute__((used, noinline))
static void c6_mpr_make_transfer_hook(void **primary, void **scn, void *param, void *evt) {
    __atomic_fetch_add(&g_photo.in_flight, 1u, __ATOMIC_ACQ_REL);

    if (primary && param && __atomic_load_n(&g_c6.hooks_installed, __ATOMIC_ACQUIRE)) {
        struct pb_photo_job job_copy;
        u32 ms = 1000u;
        int has_job = 0;

        c6_spin_lock(&g_photo.job_lock);
        for (u32 i = 0; i < C6_PHOTO_JOB_CAP; ++i) {
            struct c6_photo_slot *s = &g_photo.jobs[i];
            if (s->active == 2u && s->param == param) {
                job_copy = s->job;
                ms = s->ms;
                s->active = 0u;
                s->param = 0;
                has_job = 1;
                break;
            }
        }
        c6_spin_unlock(&g_photo.job_lock);

        if (has_job) {
            struct pb_photo_part jpg_part;
            struct pb_photo_part arw_part;
            memset(&jpg_part, 0, sizeof(jpg_part));
            memset(&arw_part, 0, sizeof(arw_part));
            const u8 *p = (const u8 *)param;
            u64 gen = job_copy.shot.generation;
            u64 exp = job_copy.shot.exposure;
            const char *path_jpg = 0;
            const char *path_arw = 0;

            for (u32 k = 0; k < 2u; ++k) {
                const u8 *slot_b = p + 0x1e4u + k * 0x588u;
                int32_t active_id = -1;
                memcpy(&active_id, slot_b + 0x18u, 4u);
                if (active_id == -1) continue;
                const u8 *ls = (const u8 *)primary[k];
                if (!ls) continue;
                u32 area_cnt = 0u, hdr_len = 0u;
                u8 *hdr_buf = 0;
                memcpy(&area_cnt, ls + 0x10a0u, 4u);
                memcpy(&hdr_len, ls + 0x10b0u, 4u);
                memcpy(&hdr_buf, ls + 0x10b8u, 8u);
                if (!area_cnt || !hdr_buf || hdr_len < 64u) continue;

                const char *fpath = slot_b[0x482u] ? (const char *)(slot_b + 0x482u) : 0;
                if (hdr_buf[0] == 0xffu && hdr_buf[1] == 0xd8u && !jpg_part.prefix.bytes) {
                    jpg_part.generation = gen;
                    jpg_part.exposure = exp;
                    jpg_part.prefix.bytes = hdr_buf;
                    jpg_part.prefix.len = hdr_len;
                    path_jpg = fpath;
                } else if (hdr_buf[0] == 'I' && hdr_buf[1] == 'I' && !arw_part.prefix.bytes) {
                    arw_part.generation = gen;
                    arw_part.exposure = exp;
                    arw_part.prefix.bytes = hdr_buf;
                    arw_part.prefix.len = hdr_len;
                    path_arw = fpath;
                }
            }

            /* Stamp BOTH JPG and ARW headers in RAM before transfer build & SD card write! */
            c6_spin_lock(&g_photo.xmp_lock);
            int ok = pb_photo_finish_original(&job_copy, gen, jpg_part, arw_part, &g_photo.xmp_work, ms);
            c6_spin_unlock(&g_photo.xmp_lock);
            if (ok) {
                if (jpg_part.prefix.bytes) __atomic_fetch_add(&g_photo.xmp_stamped_jpg, 1u, __ATOMIC_RELAXED);
                if (arw_part.prefix.bytes) __atomic_fetch_add(&g_photo.xmp_stamped_arw, 1u, __ATOMIC_RELAXED);

                /* Seed playback cache strictly by re-validating the exact stamped header bytes
                 * (handles Sony's immediate RAM-cached playback right after shooting). */
                const u8 *seed_buf = jpg_part.prefix.bytes ? jpg_part.prefix.bytes : arw_part.prefix.bytes;
                size_t seed_len = jpg_part.prefix.bytes ? jpg_part.prefix.len : arw_part.prefix.len;
                const char *seed_path = path_jpg ? path_jpg : path_arw;
                char folder[9], stem[9], date[20];
                u8 has_lut = 0u;
                u8 mask[PB_LOOK_ICON_BYTES];
                u32 mask_crc = 0u;
                if (seed_buf && seed_path && c6_parse_dcf_path(seed_path, folder, stem) &&
                    c6_photo_validate_header_for_cache(seed_buf, seed_len, date, &has_lut, mask, &mask_crc)) {
                    c6_pb_cache_put(folder, stem, date, has_lut, mask, mask_crc);
                }
            } else {
                __atomic_fetch_add(&g_photo.xmp_finish_failed, 1u, __ATOMIC_RELAXED);
            }
        } else {
            __atomic_fetch_add(&g_photo.xmp_skipped, 1u, __ATOMIC_RELAXED);
        }
    }

    typedef void (*orig_xfer_fn)(void **, void **, void *, void *);
    ((orig_xfer_fn)(g_photo.libmpr_base + MPR_FN_MAKE_TRANSFER))(primary, scn, param, evt);
    __atomic_fetch_sub(&g_photo.in_flight, 1u, __ATOMIC_ACQ_REL);
}

/* ---- Hook 4 & 5: stillplay::_read_data & getRecordInfo (track active file path) ---- */
__attribute__((used, noinline))
static void c6_mpr_play_read_data_hook(void *arg) {
    __atomic_fetch_add(&g_photo.in_flight, 1u, __ATOMIC_ACQ_REL);
    char folder[9], stem[9];
    int tracked = 0;
    if (arg && c6_parse_dcf_path((const char *)arg + 0x10u, folder, stem)) {
        memcpy(g_photo.read_folder, folder, 9u);
        memcpy(g_photo.read_stem, stem, 9u);
        __atomic_store_n(&g_photo.read_tid, c6_gettid(), __ATOMIC_RELEASE);
        tracked = 1;
    }
    typedef void (*orig_rd_fn)(void *);
    ((orig_rd_fn)(g_photo.libmpr_base + MPR_FN_PLAY_READ_DATA))(arg);
    if (tracked) __atomic_store_n(&g_photo.read_tid, 0L, __ATOMIC_RELEASE);
    __atomic_fetch_sub(&g_photo.in_flight, 1u, __ATOMIC_ACQ_REL);
}

__attribute__((used, noinline))
static int c6_mpr_get_record_info_hook(u32 media, const char *path, void *rec_info, u32 flag) {
    __atomic_fetch_add(&g_photo.in_flight, 1u, __ATOMIC_ACQ_REL);
    char folder[9], stem[9];
    int tracked = 0;
    long prev_tid = __atomic_load_n(&g_photo.read_tid, __ATOMIC_ACQUIRE);
    if (!prev_tid && path && c6_parse_dcf_path(path, folder, stem)) {
        memcpy(g_photo.read_folder, folder, 9u);
        memcpy(g_photo.read_stem, stem, 9u);
        __atomic_store_n(&g_photo.read_tid, c6_gettid(), __ATOMIC_RELEASE);
        tracked = 1;
    }
    typedef int (*orig_gri_fn)(u32, const char *, void *, u32);
    int rc = ((orig_gri_fn)(g_photo.libmpr_base + MPR_FN_GET_RECORD_INFO))(media, path, rec_info, flag);
    if (tracked) __atomic_store_n(&g_photo.read_tid, 0L, __ATOMIC_RELEASE);
    __atomic_fetch_sub(&g_photo.in_flight, 1u, __ATOMIC_ACQ_REL);
    return rc;
}

/* ---- Hook 6: libstill::ana_if (libmpr GOT 0x002acd80) ---- */
__attribute__((used, noinline))
static int c6_mpr_libstill_ana_hook(void *self, const void *ana, u32 still_img) {
    __atomic_fetch_add(&g_photo.in_flight, 1u, __ATOMIC_ACQ_REL);

    if (ana && __atomic_load_n(&g_c6.hooks_installed, __ATOMIC_ACQUIRE)) {
        long tid = c6_gettid();
        if (tid && tid == __atomic_load_n(&g_photo.read_tid, __ATOMIC_ACQUIRE)) {
            const u8 *a = (const u8 *)ana;
            u32 hdr_len = *(const u32 *)(a + 0x08u);
            const u8 *hdr_buf = *(const u8 *const *)(a + 0x10u);
            if (hdr_buf && hdr_len >= 4096u) {
                char date[20];
                u8 has_lut = 0u;
                u8 mask[PB_LOOK_ICON_BYTES];
                u32 mask_crc = 0u;
                if (c6_photo_validate_header_for_cache(hdr_buf, hdr_len, date, &has_lut, mask, &mask_crc)) {
                    c6_pb_cache_put(g_photo.read_folder, g_photo.read_stem, date, has_lut, mask, mask_crc);
                    __atomic_fetch_add(&g_photo.pb_ana_reads, 1u, __ATOMIC_RELAXED);
                    if (has_lut) __atomic_fetch_add(&g_photo.pb_ana_lut_hits, 1u, __ATOMIC_RELAXED);
                    else __atomic_fetch_add(&g_photo.pb_ana_stock_hits, 1u, __ATOMIC_RELAXED);
                }
            }
        }
    }

    typedef int (*orig_ana_fn)(void *, const void *, u32);
    int rc = ((orig_ana_fn)(g_photo.libmpr_base + MPR_FN_LIBSTILL_ANA_IF))(self, ana, still_img);
    __atomic_fetch_sub(&g_photo.in_flight, 1u, __ATOMIC_ACQ_REL);
    return rc;
}

/* ---- Hook 7: Native Playback Creative Look Icon Translator (0x02c91e68) ---- */
static int c6_pb_extract_model_key(const u8 *model, char folder[9], char stem[9], char date[20]) {
    if (!model) return 0;
    u32 active = *(const u32 *)(model + 0x40d0u);
    if (active > 1u) return 0;
    const u8 *slot = model + (size_t)active * 0x2068u;

    /* Folder name at slot + 0x106 (e.g. "102MSDCF") */
    const char *f = (const char *)(slot + 0x106u);
    u32 flen = 0;
    while (flen < 8u && f[flen] && f[flen] != '/') {
        char c = f[flen];
        if (c >= 'a' && c <= 'z') c = (char)(c - 'a' + 'A');
        folder[flen++] = c;
    }
    if (flen < 3u) return 0;
    folder[flen] = 0;

    /* File name at slot + 0x10f (e.g. "M6708837.JPG" or "M6708837") */
    const char *fn = (const char *)(slot + 0x10fu);
    u32 slen = 0;
    while (slen < 8u && fn[slen] && fn[slen] != '.') {
        char c = fn[slen];
        if (c >= 'a' && c <= 'z') c = (char)(c - 'a' + 'A');
        stem[slen++] = c;
    }
    if (slen < 7u) return 0;
    stem[slen] = 0;

    /* Recording date/time matching appFw 0x02c69284 & 0x02c694b0 */
    u32 year = 0, mon = 0, day = 0, hr = 0, min = 0, sec = 0;
    if (slot[0xa7eu]) {
        int16_t yr = 0;
        memcpy(&yr, slot + 0xa82u, 2u);
        year = (u32)(yr > 0 ? yr : 0);
        mon  = slot[0xa84u];
        day  = slot[0xa85u];
        hr   = slot[0xa86u];
        min  = slot[0xa87u];
        sec  = slot[0xa88u];
    } else if (slot[0xa8cu]) {
        int16_t yr = 0;
        memcpy(&yr, slot + 0xa90u, 2u);
        year = (u32)(yr > 0 ? yr : 0);
        mon  = slot[0xa92u];
        day  = slot[0xa93u];
        hr   = slot[0xa94u];
        min  = slot[0xa95u];
        sec  = slot[0xa96u];
    } else {
        u16 yr = 0;
        memcpy(&yr, slot + 0x24u, 2u);
        year = yr;
        mon  = slot[0x26u];
        day  = slot[0x27u];
        hr   = slot[0x28u];
        min  = slot[0x29u];
        sec  = slot[0x2au];
    }
    return c6_fmt_datetime(date, year, mon, day, hr, min, sec);
}

__attribute__((used, noinline))
static void c6_pb_translator_hook(void *self, void *view_param, void *param, void *model) {
    __atomic_fetch_add(&g_photo.in_flight, 1u, __ATOMIC_ACQ_REL);

    /* Run stock translator (including FL23's hook at 0x02c91f38) completely untouched first! */
    typedef void (*orig_pb_fn)(void *, void *, void *, void *);
    ((orig_pb_fn)(g_c6.bias + RVA_STUB_PB_ORIG))(self, view_param, param, model);

    if (__atomic_load_n(&g_c6.hooks_installed, __ATOMIC_ACQUIRE) && view_param && model) {
        u32 *res_id_ptr = (u32 *)((u8 *)view_param + 0x3cu);
        if (*res_id_ptr == C6_PB_STOCK_ST_ID) {
            const u8 *m = (const u8 *)model;
            u32 active = *(const u32 *)(m + 0x40d0u);
            if (active <= 1u) {
                const u8 *slot = m + (size_t)active * 0x2068u;
                u8 avail = slot[0xc38u];
                u32 mode = *(const u32 *)(slot + 0xc3cu);
                if (avail == 1u && mode == 0u) {
                    __atomic_fetch_add(&g_photo.pb_icon_queries, 1u, __ATOMIC_RELAXED);
                    char folder[9], stem[9], date[20];
                    u8 has_lut = 0u;
                    u8 mask[PB_LOOK_ICON_BYTES];
                    u32 mask_crc = 0u;
                    if (c6_pb_extract_model_key(m, folder, stem, date) &&
                        c6_pb_cache_get(folder, stem, date, &has_lut, mask, &mask_crc)) {
                        if (has_lut) {
                            u32 dyn_id = c6_photo_ensure_pb_sprite(mask, mask_crc);
                            if (dyn_id != 0u && dyn_id != 0xffffffffu) {
                                *res_id_ptr = dyn_id;
                                __atomic_fetch_add(&g_photo.pb_icon_hits, 1u, __ATOMIC_RELAXED);
                            }
                        }
                    } else {
                        __atomic_fetch_add(&g_photo.pb_icon_misses, 1u, __ATOMIC_RELAXED);
                    }
                }
            }
        }
    }

    __atomic_fetch_sub(&g_photo.in_flight, 1u, __ATOMIC_ACQ_REL);
}

/* ---- Hook: scr7036_0030_controller physical Center / OK key (0x04ecf238 -> 0x02a12894) ----
 * Sony's native Center/OK handler closes the editor straight back to live preview (0x2fc) or
 * parent menu (0x2ff) when the current field is not inhibited, bypassing the 0x03010000 touch
 * softkey handler (0x02a122a8). Commit our draft BEFORE Sony closes the screen so c6_on_close
 * does not discard the user's confirmed choice back to pre_open_slot. */
__attribute__((used, noinline))
static u32 c6_on_center_ok(void *ctrl, const void *evt) {
    typedef u32 (*orig_fn)(void *, const void *);
    __atomic_fetch_add(&g_photo.in_flight, 1u, __ATOMIC_ACQ_REL);
    int committed = 0;
    if (__atomic_load_n(&g_c6.hooks_installed, __ATOMIC_ACQUIRE) &&
        __atomic_load_n(&g_c6.editor_open, __ATOMIC_ACQUIRE) &&
        !c6_is_inhibited(ctrl)) {
        __atomic_store_n(&g_c6.editor_open, 0u, __ATOMIC_RELEASE);
        c6_commit_editor_choice();
        __atomic_fetch_add(&g_photo.center_ok_commits, 1u, __ATOMIC_RELAXED);
        committed = 1;
    }
    u32 ret = ((orig_fn)(g_c6.bias + RVA_FN_ON_CENTER_OK))(ctrl, evt);
    if (committed) c6_trigger_live_cp_sync();
    __atomic_fetch_sub(&g_photo.in_flight, 1u, __ATOMIC_ACQ_REL);
    return ret;
}

/* ---- Patch setup, apply, and atomic revert ---- */
static int c6_set_got_rec(struct pb_patch_record *r, const struct pb_host_api *host,
                          u64 got_va, u64 expected_resolved_va, u64 plt_lo, u64 plt_hi,
                          u64 hook_va, u32 flags) {
    u64 cur = 0;
    if (host->mem_read_safe(got_va, &cur, 8u) != 0) return 0;
    if (cur != expected_resolved_va && !(cur >= plt_lo && cur < plt_hi)) return 0;
    memset(r, 0, sizeof(*r));
    r->rva = got_va - host->app_bias; /* unsigned 64-bit delta: bias + rva == got_va */
    r->len = 8u;
    r->flags = flags;
    memcpy(r->before, &cur, 8u);
    memcpy(r->after, &hook_va, 8u);
    return 1;
}

static void c6_photo_install_hooks(const struct pb_host_api *host) {
    u64 det = 0;

    /* 0. Install appFw physical Center/OK confirm hook (0x04ecf238 -> 0x02a12894) */
    {
        u64 cur_ok = 0;
        u64 exp_ok = host->app_bias + RVA_FN_ON_CENTER_OK;
        if (host->mem_read_safe(host->app_bias + RVA_PTR_ON_CENTER_OK, &cur_ok, 8u) == 0 &&
            cur_ok == exp_ok) {
            set_relro_ptr_rec(&g_photo.center_ok_rec, RVA_PTR_ON_CENTER_OK,
                              RVA_FN_ON_CENTER_OK, (u64)(uintptr_t)&c6_on_center_ok);
            long rc_ok = host->patch_apply(&g_photo.center_ok_rec, 1u, &det);
            if (rc_ok == PB_OK || rc_ok == PB_OK_ALREADY) {
                g_photo.center_ok_hook_ready = 1u;
            } else if (!g_photo.init_err) {
                g_photo.init_err = -12;
            }
        } else if (!g_photo.init_err) {
            g_photo.init_err = -13;
        }
    }

    /* 1. Install appFw PB_TRANSLATOR hook (zero overlap with FL23 0x02c91f38) */
    static const u32 exp_pb[4] = {0x91401060u, 0xa9bc7bfdu, 0x910003fdu, 0xb940d000u};
    if (c6_verify_words4(host, host->app_bias + RVA_FN_PB_TRANSLATOR, exp_pb)) {
        set_tramp_rec(&g_photo.pb_tramps[0], RVA_TRAMP_PB_ICON, (u64)(uintptr_t)&c6_pb_translator_hook);
        memset(&g_photo.pb_tramps[1], 0, sizeof(g_photo.pb_tramps[1]));
        g_photo.pb_tramps[1].rva = RVA_STUB_PB_ORIG;
        g_photo.pb_tramps[1].len = 8u;
        g_photo.pb_tramps[1].flags = 1u;
        u32 stub[2] = {exp_pb[0], encode_b(RVA_STUB_PB_ORIG + 4u, RVA_FN_PB_TRANSLATOR_RESUME)};
        memcpy(g_photo.pb_tramps[1].after, stub, 8u);

        memset(&g_photo.pb_hook_rec, 0, sizeof(g_photo.pb_hook_rec));
        g_photo.pb_hook_rec.rva = RVA_FN_PB_TRANSLATOR;
        g_photo.pb_hook_rec.len = 4u;
        g_photo.pb_hook_rec.flags = 1u;
        u32 orig_w = exp_pb[0];
        u32 br_w = encode_b(RVA_FN_PB_TRANSLATOR, RVA_TRAMP_PB_ICON);
        memcpy(g_photo.pb_hook_rec.before, &orig_w, 4u);
        memcpy(g_photo.pb_hook_rec.after, &br_w, 4u);

        long rc1 = host->patch_apply(g_photo.pb_tramps, 2u, &det);
        if (rc1 == PB_OK || rc1 == PB_OK_ALREADY) {
            long rc2 = host->patch_apply(&g_photo.pb_hook_rec, 1u, &det);
            if (rc2 == PB_OK || rc2 == PB_OK_ALREADY) {
                g_photo.pb_hook_ready = 1u;
            } else {
                (void)host->patch_revert(g_photo.pb_tramps, 2u, &det);
                g_photo.init_err = -11;
            }
        } else {
            g_photo.init_err = -10;
        }
    } else {
        g_photo.init_err = -9;
    }

    /* 2. Locate and verify libmpr.so (fail-closed: if not mapped or prologues differ, skip cleanly) */
    u64 mpr = 0;
    u32 got_ro = 1u;
    if (c6_find_libmpr_maps(&mpr, &got_ro) != 0 || !mpr || (mpr & 4095u)) {
        if (!g_photo.init_err) g_photo.init_err = -1;
        return;
    }

    static const u32 exp_cap[4] = {0xd1400bffu, 0xd12003ffu, 0xa9ba7bfdu, 0x910003fdu};
    static const u32 exp_rec[4] = {0xd1400bffu, 0xd282948cu, 0xd10483ffu, 0xd28294adu};
    static const u32 exp_xfr[4] = {0xa9ad7bfdu, 0x910003fdu, 0xa9025bf5u, 0x910223b5u};
    static const u32 exp_rd [4] = {0xd14007ffu, 0x52866001u, 0xd12303ffu, 0xa9ba7bfdu};
    static const u32 exp_gri[4] = {0xd12283ffu, 0xa9ba7bfdu, 0x910003fdu, 0xa9025bf5u};
    static const u32 exp_ana[4] = {0xa9bc7bfdu, 0x910003fdu, 0xa90153f3u, 0xaa0003f3u};

    if (!c6_verify_words4(host, mpr + MPR_FN_CAPTURE, exp_cap) ||
        !c6_verify_words4(host, mpr + MPR_FN_RECORD_STILL, exp_rec) ||
        !c6_verify_words4(host, mpr + MPR_FN_MAKE_TRANSFER, exp_xfr) ||
        !c6_verify_words4(host, mpr + MPR_FN_PLAY_READ_DATA, exp_rd) ||
        !c6_verify_words4(host, mpr + MPR_FN_GET_RECORD_INFO, exp_gri) ||
        !c6_verify_words4(host, mpr + MPR_FN_LIBSTILL_ANA_IF, exp_ana)) {
        g_photo.init_err = -2;
        return;
    }

    g_photo.libmpr_base = mpr;
    u64 a_plt0 = host->app_bias + RVA_APPFW_PLT_START;
    u64 a_plt1 = host->app_bias + RVA_APPFW_PLT_END;
    u64 m_plt0 = mpr + MPR_PLT_START;
    u64 m_plt1 = mpr + MPR_PLT_END;

    if (!c6_set_got_rec(&g_photo.mpr_hooks[0], host, host->app_bias + RVA_GOT_APPFW_CAPTURE,
                        mpr + MPR_FN_CAPTURE, a_plt0, a_plt1, (u64)(uintptr_t)&c6_mpr_capture_hook, 0u) ||
        !c6_set_got_rec(&g_photo.mpr_hooks[1], host, mpr + MPR_GOT_RECORD_STILL,
                        mpr + MPR_FN_RECORD_STILL, m_plt0, m_plt1, (u64)(uintptr_t)&c6_mpr_record_still_hook, 0u) ||
        !c6_set_got_rec(&g_photo.mpr_hooks[2], host, mpr + MPR_GOT_MAKE_TRANSFER,
                        mpr + MPR_FN_MAKE_TRANSFER, m_plt0, m_plt1, (u64)(uintptr_t)&c6_mpr_make_transfer_hook, 0u) ||
        !c6_set_got_rec(&g_photo.mpr_hooks[3], host, mpr + MPR_GOT_PLAY_READ_DATA,
                        mpr + MPR_FN_PLAY_READ_DATA, 0u, 0u, (u64)(uintptr_t)&c6_mpr_play_read_data_hook,
                        got_ro ? 2u : 0u) ||
        !c6_set_got_rec(&g_photo.mpr_hooks[4], host, mpr + MPR_GOT_GET_RECORD_INFO,
                        mpr + MPR_FN_GET_RECORD_INFO, m_plt0, m_plt1, (u64)(uintptr_t)&c6_mpr_get_record_info_hook, 0u) ||
        !c6_set_got_rec(&g_photo.mpr_hooks[5], host, mpr + MPR_GOT_LIBSTILL_ANA_IF,
                        mpr + MPR_FN_LIBSTILL_ANA_IF, m_plt0, m_plt1, (u64)(uintptr_t)&c6_mpr_libstill_ana_hook, 0u)) {
        g_photo.init_err = -3;
        return;
    }

    long rc = host->patch_apply(g_photo.mpr_hooks, C6_PHOTO_MPR_HOOKS, &det);
    if (rc != PB_OK && rc != PB_OK_ALREADY) {
        g_photo.init_err = -4;
        return;
    }
    g_photo.mpr_hook_count = C6_PHOTO_MPR_HOOKS;
    g_photo.photo_hooks_ready = 1u;
}

static long c6_photo_revert_hooks(const struct pb_host_api *host, u64 *det) {
    if (g_photo.center_ok_hook_ready) {
        long rc_ok = host->patch_revert(&g_photo.center_ok_rec, 1u, det);
        if (rc_ok != PB_OK) return rc_ok;
        g_photo.center_ok_hook_ready = 0u;
    }
    if (g_photo.photo_hooks_ready && g_photo.mpr_hook_count) {
        long rc = host->patch_revert(g_photo.mpr_hooks, g_photo.mpr_hook_count, det);
        if (rc != PB_OK) return rc;
        g_photo.photo_hooks_ready = 0u;
        g_photo.mpr_hook_count = 0u;
    }
    if (g_photo.pb_hook_ready) {
        long rc1 = host->patch_revert(&g_photo.pb_hook_rec, 1u, det);
        if (rc1 != PB_OK) return rc1;
        /* Drain in-flight hook invocations before reverting RX cave trampolines */
        for (u32 t = 0; t < 200u && __atomic_load_n(&g_photo.in_flight, __ATOMIC_ACQUIRE) != 0u; ++t) {
            sleep_ms(1u);
        }
        long rc2 = host->patch_revert(g_photo.pb_tramps, 2u, det);
        if (rc2 != PB_OK) return rc2;
        g_photo.pb_hook_ready = 0u;
    } else {
        for (u32 t = 0; t < 200u && __atomic_load_n(&g_photo.in_flight, __ATOMIC_ACQUIRE) != 0u; ++t) {
            sleep_ms(1u);
        }
    }
    /* Cancel any pending jobs and detach all private playback sprites */
    c6_spin_lock(&g_photo.job_lock);
    for (u32 i = 0; i < C6_PHOTO_JOB_CAP; ++i) {
        if (g_photo.jobs[i].active == 2u) (void)pb_photo_cancel(&g_photo.jobs[i].job);
        g_photo.jobs[i].active = 0u;
        g_photo.jobs[i].param = 0;
    }
    c6_spin_unlock(&g_photo.job_lock);
    c6_photo_release_pb_sprites();
    return PB_OK;
}

static void c6_photo_append_status_json(struct pb_buf *j) {
    jb_str(j, ",\"photo_hooks_ready\":"); jb_u64(j, g_photo.photo_hooks_ready);
    jb_str(j, ",\"pb_hook_ready\":"); jb_u64(j, g_photo.pb_hook_ready);
    jb_str(j, ",\"center_ok_hook_ready\":"); jb_u64(j, g_photo.center_ok_hook_ready);
    jb_str(j, ",\"center_ok_commits\":"); jb_u64(j, g_photo.center_ok_commits);
    jb_str(j, ",\"photo_init_err\":"); jb_i64(j, (i64)g_photo.init_err);
    jb_str(j, ",\"photo_capture_calls\":"); jb_u64(j, g_photo.capture_calls);
    jb_str(j, ",\"photo_capture_lut\":"); jb_u64(j, g_photo.capture_lut_armed);
    jb_str(j, ",\"photo_capture_stock\":"); jb_u64(j, g_photo.capture_stock_skipped);
    jb_str(j, ",\"photo_record_begun\":"); jb_u64(j, g_photo.record_begun);
    jb_str(j, ",\"photo_record_skipped\":"); jb_u64(j, g_photo.record_skipped);
    jb_str(j, ",\"photo_xmp_jpg\":"); jb_u64(j, g_photo.xmp_stamped_jpg);
    jb_str(j, ",\"photo_xmp_arw\":"); jb_u64(j, g_photo.xmp_stamped_arw);
    jb_str(j, ",\"photo_xmp_failed\":"); jb_u64(j, g_photo.xmp_finish_failed);
    jb_str(j, ",\"photo_xmp_skipped\":"); jb_u64(j, g_photo.xmp_skipped);
    jb_str(j, ",\"pb_ana_reads\":"); jb_u64(j, g_photo.pb_ana_reads);
    jb_str(j, ",\"pb_ana_lut_hits\":"); jb_u64(j, g_photo.pb_ana_lut_hits);
    jb_str(j, ",\"pb_ana_stock_hits\":"); jb_u64(j, g_photo.pb_ana_stock_hits);
    jb_str(j, ",\"pb_icon_queries\":"); jb_u64(j, g_photo.pb_icon_queries);
    jb_str(j, ",\"pb_icon_hits\":"); jb_u64(j, g_photo.pb_icon_hits);
    jb_str(j, ",\"pb_icon_misses\":"); jb_u64(j, g_photo.pb_icon_misses);
    jb_str(j, ",\"pb_icon_created\":"); jb_u64(j, g_photo.pb_icon_created);
    jb_str(j, ",\"pb_icon_errors\":"); jb_u64(j, g_photo.pb_icon_errors);
    jb_str(j, ",\"pb_icon_last_err\":"); jb_i64(j, (i64)g_photo.pb_icon_last_err);
}

#endif /* PB_C6_PHOTO_HOOK_H */
