/* Included in the installer setting helper only. No caller-supplied path or
 * digest. The requested code only selects an approved row. Never reset the A/B directory, shell or menu data. */
#define CORE_DIR "/setting/pb/core"
#define STATE CORE_DIR "/state.bin"
#define BACKUP CORE_DIR "/state.1023.bak"
static int absent(const char *path) {
    long fd = sc(56, -100, (long)path, 0x20800, 0);
    if (fd >= 0) sc(57, fd, 0, 0, 0);
    return fd == -2;
}

static int matches(const char *path, u64 size, const u8 *expected) {
    long fd = sc(56, -100, (long)path, 0x20800, 0);
    if (fd < 0) return 0;
    SHA256 s; sha_init(&s);
    u8 hash[32];
    int ok = 0;
    for (u32 i = 0; i < 512; ++i) {
        long n = sc(63, fd, (long)io_buf, CHUNK_MAX, 0);
        if (n == -4) continue;
        if (n < 0 || (u64)n > size) break;
        if (!n) {
            sha_end(&s, hash);
            ok = !size;
            for (u32 j = 0; j < 32; ++j) if (hash[j] != expected[j]) ok = 0;
            break;
        }
        sha_add(&s, io_buf, (u32)n);
        size -= n;
    }
    sc(57, fd, 0, 0, 0);
    return ok;
}

/* The historical backup name is part of the on-device format. Never
 * replace an existing archive, including one made by an older helper. */
static long confirmed_slot(u64 retire_code, u64 *out) {
    int archived = absent(STATE);
    if (!absent(CORE_DIR "/pending.a1") || !absent(archived ? STATE : BACKUP))
        return -74;
    const struct Slot *slot = 0;
    for (u32 i = 0; i < sizeof(slots_approved) / sizeof(slots_approved[0]); ++i) {
        const struct Slot *candidate = &slots_approved[i];
        if (retire_code && candidate->code != retire_code) continue;
        if (matches(archived ? BACKUP : STATE, 128, candidate->state)) {
            slot = candidate;
            break;
        }
    }
    if (!slot || !matches(CORE_DIR "/confirmed.a1", slot->bytes, slot->runtime)) return -74;
    if (retire_code) {
        if (archived || !matches(DSTP, target_size, target_digest)) return -16;
        long fd = sc(56, -100, (long)CORE_DIR, 0x24000, 0);
        if (fd < 0) return fd;
        long rc = sc(38, -100, (long)STATE, -100, (long)BACKUP);
        if (!rc) rc = sc(82, fd, 0, 0, 0);
        sc(57, fd, 0, 0, 0);
        if (rc) return rc;
        archived = 1;
    }
    out[2] = archived ? 2 : 3;
    for (u32 i = 0; i < 32; ++i) rep_buf[32+i] = slot->state[i];
    return 0;
}
