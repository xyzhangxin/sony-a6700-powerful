#ifndef PB_FREESTANDING_H
#define PB_FREESTANDING_H
#include "sha256.h"
static int pb_memeq(const u8 *a, const u8 *b, u64 n) {
    u8 diff = 0;
    for (u64 i = 0; i < n; ++i) diff |= a[i] ^ b[i];
    return diff == 0;
}

static int pb_streq(const char *a, const char *b, u32 max_n) {
    for (u32 i = 0; i < max_n; ++i) {
        if (a[i] != b[i]) return 0;
        if (!a[i]) return 1;
    }
    return 1;
}

static int pb_strcmp(const char *a, const char *b, u32 max_n) {
    for (u32 i = 0; i < max_n; ++i) {
        u8 ca = (u8)a[i], cb = (u8)b[i];
        if (ca != cb) return (int)ca - (int)cb;
        if (!ca) return 0;
    }
    return 0;
}

static u32 pb_strlen(const char *s, u32 max_n) {
    u32 n = 0;
    while (n < max_n && s[n]) ++n;
    return n;
}

static void pb_strcopy(char *dst, const char *src, u32 cap) {
    if (!cap) return;
    u32 i = 0;
    while (i + 1u < cap && src[i]) {
        dst[i] = src[i];
        ++i;
    }
    while (i < cap) dst[i++] = 0;
}

static int pb_ends_with(const char *s, const char *suf) {
    u32 sl = pb_strlen(s, 255), fl = pb_strlen(suf, 32);
    if (sl < fl) return 0;
    return pb_streq(s + sl - fl, suf, fl);
}

static u32 pb_crc32(const u8 *p, u64 n) {
    u32 crc = ~0u;
    for (u64 i = 0; i < n; ++i) {
        crc ^= p[i];
        for (u32 b = 0; b < 8u; ++b) crc = (crc >> 1) ^ (0xedb88320u & -(crc & 1u));
    }
    return ~crc;
}

static void pb_sha256_calc(const u8 *p, u32 n, u8 out[32]) {
    SHA256 s;
    sha_init(&s);
    sha_add(&s, p, n);
    sha_end(&s, out);
}

static u64 pb_u64_le(const u8 *p) {
    u64 v = 0;
    for (u32 i = 0; i < 8u; ++i) v |= (u64)p[i] << (i * 8u);
    return v;
}

/* ---- AArch64 Linux Syscalls ---- */
static long pb_sc(long nr, long a, long b, long c, long d, long e, long f) {
    register long x0 __asm__("x0") = a;
    register long x1 __asm__("x1") = b;
    register long x2 __asm__("x2") = c;
    register long x3 __asm__("x3") = d;
    register long x4 __asm__("x4") = e;
    register long x5 __asm__("x5") = f;
    register long x8 __asm__("x8") = nr;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5), "r"(x8) : "memory", "cc");
    return x0;
}

#define SYS_RENAMEAT    38
#define SYS_FACCESSAT   48
#define SYS_OPENAT      56
#define SYS_CLOSE       57
#define SYS_PIPE2       59
#define SYS_GETDENTS64  61
#define SYS_LSEEK       62
#define SYS_READ        63
#define SYS_WRITE       64
#define SYS_PREAD64     67
#define SYS_FSYNC       82
#define SYS_NANOSLEEP   101
#define SYS_CLOCK_GET   113
#define SYS_GETPID      172
#define SYS_MUNMAP      215
#define SYS_MMAP        222
#define SYS_MPROTECT    226

#define AT_FDCWD        (-100L)
#define O_RDONLY        0x00000L
#define O_WRONLY        0x00001L
#define O_CREAT         0x00040L
#define O_TRUNC         0x00200L
#define O_DIRECTORY     0x04000L /* ARM64 UAPI */
#define O_CLOEXEC       0x80000L

static u64 pb_now_ns(void) {
    u64 ts[2] = {0, 0};
    if (pb_sc(SYS_CLOCK_GET, 1, (long)ts, 0, 0, 0, 0) != 0) return 0;
    return ts[0] * 1000000000ULL + ts[1];
}

static void pb_sleep_ms(u32 ms) {
    if (!ms) return;
    u64 req[2] = { ms / 1000u, (u64)(ms % 1000u) * 1000000ULL };
    (void)pb_sc(SYS_NANOSLEEP, (long)req, 0, 0, 0, 0, 0);
}

static int pb_file_exists(const char *path) {
    return pb_sc(SYS_FACCESSAT, AT_FDCWD, (long)path, 0, 0, 0, 0) == 0;
}

static long pb_read_all(const char *path, u8 *buf, u64 cap, u64 *out_len) {
    long fd = pb_sc(SYS_OPENAT, AT_FDCWD, (long)path, O_RDONLY | O_CLOEXEC, 0, 0, 0);
    if (fd < 0) return fd;
    long sz = pb_sc(SYS_LSEEK, fd, 0, 2 /* SEEK_END */, 0, 0, 0);
    if (sz < 0 || (u64)sz > cap) {
        pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
        return sz < 0 ? sz : -27;
    }
    u64 off = 0;
    while (off < (u64)sz) {
        long r = pb_sc(SYS_PREAD64, fd, (long)(buf + off), (long)((u64)sz - off), (long)off, 0, 0);
        if (r == -4) continue;
        if (r <= 0) {
            pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
            return r < 0 ? r : -5;
        }
        off += (u64)r;
    }
    pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
    if (out_len) *out_len = off;
    return 0;
}

static long pb_write_sync(const char *path, const u8 *buf, u64 len) {
    long fd = pb_sc(SYS_OPENAT, AT_FDCWD, (long)path, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0600, 0, 0);
    if (fd < 0) return fd;
    u64 off = 0;
    while (off < len) {
        long w = pb_sc(SYS_WRITE, fd, (long)(buf + off), (long)(len - off), 0, 0, 0);
        if (w == -4) continue;
        if (w <= 0) {
            pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
            return w < 0 ? w : -5;
        }
        off += (u64)w;
    }
    long s = pb_sc(SYS_FSYNC, fd, 0, 0, 0, 0, 0);
    long c = pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
    return s ? s : c;
}


#endif
