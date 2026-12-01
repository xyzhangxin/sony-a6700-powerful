/* Offline candidate for a preallocated, independently durable /setting file.
 * Call from a background worker after thaw. The resume boundary clears ready. */
typedef unsigned int u32;
typedef unsigned long long u64;

enum { PAGE_BYTES = 4096, SLOT_STRIDE = 16384, SLOTS = 3, FILE_BYTES = SLOT_STRIDE * SLOTS };
enum { OPENAT = 56, CLOSE = 57, LSEEK = 62, PREAD = 67, PWRITE = 68, FSYNC = 82, FLOCK = 32 };
/* ARM64 O_CLOEXEC | O_NOFOLLOW | O_DIRECT | O_RDWR, without O_CREAT. */
enum { FLAGS = 0x98002 };
static const char JOURNAL[] = "/setting/fl23gen";
static const u64 GEN_LIMIT = 1ull << 62;
static const u64 SLOT_TAG = 0x314e454733324c46ull;

static long call(long nr, long a, long b, long c, long d) {
    register long x8 __asm__("x8") = nr;
    register long x0 __asm__("x0") = a, x1 __asm__("x1") = b;
    register long x2 __asm__("x2") = c, x3 __asm__("x3") = d;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3) : "memory", "cc");
    return x0;
}

static u64 read_record(const u64 *block, u32 slot) {
    u64 generation = block[2];
    if (block[0] != SLOT_TAG || block[1] != slot || !generation || generation >= GEN_LIMIT)
        return 0;
    for (u32 i = 2; i < PAGE_BYTES / sizeof(u64); i += 2)
        if (block[i] != generation || block[i + 1] != ~generation) return 0;
    return generation;
}

static int replace_record(long fd, u64 *block, u32 slot, u64 generation) {
    block[0] = SLOT_TAG;
    block[1] = slot;
    for (u32 i = 2; i < PAGE_BYTES / sizeof(u64); i += 2) {
        block[i] = generation;
        block[i + 1] = ~generation;
    }
    long offset = slot * SLOT_STRIDE;
    if (call(PWRITE, fd, (long)block, PAGE_BYTES, offset) != PAGE_BYTES ||
        call(FSYNC, fd, 0, 0, 0)) return 0;
    return call(PREAD, fd, (long)block, PAGE_BYTES, offset) == PAGE_BYTES &&
           read_record(block, slot) == generation;
}

/* Return zero on any ambiguity. Publish the result only after two committed
 * copies. A previously issued highest value survives a single lost record. */
u64 fl23_issue_boot_generation(u64 floor, u64 *scratch) {
    if (!scratch || ((u64)scratch & (PAGE_BYTES - 1)) || floor >= GEN_LIMIT) return 0;
    long fd = call(OPENAT, -100, (long)JOURNAL, FLAGS, 0);
    if (fd < 0) return 0;
    u64 issued = 0;
    if (call(FLOCK, fd, 6, 0, 0) || call(LSEEK, fd, 0, 2, 0) != FILE_BYTES) goto close;

    u64 values[SLOTS], highest = 0;
    u32 valid = 0, oldest = 0, newest = 0;
    for (u32 slot = 0; slot < SLOTS; ++slot) {
        if (call(PREAD, fd, (long)scratch, PAGE_BYTES, slot * SLOT_STRIDE) != PAGE_BYTES) goto close;
        u64 value = read_record(scratch, slot);
        values[slot] = value;
        valid += value != 0;
        if (value > highest) {
            highest = value;
            newest = slot;
        }
        if (value < values[oldest]) oldest = slot;
    }
    if (valid < 2 || highest < floor || highest == GEN_LIMIT - 1) goto close;

    /* A tie can leave both indices at zero. Preserve one maximum record
     * across both writes and always write the oldest available slot first. */
    if (oldest == newest) oldest = (newest + 1) % SLOTS;
    u32 other = SLOTS - oldest - newest;
    u64 next = highest + 1;
    if (replace_record(fd, scratch, oldest, next) && replace_record(fd, scratch, other, next)) issued = next;
close:
    if (call(CLOSE, fd, 0, 0, 0)) return 0;
    return issued;
}

/* This layout starts at the existing 16-byte-aligned App boot phase. The
 * high half of phase belongs to the pre-thaw owner, the low half to AppFw. */
typedef struct {
    u64 phase, ready, stock_row, retired_floor;
} BootJournal;

/* The kernel calls this through the current App's verified alias while all
 * its tasks are frozen. The floor survives, but no old completion can set
 * a readiness bit while the ready word is zero. Any saved-look or deferred
 * dispatch state in [0x40, 0x128) is cleared for the new generation. */
u64 fl23_reset_boot_journal(BootJournal *state) {
    if (!state || ((u64)state & 15)) return 0;
    u64 previous = state->ready >> 2;
    if (previous > state->retired_floor) state->retired_floor = previous;
    u64 cookie = state->phase >> 32;
    if (cookie != 0xffffffffu) ++cookie;
    state->phase = cookie << 32; /* Only this boot's App may record its acceptance. */
    __atomic_store_n(&state->ready, 0, __ATOMIC_RELEASE);
    if (((u64)state & (PAGE_BYTES - 1)) <= PAGE_BYTES - 0x128u) {
        volatile u64 *reserved = (volatile u64 *)((unsigned char *)state + 0x40u);
        for (u32 i = 0; i < (0x128u - 0x40u) / sizeof(u64); ++i) reserved[i] = 0;
    }
    return state->retired_floor;
}

/* Check the kernel's cookie and the empty gate in one native exclusive
 * transaction. An older worker can resume after the reset, including in
 * between its final file syscall and the readiness publication. */
static int publish_current(BootJournal *state, u64 expected_phase, u64 ready) {
    for (u32 attempt = 0; attempt < 3; ++attempt) {
        u64 phase, prior;
        u32 retry;
        __asm__ volatile("ldaxp %0, %1, [%2]"
                         : "=&r"(phase), "=&r"(prior) : "r"(state) : "memory");
        if (phase != expected_phase || prior) {
            __asm__ volatile("clrex" ::: "memory");
            return 0;
        }
        __asm__ volatile("stlxp %w0, %1, %2, [%3]"
                         : "=&r"(retry) : "r"(phase), "r"(ready), "r"(state) : "memory");
        if (!retry) return 1;
    }
    return 0;
}

static int valid_boot_phase(u64 phase) {
    u32 marker = (u32)phase;
    u64 cookie = phase >> 32;
    /* Factory WBI2 snapshots start with cookie==0 and record marker==2 at
     * POST_ACCEPT_CALL; post-reset snapshots (cookie>0) require marker==2. */
    return cookie != 0xffffffffu && (cookie ? marker == 2u : (marker == 1u || marker == 2u));
}

/* Invoke once the original cold or accepted-restore boundary has confirmed
 * this App. The caller provides a page owned by the background worker. */
static u64 bind_boot_phase(BootJournal *state, u64 *scratch, u64 phase) {
    if (!valid_boot_phase(phase) ||
        __atomic_load_n(&state->phase, __ATOMIC_ACQUIRE) != phase ||
        __atomic_load_n(&state->ready, __ATOMIC_ACQUIRE)) return 0;
    u64 generation = fl23_issue_boot_generation(state->retired_floor, scratch);
    return generation && publish_current(state, phase, generation << 2) ? generation : 0;
}

u64 fl23_bind_boot_journal(BootJournal *state, u64 *scratch) {
    if (!state || ((u64)state & 15)) return 0;
    return bind_boot_phase(state, scratch, __atomic_load_n(&state->phase, __ATOMIC_ACQUIRE));
}
