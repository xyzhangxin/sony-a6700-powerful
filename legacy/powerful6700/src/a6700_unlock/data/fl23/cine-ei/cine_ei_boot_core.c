/* Self-contained boot-time RAM publisher for Sony ILCE-6700 (v2.00) Cine EI / Cine EI Quick.
 *
 * Runs as Stage 5 inside /setting/fl23 right after FL23 (Stage 3) and custom-sound menu (Stage 4).
 * Zero firmware writes, zero WBI writes, zero CP writes, zero libc dependencies.
 *
 * Capabilities:
 * - Dynamically detects FL23 relocated exclusion counters (owned+0x1210C0) or stock counters (bias+0x8CF60C0).
 * - Waits boundedly for native Support/Value/Default hash maps and Shadow pointer readiness.
 * - WBI2 fast-resume idempotency: recognizes already-published state -> 0 forks, 0 freezes, 0 pokes.
 * - Strict fresh pre-state verification (81 fixed sites, 114 exclusion slots/58 active counters,
 *   3 HIGH anchors, 7 support nodes, 6 default nodes, shadow/profiles/active clamps,
 *   Layer3 LAX/DZ guards, 0x2bd NOT_SET + native Log active guard, 4 RW .data supplement pointers,
 *   No1148_CineEIBaseISO 260/444/176/35 bottom-bar rect).
 * - Parent-side pre-clone quiescence (0 forks while any thread is in D-state or churning).
 * - Stop-the-world child (clone + PTRACE_SEIZE + stack-bounds PC/LR code-range check +
 *   stopped-cohort guard recheck + fl23_commit_words atomic write/verify/rollback + full detach).
 */
#include "cine-ei-boot-spec.h"
#include "fl23_stack_bounds.h"

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef unsigned long u64;

#define CINE_BOOT_MAGIC          0x314945454e494346ULL /* "FCINEEI1" */
#define CINE_BOOT_VERSION        1u
#define CINE_USER_LIMIT          0x8000000000ULL
#define CINE_MAX_PLAN_WORDS      512u
#define CINE_MAX_TASKS           512u
#define CINE_SHARED_BYTES        0x60000ULL /* 384 KiB */
#define CINE_STOP_BUDGET_NS      1500000000ULL
#define CINE_QUIESCE_MAX_POLLS   150u
#define CINE_MAP_READY_MAX_POLLS 60u
#define CINE_MAX_D_RETRIES       40u
#define CINE_MAX_OTHER_RETRIES   10u

/* Outcome codes stored in req->outcome */
#define CINE_OUT_NONE              0u
#define CINE_OUT_PUBLISHED         1u
#define CINE_OUT_ALREADY_PUBLISHED 2u
#define CINE_OUT_REFUSED_GUARD     3u
#define CINE_OUT_REFUSED_TRANSIENT 4u
#define CINE_OUT_ROLLED_BACK       5u
#define CINE_OUT_ERROR             6u

/* Child status codes (aligned with FL23 Stage 3 conventions) */
#define CHILD_OK              0u
#define CHILD_D_STATE         5u
#define CHILD_BUDGET          7u
#define CHILD_SEIZE_FAIL      8u
#define CHILD_INTR_FAIL       9u
#define CHILD_WAIT_FAIL       10u
#define CHILD_CHURN           11u
#define CHILD_MAPS_FAIL       12u
#define CHILD_REGS_FAIL       13u
#define CHILD_DETACH_FAIL     14u
#define CHILD_CODE_BUSY       15u
#define CHILD_GUARD_MISMATCH  16u
#define CHILD_COMMIT_ROLLED   17u
#define CHILD_COMMIT_UNCERTAIN 18u

struct cine_ei_boot_request {
    u64 magic;
    u64 version;
    u64 generation;
    u64 bias;
    u64 owned_in;
    u64 outcome;
    u64 status;
    u64 detail;
    u64 fl23_relocated;
    u64 counter_base;
    u64 owned_detected;
    u64 words_planned;
    u64 words_written;
    u64 attempts;
    u64 pre_quiesce_skips;
    u64 d_state_refusals;
    u64 busy_refusals;
    u64 threads_total;
    u64 threads_seized;
    u64 threads_detached;
    u64 t_entry_ns;
    u64 t_maps_ready_ns;
    u64 t_quiescent_ns;
    u64 t_done_ns;
    u64 freeze_ns;
    u64 last_child_status;
    u64 last_child_detail;
    u64 commit_phase;
    u64 commit_error;
    u64 rollback_verified;
    u64 uncertain;
    u64 controller_unresolved;
};
_Static_assert(sizeof(struct cine_ei_boot_request) == 256, "cine_ei_boot_request must be 256 bytes");

struct cine_plan_word {
    u64 address;
    u64 expected;
    u64 guard_mask;
    u64 desired;
    u64 write_mask;
};

/* Raw Linux AArch64 syscall wrapper */
static inline long sys6(long nr, long a0, long a1, long a2, long a3, long a4, long a5) {
    register long x8 __asm__("x8") = nr;
    register long x0 __asm__("x0") = a0;
    register long x1 __asm__("x1") = a1;
    register long x2 __asm__("x2") = a2;
    register long x3 __asm__("x3") = a3;
    register long x4 __asm__("x4") = a4;
    register long x5 __asm__("x5") = a5;
    __asm__ volatile("svc #0"
                     : "+r"(x0)
                     : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5)
                     : "memory", "cc");
    return x0;
}

static u64 mono_now(void) {
    u64 ts[2] = {0, 0};
    if (sys6(113, 1, (long)ts, 0, 0, 0, 0) || ts[1] >= 1000000000ULL) return 0;
    return ts[0] * 1000000000ULL + ts[1];
}

static void sleep_ns(u64 ns) {
    long ts[2] = {(long)(ns / 1000000000ULL), (long)(ns % 1000000000ULL)};
    sys6(101, (long)ts, 0, 0, 0, 0, 0);
}

__attribute__((visibility("hidden")))
void *memcpy(void *dst, const void *src, unsigned long n) {
    volatile u8 *d = (volatile u8 *)dst;
    const volatile u8 *s = (const volatile u8 *)src;
    for (unsigned long i = 0; i < n; ++i) d[i] = s[i];
    return dst;
}

__attribute__((visibility("hidden")))
void *memset(void *dst, int v, unsigned long n) {
    volatile u8 *d = (volatile u8 *)dst;
    for (unsigned long i = 0; i < n; ++i) d[i] = (u8)v;
    return dst;
}

static int span_ok(u64 p, u64 n) {
    return p >= 4096ULL && p < CINE_USER_LIMIT && n <= CINE_USER_LIMIT - p;
}

static u32 load_u32(u64 addr) {
    u32 v = 0;
    const volatile u8 *p = (const volatile u8 *)addr;
    for (u32 i = 0; i < 4; ++i) v |= ((u32)p[i]) << (i * 8u);
    return v;
}

static u64 load_u64(u64 addr) {
    u64 v = 0;
    const volatile u8 *p = (const volatile u8 *)addr;
    for (u32 i = 0; i < 8; ++i) v |= ((u64)p[i]) << (i * 8u);
    return v;
}

static int mem_eq_live(u64 addr, const u8 *expected, u32 n) {
    const volatile u8 *p = (const volatile u8 *)addr;
    for (u32 i = 0; i < n; ++i) {
        if (p[i] != expected[i]) return 0;
    }
    return 1;
}

/* Decode ARM64 ADRP instruction targeting expected register (0..30). */
static int decode_adrp_page(u64 pc, u32 word, u32 reg, u64 *page_out) {
    if ((word & 0x9f00001fU) != (0x90000000U | (reg & 31U))) return 0;
    long imm = (long)(((word >> 29) & 3U) | (((word >> 5) & 0x7ffffU) << 2));
    if (imm & (1L << 20)) imm -= (1L << 21);
    u64 page = (pc & ~4095ULL) + (u64)(imm * 4096L);
    if (!span_ok(page, 4096ULL)) return 0;
    *page_out = page;
    return 1;
}

/* Bounded std::unordered_map node lookup in live App memory (matches cine_ei_plan.py). */
static u64 cine_find_live(u64 map_addr, u32 key) {
    if (!span_ok(map_addr, 24ULL) || (map_addr & 7ULL)) return 0;
    u64 buckets = load_u64(map_addr);
    u64 count = load_u64(map_addr + 8ULL);
    if (!span_ok(buckets, 8ULL) || (buckets & 7ULL) || !count || count > 1000000ULL) return 0;
    u64 b_addr = buckets + (u64)(key % (u32)count) * 8ULL;
    if (!span_ok(b_addr, 8ULL)) return 0;
    u64 prev = load_u64(b_addr);
    if (!span_ok(prev, 8ULL) || (prev & 7ULL)) return 0;
    u64 cur = load_u64(prev);
    u64 visited[64];
    for (u32 i = 0; cur && i < 64u; ++i) {
        if (!span_ok(cur, 16ULL) || (cur & 7ULL)) return 0;
        for (u32 j = 0; j < i; ++j) if (visited[j] == cur) return 0;
        visited[i] = cur;
        u64 nxt = load_u64(cur);
        u32 actual = load_u32(cur + 8ULL);
        if (actual == key) return cur;
        if ((actual % (u32)count) != (key % (u32)count)) return 0;
        cur = nxt;
    }
    return 0;
}

/* Embedded proven transaction core (fl23_ptrace_words.c) with non-expiring rollback. */
static u64 child_stop_deadline_ns;
static int child_in_revert;
static int child_commit_expired(void) {
    if (child_in_revert || !child_stop_deadline_ns) return 0;
    u64 t = mono_now();
    return t != 0 && t >= child_stop_deadline_ns;
}
#define FL23_COMMIT_EXPIRED() child_commit_expired()
#define sc cine_ptrace_sc
#include "fl23_ptrace_words.c"
#undef sc

/* Shared memory layout between parent and stop-the-world forked child */
struct cine_child_shared {
    u8 maps_buf[FL23_STACK_MAP_LIMIT]; /* 131072 B */
    struct cine_plan_word plan[CINE_MAX_PLAN_WORDS]; /* 20480 B */
    struct word commit_words[CINE_MAX_PLAN_WORDS];   /* 12288 B */
    u64 target_pid;
    u64 parent_tid;
    u64 bias;
    u64 owned;
    u64 fl23_relocated;
    u64 shadow_ptr;
    u64 word_count;
    u64 reconciled_slot; /* 0 if inactive at boot; 0x2613 or 0x2614 if active-slot reconciled */
    u64 child_status;
    u64 child_detail;
    u64 threads_total;
    u64 threads_seized;
    u64 threads_detached;
    u64 freeze_ns;
    u64 busy_tid;
    u64 busy_pc;
    struct outcome commit_out;
    u32 tids_a[CINE_MAX_TASKS];
    u32 tids_b[CINE_MAX_TASKS];
    u8 seized[CINE_MAX_TASKS];
    fl23_sb_word stack_sp[CINE_MAX_TASKS];
    fl23_sb_word stack_lo[CINE_MAX_TASKS];
    fl23_sb_word stack_hi[CINE_MAX_TASKS];
    u64 saved_regs[CINE_MAX_TASKS][34]; /* x0..x30, sp, pc, pstate */
};
_Static_assert(sizeof(struct cine_child_shared) <= CINE_SHARED_BYTES, "cine_child_shared exceeds 256 KiB");

/* Minimal /proc/<pid>/... path builders */
static u32 append_str(char *dst, u32 at, const char *s) {
    while (*s) dst[at++] = *s++;
    dst[at] = 0;
    return at;
}

static u32 append_u64_dec(char *dst, u32 at, u64 v) {
    char tmp[24];
    u32 n = 0;
    if (!v) tmp[n++] = '0';
    else while (v) { tmp[n++] = (char)('0' + (v % 10ULL)); v /= 10ULL; }
    while (n) dst[at++] = tmp[--n];
    dst[at] = 0;
    return at;
}

static void build_proc_path(char *out, u64 pid, const char *suffix) {
    u32 at = append_str(out, 0, "/proc/");
    at = append_u64_dec(out, at, pid);
    append_str(out, at, suffix);
}

static void build_task_stat_path(char *out, u64 pid, u32 tid) {
    u32 at = append_str(out, 0, "/proc/");
    at = append_u64_dec(out, at, pid);
    at = append_str(out, at, "/task/");
    at = append_u64_dec(out, at, (u64)tid);
    append_str(out, at, "/stat");
}

static long read_file_all(const char *path, u8 *buf, u32 cap) {
    long fd = sys6(56, -100, (long)path, 0, 0, 0, 0);
    if (fd < 0) return fd;
    u32 total = 0;
    for (u32 iter = 0; iter < 512u && total < cap; ++iter) {
        long n = sys6(63, fd, (long)(buf + total), (long)(cap - total), 0, 0, 0);
        if (n == -4) continue;
        if (n < 0) { sys6(57, fd, 0, 0, 0, 0, 0); return n; }
        if (n == 0) break;
        total += (u32)n;
    }
    sys6(57, fd, 0, 0, 0, 0, 0);
    return (long)total;
}

struct linux_dirent64 {
    u64 d_ino;
    long d_off;
    u16 d_reclen;
    u8 d_type;
    char d_name[];
};

static void sort_u32(u32 *a, u32 n) {
    for (u32 i = 1; i < n; ++i) {
        u32 key = a[i];
        u32 j = i;
        while (j > 0 && a[j - 1] > key) { a[j] = a[j - 1]; --j; }
        a[j] = key;
    }
}

static long enumerate_tasks(u64 pid, u32 *out, u32 cap) {
    char path[64];
    build_proc_path(path, pid, "/task");
    /* ARM64 Linux UAPI: O_DIRECTORY=0x4000, O_CLOEXEC=0x80000 (0x10000 is O_DIRECT!). */
    long fd = sys6(56, -100, (long)path, 0x84000, 0, 0, 0);
    if (fd < 0) return fd;
    u8 dbuf[4096];
    u32 count = 0;
    for (u32 iter = 0; iter < 256u; ++iter) {
        long n = sys6(61, fd, (long)dbuf, (long)sizeof(dbuf), 0, 0, 0);
        if (n < 0) { sys6(57, fd, 0, 0, 0, 0, 0); return n; }
        if (n == 0) break;
        u32 pos = 0;
        while (pos < (u32)n) {
            const struct linux_dirent64 *de = (const struct linux_dirent64 *)(dbuf + pos);
            if (!de->d_reclen || pos + de->d_reclen > (u32)n) {
                sys6(57, fd, 0, 0, 0, 0, 0);
                return -5;
            }
            const char *name = de->d_name;
            if (name[0] >= '1' && name[0] <= '9') {
                u64 val = 0;
                int ok = 1;
                for (u32 k = 0; name[k]; ++k) {
                    if (name[k] < '0' || name[k] > '9' || k >= 10u) { ok = 0; break; }
                    val = val * 10ULL + (u64)(name[k] - '0');
                }
                if (ok && val > 0 && val < 0x80000000ULL) {
                    if (count >= cap) { sys6(57, fd, 0, 0, 0, 0, 0); return -75; }
                    out[count++] = (u32)val;
                }
            }
            pos += de->d_reclen;
        }
    }
    sys6(57, fd, 0, 0, 0, 0, 0);
    sort_u32(out, count);
    return (long)count;
}

static int same_tids(const u32 *a, u32 na, const u32 *b, u32 nb) {
    if (na != nb) return 0;
    for (u32 i = 0; i < na; ++i) if (a[i] != b[i]) return 0;
    return 1;
}

/* Return 1 if all threads are in 'R' or 'S'; return 0 if any thread is 'D' or invalid (sets *d_tid_out). */
static int check_threads_runnable(u64 pid, const u32 *tids, u32 count, u32 *d_tid_out) {
    char spath[80];
    u8 sbuf[512];
    *d_tid_out = 0;
    for (u32 i = 0; i < count; ++i) {
        build_task_stat_path(spath, pid, tids[i]);
        long r = read_file_all(spath, sbuf, sizeof(sbuf));
        if (r <= 0) return 0;
        u32 close = 0;
        for (u32 j = 0; j < (u32)r; ++j) if (sbuf[j] == ')') close = j;
        u8 st = (close + 2u < (u32)r) ? sbuf[close + 2u] : 0;
        if (!close || sbuf[close + 1u] != ' ' || (st != 'R' && st != 'S')) {
            if (st == 'D') *d_tid_out = tids[i];
            return 0;
        }
    }
    return 1;
}

/* Parent-side pre-clone quiescence: 0 forks while any thread is D-state or thread set is changing. */
static void parent_wait_quiescent(u64 pid, u32 *tids_a, u32 *tids_b, u64 *skips_out) {
    for (u32 poll = 0; poll < CINE_QUIESCE_MAX_POLLS; ++poll) {
        long n1 = enumerate_tasks(pid, tids_a, CINE_MAX_TASKS);
        u32 dt = 0;
        if (n1 <= 0 || !check_threads_runnable(pid, tids_a, (u32)n1, &dt)) {
            ++(*skips_out);
            sleep_ns(40000000ULL);
            continue;
        }
        sleep_ns(20000000ULL);
        long n2 = enumerate_tasks(pid, tids_b, CINE_MAX_TASKS);
        if (n2 <= 0 || !same_tids(tids_a, (u32)n1, tids_b, (u32)n2) ||
            !check_threads_runnable(pid, tids_b, (u32)n2, &dt)) {
            ++(*skips_out);
            sleep_ns(40000000ULL);
            continue;
        }
        return;
    }
}

/* Add a byte span into sorted plan[]; returns 0 on OK, negative on conflict/overflow. */
static int plan_add_bytes(struct cine_plan_word *plan, u32 *count, u64 addr,
                          const u8 *before, const u8 *after, u32 len) {
    if (!len || !span_ok(addr, len)) return -22;
    for (u32 i = 0; i < len; ++i) {
        u64 baddr = addr + i;
        u64 waddr = baddr & ~7ULL;
        u32 shift = (u32)((baddr & 7ULL) * 8ULL);
        u64 bmask = 0xffULL << shift;
        u64 exp_b = ((u64)before[i]) << shift;
        u64 des_b = ((u64)after[i]) << shift;

        /* Binary search / sorted insert */
        u32 lo = 0, hi = *count;
        while (lo < hi) {
            u32 mid = lo + ((hi - lo) >> 1);
            if (plan[mid].address < waddr) lo = mid + 1u;
            else hi = mid;
        }
        if (lo < *count && plan[lo].address == waddr) {
            if (plan[lo].guard_mask & bmask) {
                if ((plan[lo].expected & bmask) != exp_b) return -16;
                if ((plan[lo].write_mask & bmask) && (plan[lo].desired & bmask) != des_b) return -16;
            }
            plan[lo].guard_mask |= bmask;
            plan[lo].expected = (plan[lo].expected & ~bmask) | exp_b;
            if (before[i] != after[i]) {
                plan[lo].write_mask |= bmask;
                plan[lo].desired = (plan[lo].desired & ~bmask) | des_b;
            }
        } else {
            if (*count >= CINE_MAX_PLAN_WORDS) return -28;
            for (u32 k = *count; k > lo; --k) plan[k] = plan[k - 1u];
            plan[lo].address = waddr;
            plan[lo].expected = exp_b;
            plan[lo].guard_mask = bmask;
            plan[lo].desired = (before[i] != after[i]) ? des_b : 0ULL;
            plan[lo].write_mask = (before[i] != after[i]) ? bmask : 0ULL;
            ++(*count);
        }
    }
    return 0;
}

static int plan_add_u32(struct cine_plan_word *plan, u32 *count, u64 addr, u32 before, u32 after) {
    u8 b[4], a[4];
    for (u32 i = 0; i < 4; ++i) { b[i] = (u8)(before >> (i * 8u)); a[i] = (u8)(after >> (i * 8u)); }
    return plan_add_bytes(plan, count, addr, b, a, 4u);
}

static int plan_add_u64(struct cine_plan_word *plan, u32 *count, u64 addr, u64 before, u64 after) {
    u8 b[8], a[8];
    for (u32 i = 0; i < 8; ++i) { b[i] = (u8)(before >> (i * 8u)); a[i] = (u8)(after >> (i * 8u)); }
    return plan_add_bytes(plan, count, addr, b, a, 8u);
}

/* Strip read-only words (write_mask == 0) out of plan[] after merging so only actual write words remain. */
static void compact_write_words(struct cine_plan_word *plan, u32 *count) {
    u32 out = 0;
    for (u32 i = 0; i < *count; ++i) {
        if (plan[i].write_mask) {
            if (out != i) plan[out] = plan[i];
            ++out;
        }
    }
    *count = out;
}

/* Check whether an address falls inside any of the 17 App code ranges or (if FL23 active) 2 owned code ranges. */
static int addr_in_code_ranges(u64 pc, u64 bias, u64 owned, u64 fl23_relocated) {
    for (u32 i = 0; i < CINE_APP_CODE_RANGE_COUNT; ++i) {
        u64 lo = bias + cine_app_code_ranges[i][0];
        u64 hi = bias + cine_app_code_ranges[i][1];
        if (pc >= lo && pc < hi) return 1;
    }
    if (fl23_relocated && owned) {
        if ((pc >= owned && pc < owned + 0xa000ULL) ||
            (pc >= owned + 0x10000ULL && pc < owned + 0x12000ULL))
            return 1;
    }
    return 0;
}

/* Stop-the-world forked child controller. Exits via exit_group(0) after detaching all threads. */
__attribute__((noreturn, noinline))
static void run_child_controller(struct cine_child_shared *sh) {
    u64 pid = sh->target_pid;
    u64 bias = sh->bias;
    u64 t_seize_start = 0;
    u32 count = 0;
    u32 seized_count = 0;
    u32 detached_count = 0;

    sh->child_status = CHILD_OK;
    sh->child_detail = 0;
    sh->threads_total = 0;
    sh->threads_seized = 0;
    sh->threads_detached = 0;
    sh->freeze_ns = 0;
    sh->busy_tid = 0;
    sh->busy_pc = 0;

    /* Reset inherited appFw SIGCHLD (17) disposition to SIG_DFL and block SIGCHLD
     * so SA_NOCLDWAIT/custom handlers cannot swallow ptrace wait4 stop events
     * (identical to fl23_thread_audit.c lines 51-57). */
    {
        u64 clean[4] = {0, 0, 0, 0};
        u64 confirm[4] = {0, 0, 0, 0};
        u64 block = 1ULL << 16, old_mask = 0, cur_mask = 0;
        if (sys6(134, 17, (long)clean, 0, 8, 0, 0) ||
            sys6(134, 17, 0, (long)confirm, 8, 0, 0) ||
            confirm[0] || confirm[1] || confirm[2] || confirm[3] ||
            sys6(135, 0, (long)&block, (long)&old_mask, 8, 0, 0) ||
            sys6(135, 0, 0, (long)&cur_mask, 8, 0, 0) ||
            cur_mask != (old_mask | block)) {
            sh->child_status = CHILD_SEIZE_FAIL;
            sh->child_detail = 0x5160ULL;
            goto exit_now;
        }
    }

    long n1 = enumerate_tasks(pid, sh->tids_a, CINE_MAX_TASKS);
    if (n1 <= 0) { sh->child_status = CHILD_CHURN; sh->child_detail = (u64)n1; goto exit_now; }
    count = (u32)n1;
    sh->threads_total = count;

    /* Pre-SEIZE D-state check: skip with 0ms freeze if any thread is in D-state. */
    u32 d_tid = 0;
    if (!check_threads_runnable(pid, sh->tids_a, count, &d_tid)) {
        sh->child_status = CHILD_D_STATE;
        sh->child_detail = d_tid ? (u64)d_tid : (u64)-22;
        goto exit_now;
    }

    t_seize_start = mono_now();
    child_stop_deadline_ns = t_seize_start ? (t_seize_start + CINE_STOP_BUDGET_NS) : 0;
    child_in_revert = 0;

    for (u32 i = 0; i < count; ++i) sh->seized[i] = 0;

    /* Phase A: SEIZE + INTERRUPT + WAIT all threads */
    for (u32 i = 0; i < count; ++i) {
        if (child_commit_expired()) {
            sh->child_status = CHILD_BUDGET;
            sh->child_detail = (1ULL << 32) | (u64)sh->tids_a[i];
            goto detach_all;
        }
        long rc = sys6(117, 0x4206, (long)sh->tids_a[i], 0, 0, 0, 0); /* PTRACE_SEIZE */
        if (rc < 0) {
            sh->child_status = CHILD_SEIZE_FAIL;
            sh->child_detail = (((u64)(u32)(-rc)) << 32) | (u64)sh->tids_a[i];
            goto detach_all;
        }
        sh->seized[i] = 1;
        ++seized_count;
    }
    for (u32 i = 0; i < count; ++i) {
        if (child_commit_expired()) {
            sh->child_status = CHILD_BUDGET;
            sh->child_detail = (2ULL << 32) | (u64)sh->tids_a[i];
            goto detach_all;
        }
        long rc = sys6(117, 0x4207, (long)sh->tids_a[i], 0, 0, 0, 0); /* PTRACE_INTERRUPT */
        if (rc < 0) {
            sh->child_status = CHILD_INTR_FAIL;
            sh->child_detail = (((u64)(u32)(-rc)) << 32) | (u64)sh->tids_a[i];
            goto detach_all;
        }
    }
    for (u32 i = 0; i < count; ++i) {
        int ev = 0;
        for (;;) {
            if (child_commit_expired()) {
                sh->child_status = CHILD_BUDGET;
                sh->child_detail = (3ULL << 32) | (u64)sh->tids_a[i];
                goto detach_all;
            }
            long w = sys6(260, (long)sh->tids_a[i], (long)&ev, 0x40000001, 0, 0, 0);
            if (w == (long)sh->tids_a[i]) break;
            if (w < 0 && w != -4) {
                sh->child_status = CHILD_WAIT_FAIL;
                sh->child_detail = (((u64)(u32)(-w)) << 32) | (u64)sh->tids_a[i];
                goto detach_all;
            }
            sleep_ns(250000ULL);
        }
    }

    /* Re-enumerate to guarantee no new thread spawned while seizing */
    long n2 = enumerate_tasks(pid, sh->tids_b, CINE_MAX_TASKS);
    if (n2 <= 0 || !same_tids(sh->tids_a, count, sh->tids_b, (u32)n2)) {
        sh->child_status = CHILD_CHURN;
        sh->child_detail = (u64)n2;
        goto detach_all;
    }

    /* Phase B: Read /proc/<pid>/maps and every thread's NT_PRSTATUS registers */
    char mpath[64];
    build_proc_path(mpath, pid, "/maps");
    long mlen = read_file_all(mpath, sh->maps_buf, FL23_STACK_MAP_LIMIT);
    if (mlen <= 0 || mlen >= (long)FL23_STACK_MAP_LIMIT) {
        sh->child_status = CHILD_MAPS_FAIL;
        sh->child_detail = (u64)mlen;
        goto detach_all;
    }

    for (u32 i = 0; i < count; ++i) {
        struct { u64 base, len; } iov = {(u64)sh->saved_regs[i], 272ULL};
        long rc = sys6(117, 0x4204, (long)sh->tids_a[i], 1, (long)&iov, 0, 0); /* GETREGSET NT_PRSTATUS */
        if (rc < 0 || iov.len < 272ULL) {
            sh->child_status = CHILD_REGS_FAIL;
            sh->child_detail = (u64)sh->tids_a[i];
            goto detach_all;
        }
        sh->stack_sp[i] = sh->saved_regs[i][31];
    }

    int stacks_ok = fl23_stack_bounds_many(sh->maps_buf, (u32)mlen, sh->stack_sp, count, sh->stack_lo, sh->stack_hi);
    if (!stacks_ok) {
        sh->child_status = CHILD_MAPS_FAIL;
        sh->child_detail = 0x5555ULL;
        goto detach_all;
    }

    /* Phase C: Verify NO stopped thread PC, LR, or stack-unwound LR is inside modified/reader code ranges */
    for (u32 i = 0; i < count; ++i) {
        u64 pc = sh->saved_regs[i][32];
        u64 lr = sh->saved_regs[i][30];
        u64 sp = sh->saved_regs[i][31];
        u64 fp = sh->saved_regs[i][29];
        if (addr_in_code_ranges(pc, bias, sh->owned, sh->fl23_relocated)) {
            sh->child_status = CHILD_CODE_BUSY;
            sh->busy_tid = sh->tids_a[i];
            sh->busy_pc = pc;
            sh->child_detail = pc;
            goto detach_all;
        }
        if (addr_in_code_ranges(lr, bias, sh->owned, sh->fl23_relocated)) {
            sh->child_status = CHILD_CODE_BUSY;
            sh->busy_tid = sh->tids_a[i];
            sh->busy_pc = lr;
            sh->child_detail = lr;
            goto detach_all;
        }
        if (stacks_ok && fp) {
            for (u32 depth = 0; depth < 32u; ++depth) {
                if (!fl23_stack_frame(sp, fp, sh->stack_lo[i], sh->stack_hi[i])) break;
                u64 next_fp = 0, frame_lr = 0;
                if (sys6(117, 2, (long)pid, (long)fp, (long)&next_fp, 0, 0) < 0) break;
                if (sys6(117, 2, (long)pid, (long)(fp + 8ULL), (long)&frame_lr, 0, 0) < 0) break;
                if (addr_in_code_ranges(frame_lr, bias, sh->owned, sh->fl23_relocated)) {
                    sh->child_status = CHILD_CODE_BUSY;
                    sh->busy_tid = sh->tids_a[i];
                    sh->busy_pc = frame_lr;
                    sh->child_detail = frame_lr;
                    goto detach_all;
                }
                if (next_fp <= fp) break;
                fp = next_fp;
            }
        }
    }

    /* Phase D: While stopped, re-check dynamic runtime invariants (SHADOW_PTR, 0x2bd, log.active, L3) */
    {
        u64 v = 0;
        if (sys6(117, 2, (long)pid, (long)(bias + CINE_SHADOW_PTR_RVA), (long)&v, 0, 0) < 0 || v != sh->shadow_ptr) {
            sh->child_status = CHILD_GUARD_MISMATCH; sh->child_detail = 0x101ULL; goto detach_all;
        }
        /* Derived input 0x2bd @ bias + CINE_INPUT_2BD_RVA (24 bytes):
         * [4..7] (req) and [8..11] (cur) must be valid enum 0x2610..0x2618, [16] (pending)==0,
         * and the active slot (0x2613/0x2614 or 0) must match sh->reconciled_slot exactly
         * so our 88-counter entry reconciliation matches the live frozen exclusion state. */
        u64 w0 = 0, w1 = 0, w2 = 0;
        u64 i2bd = bias + CINE_INPUT_2BD_RVA;
        if (sys6(117, 2, (long)pid, (long)i2bd, (long)&w0, 0, 0) < 0 ||
            sys6(117, 2, (long)pid, (long)(i2bd + 8ULL), (long)&w1, 0, 0) < 0 ||
            sys6(117, 2, (long)pid, (long)(i2bd + 16ULL), (long)&w2, 0, 0) < 0) {
            sh->child_status = CHILD_GUARD_MISMATCH; sh->child_detail = 0x102ULL; goto detach_all;
        }
        u32 i2bd_req = (u32)(w0 >> 32);
        u32 i2bd_cur = (u32)(w1 & 0xffffffffULL);
        u64 live_active = (i2bd_cur == 0x2613U || i2bd_cur == 0x2614U) ? (u64)i2bd_cur : 0ULL;
        if (i2bd_req < 0x2610U || i2bd_req > 0x2618U ||
            i2bd_cur < 0x2610U || i2bd_cur > 0x2618U ||
            (w2 & 0xffULL) != 0ULL ||
            live_active != sh->reconciled_slot) {
            sh->child_status = CHILD_GUARD_MISMATCH; sh->child_detail = 0x102ULL; goto detach_all;
        }
        /* Active Log mode @ bias + CINE_LOG_ACTIVE_RVA: valid enum 0..3 (NVRAM may retain 2/3 on cold boot) */
        if (sys6(117, 2, (long)pid, (long)(bias + CINE_LOG_ACTIVE_RVA), (long)&v, 0, 0) < 0 ||
            (u32)(v & 0xffffffffULL) > 3U || (u32)(v >> 32) > 3U) {
            sh->child_status = CHILD_GUARD_MISMATCH; sh->child_detail = 0x103ULL; goto detach_all;
        }
        /* Layer3 read-only guards */
        if (sys6(117, 2, (long)pid, (long)(bias + CINE_L3_LAX_RVA), (long)&v, 0, 0) < 0 || v != bias + CINE_L3_LAX_TARGET_RVA) {
            sh->child_status = CHILD_GUARD_MISMATCH; sh->child_detail = 0x104ULL; goto detach_all;
        }
        if (sys6(117, 2, (long)pid, (long)(bias + CINE_L3_DZ_RVA), (long)&v, 0, 0) < 0 || v != 0ULL) {
            sh->child_status = CHILD_GUARD_MISMATCH; sh->child_detail = 0x105ULL; goto detach_all;
        }
    }

    /* Phase E: Re-read every planned 8-byte word via PTRACE_PEEKDATA, verify guard_mask, build exact 64-bit before/after */
    u32 nw = (u32)sh->word_count;
    if (!nw || nw > CINE_MAX_PLAN_WORDS) {
        sh->child_status = CHILD_GUARD_MISMATCH; sh->child_detail = 0x106ULL; goto detach_all;
    }
    for (u32 i = 0; i < nw; ++i) {
        if (child_commit_expired()) {
            sh->child_status = CHILD_BUDGET; sh->child_detail = (4ULL << 32) | (u64)i; goto detach_all;
        }
        u64 cur = 0;
        long rc = sys6(117, 2, (long)pid, (long)sh->plan[i].address, (long)&cur, 0, 0);
        if (rc < 0 || (cur & sh->plan[i].guard_mask) != (sh->plan[i].expected & sh->plan[i].guard_mask)) {
            sh->child_status = CHILD_GUARD_MISMATCH;
            sh->child_detail = (0x20000000ULL | (u64)i);
            goto detach_all;
        }
        sh->commit_words[i].address = sh->plan[i].address;
        sh->commit_words[i].before = cur;
        sh->commit_words[i].after = (cur & ~sh->plan[i].write_mask) | (sh->plan[i].desired & sh->plan[i].write_mask);
    }

    /* Phase F: Atomic write + readback + automatic rollback via proven fl23_commit_words */
    /* Wrap fl23_commit_words rollback phase with child_in_revert=1 by handling deadline only in pre/write. */
    long crc = fl23_commit_words((long)pid, sh->commit_words, nw, &sh->commit_out);
    if (crc == 0 && sh->commit_out.committed == 1) {
        sh->child_status = CHILD_OK;
    } else if (crc == 3 && sh->commit_out.rollback_verified == 1) {
        sh->child_status = CHILD_COMMIT_ROLLED;
        sh->child_detail = sh->commit_out.failed_index;
    } else if (crc == 2 && sh->commit_out.poke_calls == 0) {
        sh->child_status = (sh->commit_out.error == -110) ? CHILD_BUDGET : CHILD_GUARD_MISMATCH;
        sh->child_detail = sh->commit_out.failed_index;
    } else {
        sh->child_status = CHILD_COMMIT_UNCERTAIN;
        sh->child_detail = sh->commit_out.failed_index;
    }

detach_all:
    for (u32 i = 0; i < count; ++i) {
        if (!sh->seized[i]) continue;
        long rc = sys6(117, 17, (long)sh->tids_a[i], 0, 0, 0, 0); /* PTRACE_DETACH */
        if (rc == 0) ++detached_count;
        else if (sh->child_status == CHILD_OK) {
            sh->child_status = CHILD_DETACH_FAIL;
            sh->child_detail = (u64)sh->tids_a[i];
        }
    }
    sh->threads_seized = seized_count;
    sh->threads_detached = detached_count;
    if (t_seize_start) {
        u64 t_end = mono_now();
        if (t_end >= t_seize_start) sh->freeze_ns = t_end - t_seize_start;
    }

exit_now:
    __asm__ volatile("dmb ish" ::: "memory");
    sys6(94, 0, 0, 0, 0, 0, 0); /* exit_group(0) */
    for (;;) {}
}

/* Check whether Cine EI + 6-word supplement + Base ISO custom key is ALREADY published in live memory. */
static int check_already_published(u64 bias, const u64 support_nodes[CINE_SUPPORT_COUNT], const u64 default_nodes[6]) {
    if (load_u64(bias + CINE_L3_LAX_RVA) != bias + CINE_L3_LAX_TARGET_RVA) return 0;
    if (load_u64(bias + CINE_L3_DZ_RVA) != 0ULL) return 0;
    for (u32 i = 0; i < CINE_FIXED_COUNT; ++i) {
        if (!mem_eq_live(bias + cine_fixed_sites[i].rva, cine_fixed_sites[i].after, cine_fixed_sites[i].size))
            return 0;
    }
    for (u32 i = 0; i < CINE_SUPPORT_COUNT; ++i) {
        if ((load_u32(support_nodes[i] + 12ULL) & 0xffU) != 1U) return 0;
    }
    for (u32 i = 0; i < 6u; ++i) {
        if (load_u32(default_nodes[i] + 12ULL) != cine_targets[i]) return 0;
    }
    for (u32 i = 0; i < 3u; ++i) {
        if (load_u32(bias + CINE_HIGH_BASE_RVA + (u64)i * 4ULL) != 19U) return 0;
    }
    for (u32 i = 0; i < 4u; ++i) {
        if (load_u64(bias + cine_supp_ptrs[i].target_rva) != bias + cine_supp_ptrs[i].desc_rva)
            return 0;
    }
    if (!mem_eq_live(bias + CINE_SUPP_RECT_RVA, cine_supp_rect_after, 16u)) return 0;
    return 1;
}

/* Resolve 17 support nodes (5 Cine PIDs + 2 Log values + 10 movie Base ISO key nodes), 6 default nodes, and shadow_ptr. */
static int resolve_live_maps(u64 bias, u64 support_nodes[CINE_SUPPORT_COUNT], u64 default_nodes[6], u64 *shadow_ptr_out) {
    for (u32 i = 0; i < 5u; ++i) {
        u64 n = cine_find_live(bias + CINE_SUPPORT_MAP_RVA, cine_params[i]);
        if (!n) return 0;
        support_nodes[i] = n;
    }
    u64 outer = cine_find_live(bias + CINE_VALUE_MAP_RVA, 0x467U);
    if (!outer) return 0;
    u64 c2 = cine_find_live(outer + 16ULL, 2U);
    u64 c3 = cine_find_live(outer + 16ULL, 3U);
    if (!c2 || !c3) return 0;
    support_nodes[5] = c2;
    support_nodes[6] = c3;

    for (u32 i = 0; i < CINE_KEY_PID_COUNT; ++i) {
        u64 kouter = cine_find_live(bias + CINE_KEY_VALUE_MAP_RVA, cine_key_pids[i]);
        if (!kouter) return 0;
        u64 kn = cine_find_live(kouter + 16ULL, CINE_KEY_ACTION_ID);
        if (!kn) return 0;
        support_nodes[7u + i] = kn;
    }

    for (u32 i = 0; i < 6u; ++i) {
        u32 key = (i < 5u) ? cine_params[i] : 0x1575U;
        u64 n = cine_find_live(bias + CINE_DEFAULT_MAP_RVA, key);
        if (!n) return 0;
        default_nodes[i] = n;
    }
    u64 sp = load_u64(bias + CINE_SHADOW_PTR_RVA);
    if (!span_ok(sp, CINE_SHADOW_MAX_OFF + 4ULL) || (sp & 7ULL)) return 0;
    *shadow_ptr_out = sp;
    return 1;
}

/* Build complete merged word plan from fresh stock App memory. Returns 0 on OK, non-zero detail code on guard fail. */
static u64 build_fresh_plan(u64 bias, u64 counter_base, const u64 support_nodes[CINE_SUPPORT_COUNT],
                            const u64 default_nodes[6], u64 shadow_ptr,
                            struct cine_plan_word *plan, u32 *word_count_out,
                            u64 *reconciled_slot_out) {
    u32 wc = 0;

    /* 1. Layer3 read-only guards */
    if (load_u64(bias + CINE_L3_LAX_RVA) != bias + CINE_L3_LAX_TARGET_RVA) return 101ULL;
    if (load_u64(bias + CINE_L3_DZ_RVA) != 0ULL) return 102ULL;

    /* 2. All 81 fixed sites must match exact stock 'before' */
    for (u32 i = 0; i < CINE_FIXED_COUNT; ++i) {
        u64 addr = bias + cine_fixed_sites[i].rva;
        u32 sz = cine_fixed_sites[i].size;
        if (!mem_eq_live(addr, cine_fixed_sites[i].before, sz)) return 200ULL + i;
        if (plan_add_bytes(plan, &wc, addr, cine_fixed_sites[i].before, cine_fixed_sites[i].after, sz))
            return 300ULL + i;
    }

    /* 3. All 114 exclusion slots/counters/flags; decrement 58 active pairs safely */
    for (u32 i = 0; i < CINE_PAIR_COUNT; ++i) {
        u64 slot_val = load_u64(bias + cine_pairs[i].slot_rva);
        u64 flag_addr = bias + cine_pairs[i].flag_rva;
        if (slot_val != flag_addr) return 400ULL + i;
        u64 cnt_addr = counter_base + (u64)cine_pairs[i].counter_index * 4ULL;
        u32 cnt = load_u32(cnt_addr);
        u8 flg = *(const volatile u8 *)flag_addr;
        if (flg > 1U || ((cnt != 0U) != (flg != 0U))) return 500ULL + i;
        if (cine_pairs[i].active) {
            if (cnt == 0U || flg != 1U) return 600ULL + i;
            u32 new_cnt = cnt - 1U;
            if (plan_add_u32(plan, &wc, cnt_addr, cnt, new_cnt)) return 700ULL + i;
            if (new_cnt == 0U) {
                u8 b0 = 1, a0 = 0;
                if (plan_add_bytes(plan, &wc, flag_addr, &b0, &a0, 1u)) return 800ULL + i;
            }
        }
    }

    /* 4. Three HIGH anchors: 26 -> 19 */
    for (u32 i = 0; i < 3u; ++i) {
        u64 addr = bias + CINE_HIGH_BASE_RVA + (u64)i * 4ULL;
        if (load_u32(addr) != 26U) return 900ULL + i;
        if (plan_add_u32(plan, &wc, addr, 26U, 19U)) return 910ULL + i;
    }

    /* 5. Seventeen support bool nodes (5 Cine + 2 Log + 10 movie Base ISO Switch keys): 0 -> 1 */
    for (u32 i = 0; i < CINE_SUPPORT_COUNT; ++i) {
        u64 addr = support_nodes[i] + 12ULL;
        u8 cur = *(const volatile u8 *)addr;
        if (cur != 0U) return 920ULL + i;
        u8 b0 = 0, a0 = 1;
        if (plan_add_bytes(plan, &wc, addr, &b0, &a0, 1u)) return 960ULL + i;
    }

    /* 6. Six default u32 nodes: DEFAULTS -> TARGETS */
    for (u32 i = 0; i < 6u; ++i) {
        u64 addr = default_nodes[i] + 12ULL;
        u32 cur = load_u32(addr);
        if (cur != cine_defaults[i]) return 940ULL + i;
        if (plan_add_u32(plan, &wc, addr, cur, cine_targets[i])) return 950ULL + i;
    }

    /* 7. Clamp shadow (5), 16 profiles (5 each), and 8x2 active slots (matches cine_ei_plan.py) */
    {
        u32 sh0 = load_u32(shadow_ptr + cine_shadow_offsets[0]);
        int fresh = (sh0 == 2U);
        for (u32 i = 0; i < 5u; ++i) {
            u64 addr = shadow_ptr + cine_shadow_offsets[i];
            u32 v = load_u32(addr);
            if (v < cine_limits[i][0] || v > cine_limits[i][1] || (fresh && i == 3u && v == 13U)) {
                if (plan_add_u32(plan, &wc, addr, v, cine_targets[i])) return 960ULL + i;
            }
        }
    }
    for (u32 p = 0; p < CINE_PROFILE_COUNT; ++p) {
        u64 base_p = bias + cine_profile_rvas[p];
        u32 p0 = load_u32(base_p);
        int fresh = (p0 == 2U);
        for (u32 i = 0; i < 5u; ++i) {
            u64 addr = base_p + (u64)i * 4ULL;
            u32 v = load_u32(addr);
            if (v < cine_limits[i][0] || v > cine_limits[i][1] || (fresh && i == 3u && v == 13U)) {
                if (plan_add_u32(plan, &wc, addr, v, cine_targets[i])) return 1000ULL + p * 8u + i;
            }
        }
    }
    {
        u32 a00 = load_u32(bias + cine_active_rvas[0]);
        int fresh = (a00 == 2U);
        for (u32 copy = 0; copy < 2u; ++copy) {
            for (u32 i = 0; i < 8u; ++i) {
                u64 addr = bias + cine_active_rvas[i] + (u64)copy * 4ULL;
                u32 v = load_u32(addr);
                u32 lo = (i < 5u) ? cine_limits[i][0] : 0U;
                u32 hi = (i < 5u) ? cine_limits[i][1] : 12U;
                u32 tgt = (i < 5u) ? cine_targets[i] : 6U;
                if (v < lo || v > hi || (fresh && i == 3u && v == 13U)) {
                    if (plan_add_u32(plan, &wc, addr, v, tgt)) return 1200ULL + copy * 16u + i;
                }
            }
        }
    }

    /* 8. Six-word defect supplement + atomic active-slot ISO reconciliation:
     * ALWAYS publish all 4 RW .data supplement pointers (both 0x2613 LOW and 0x2614 HIGH)
     * plus the 16B No1148 rect. If appFw cold-booted with PRM 0x2bd already applied at
     * 0x2613 (LOW) or 0x2614 (HIGH), atomically apply the exact missing entry contribution
     * of exclusion_manager::apply_op (0x2ca6db4) for PRM 0x045f & 0x044d (88 counters +
     * 0->1 flag bytes, excluding kind=6 tail nodes 0x314f/0x2fce), guaranteeing BOTH Base 800
     * and Base 2500 lock accurately with zero exclusion_manager underflow on exit. */
    {
        u64 i2bd = bias + CINE_INPUT_2BD_RVA;
        u32 i2bd_req = load_u32(i2bd + 4ULL);
        u32 i2bd_cur = load_u32(i2bd + 8ULL);
        u8  i2bd_pend = *(const volatile u8 *)(i2bd + 16ULL);
        if (i2bd_req < 0x2610U || i2bd_req > 0x2618U ||
            i2bd_cur < 0x2610U || i2bd_cur > 0x2618U ||
            i2bd_pend != 0U)
            return 1301ULL;
        if (load_u32(bias + CINE_LOG_ACTIVE_RVA) > 3U || load_u32(bias + CINE_LOG_ACTIVE_RVA + 4ULL) > 3U)
            return 1302ULL;
        for (u32 i = 0; i < 4u; ++i) {
            u64 tgt = bias + cine_supp_ptrs[i].target_rva;
            u64 src = bias + cine_supp_ptrs[i].source_rva;
            u64 desc = bias + cine_supp_ptrs[i].desc_rva;
            if (load_u64(tgt) != 0ULL) return 1310ULL + i;
            if (load_u64(src) != desc) return 1320ULL + i;
            if (load_u64(desc + 8ULL) != 2ULL) return 1330ULL + i;
            if (plan_add_u64(plan, &wc, tgt, 0ULL, desc)) return 1340ULL + i;
        }
        u64 active_slot = (i2bd_cur == 0x2613U || i2bd_cur == 0x2614U) ? (u64)i2bd_cur : 0ULL;
        *reconciled_slot_out = active_slot;
        if (active_slot) {
            for (u32 t = 0; t < CINE_ISO_RECON_COUNT; ++t) {
                const struct cine_iso_recon *r = &cine_iso_recon_targets[t];
                u32 keep_i = (active_slot == 0x2613ULL) ? r->keep_low : r->keep_high;
                u64 flag_prm = bias + r->flag_prm_rva;
                if (load_u64(bias + r->slot_prm_rva) != flag_prm ||
                    load_u64(bias + r->slot_prm_rva + 8ULL) != (u64)r->flag_count)
                    return 1370ULL + t;
                /* op=6: param disable node (kind=0) */
                u64 cnt_prm_addr = counter_base + (u64)r->prm_node * 4ULL;
                u32 cnt_prm = load_u32(cnt_prm_addr);
                u8  flg_prm = *(const volatile u8 *)flag_prm;
                if (cnt_prm >= 0xffffU || flg_prm > 1U || ((cnt_prm != 0U) != (flg_prm != 0U)))
                    return 1375ULL + t;
                if (plan_add_u32(plan, &wc, cnt_prm_addr, cnt_prm, cnt_prm + 1U))
                    return 1380ULL + t;
                if (cnt_prm == 0U) {
                    u8 b0 = 0, a0 = 1;
                    if (plan_add_bytes(plan, &wc, flag_prm, &b0, &a0, 1u))
                        return 1385ULL + t;
                }
                /* op=1: all 43 other value nodes (0..42 kind=4 with flags, 43 kind=6 counter-only) */
                for (u32 i = 0; i < r->val_count; ++i) {
                    if (i == keep_i) continue;
                    u64 c_addr = counter_base + (u64)(r->val_first + i) * 4ULL;
                    u32 c_val = load_u32(c_addr);
                    if (c_val >= 0xffffU) return 1400ULL + t * 64u + i;
                    if (i < r->flag_count) {
                        u64 f_addr = flag_prm + 1ULL + (u64)i;
                        u64 s_addr = bias + r->slot_prm_rva + 16ULL + (u64)i * 8ULL;
                        if (load_u64(s_addr) != f_addr) return 1500ULL + t * 64u + i;
                        u8 fv = *(const volatile u8 *)f_addr;
                        if (fv > 1U || ((c_val != 0U) != (fv != 0U))) return 1600ULL + t * 64u + i;
                        if (c_val == 0U) {
                            u8 b0 = 0, a0 = 1;
                            if (plan_add_bytes(plan, &wc, f_addr, &b0, &a0, 1u))
                                return 1700ULL + t * 64u + i;
                        }
                    }
                    if (plan_add_u32(plan, &wc, c_addr, c_val, c_val + 1U))
                        return 1800ULL + t * 64u + i;
                }
            }
        }
        if (!mem_eq_live(bias + CINE_SUPP_RECT_RVA, cine_supp_rect_before, 16u)) return 1350ULL;
        if (!mem_eq_live(bias + CINE_SUPP_BG_RVA, cine_supp_rect_after, 16u)) return 1351ULL;
        if (plan_add_bytes(plan, &wc, bias + CINE_SUPP_RECT_RVA, cine_supp_rect_before, cine_supp_rect_after, 16u))
            return 1352ULL;
    }

    if (load_u64(bias + CINE_SHADOW_PTR_RVA) != shadow_ptr) return 1360ULL;
    compact_write_words(plan, &wc);
    if (!wc || wc > CINE_MAX_PLAN_WORDS) return 1361ULL;
    *word_count_out = wc;
    return 0ULL;
}

__attribute__((visibility("default"), section(".text.entry")))
long fl23_cine_ei_publish_core(struct cine_ei_boot_request *req) {
    if (!req || req->magic != CINE_BOOT_MAGIC || req->version != CINE_BOOT_VERSION)
        return -22;
    u64 bias = req->bias;
    if (!span_ok(bias, 0x14000000ULL) || (bias & 4095ULL)) {
        req->outcome = CINE_OUT_REFUSED_GUARD;
        req->status = (u64)-22;
        req->detail = 1ULL;
        return -22;
    }

    req->t_entry_ns = mono_now();
    u64 pid = (u64)sys6(172, 0, 0, 0, 0, 0, 0);
    u64 tid = (u64)sys6(178, 0, 0, 0, 0, 0, 0);

    /* Step 1: Detect counter base from the three native ADRP sites */
    u64 pages[3] = {0, 0, 0};
    for (u32 i = 0; i < 3u; ++i) {
        u64 pc = bias + cine_adrp_sites[i].rva;
        u32 word = load_u32(pc);
        if (!decode_adrp_page(pc, word, cine_adrp_sites[i].reg, &pages[i])) {
            req->outcome = CINE_OUT_REFUSED_GUARD;
            req->status = (u64)-116;
            req->detail = 10ULL + i;
            req->t_done_ns = mono_now();
            return -116;
        }
    }
    if (pages[0] != pages[1] || pages[0] != pages[2]) {
        req->outcome = CINE_OUT_REFUSED_GUARD;
        req->status = (u64)-116;
        req->detail = 13ULL;
        req->t_done_ns = mono_now();
        return -116;
    }
    u64 counter_base = 0;
    u64 owned_detected = 0;
    u64 fl23_relocated = 0;
    if (pages[0] == ((bias + CINE_OLD_COUNTER_RVA) & ~4095ULL)) {
        counter_base = bias + CINE_OLD_COUNTER_RVA;
        fl23_relocated = 0;
    } else if (pages[0] >= CINE_FL23_COUNTER_OFFSET && span_ok(pages[0] - CINE_FL23_COUNTER_OFFSET, 0x200000ULL)) {
        u64 cand_owned = pages[0] - CINE_FL23_COUNTER_OFFSET;
        u64 hdr = cand_owned + CINE_FL23_CONTEXT_OFFSET;
        if (load_u64(hdr) != 0x314E49414D333246ULL || load_u32(hdr + 8ULL) != 2U || load_u32(hdr + 12ULL) != 1U) {
            req->outcome = CINE_OUT_REFUSED_GUARD;
            req->status = (u64)-116;
            req->detail = 14ULL;
            req->t_done_ns = mono_now();
            return -116;
        }
        owned_detected = cand_owned;
        counter_base = cand_owned + CINE_FL23_COUNTER_OFFSET + 0xC0ULL;
        fl23_relocated = 1;
    } else {
        req->outcome = CINE_OUT_REFUSED_GUARD;
        req->status = (u64)-116;
        req->detail = 15ULL;
        req->t_done_ns = mono_now();
        return -116;
    }
    req->fl23_relocated = fl23_relocated;
    req->counter_base = counter_base;
    req->owned_detected = owned_detected;

    /* Step 2: Bounded readiness poll for Support/Value/Default maps and Shadow pointer */
    u64 support_nodes[CINE_SUPPORT_COUNT] = {0};
    u64 default_nodes[6] = {0};
    u64 shadow_ptr = 0;
    int maps_ok = 0;
    for (u32 poll = 0; poll < CINE_MAP_READY_MAX_POLLS; ++poll) {
        if (resolve_live_maps(bias, support_nodes, default_nodes, &shadow_ptr)) {
            maps_ok = 1;
            break;
        }
        sleep_ns(100000000ULL);
    }
    if (!maps_ok) {
        req->outcome = CINE_OUT_REFUSED_TRANSIENT;
        req->status = (u64)-110;
        req->detail = 20ULL;
        req->t_done_ns = mono_now();
        return -110;
    }
    req->t_maps_ready_ns = mono_now();

    /* Step 3: WBI2 resume idempotency fast-path (0 forks, 0 freezes, 0 pokes) */
    if (check_already_published(bias, support_nodes, default_nodes)) {
        req->outcome = CINE_OUT_ALREADY_PUBLISHED;
        req->status = 0;
        req->detail = 0;
        req->t_done_ns = mono_now();
        return 0;
    }

    /* Step 4: Map parent-child shared scratch region and build complete fresh word plan */
    long reg = sys6(222, 0, (long)CINE_SHARED_BYTES, 3, 0x21, -1, 0);
    if ((u64)reg >= (u64)-4095L) {
        req->outcome = CINE_OUT_ERROR;
        req->status = (u64)reg;
        req->detail = 30ULL;
        req->t_done_ns = mono_now();
        return reg;
    }
    struct cine_child_shared *sh = (struct cine_child_shared *)reg;
    for (u64 off = 0; off < CINE_SHARED_BYTES; off += 4096ULL) ((volatile u8 *)sh)[off] = 0;

    u32 word_count = 0;
    u64 reconciled_slot = 0;
    u64 plan_err = build_fresh_plan(bias, counter_base, support_nodes, default_nodes, shadow_ptr,
                                    sh->plan, &word_count, &reconciled_slot);
    if (plan_err) {
        sys6(215, reg, (long)CINE_SHARED_BYTES, 0, 0, 0, 0);
        req->outcome = CINE_OUT_REFUSED_GUARD;
        req->status = (u64)-116;
        req->detail = plan_err;
        req->t_done_ns = mono_now();
        return -116;
    }
    req->words_planned = word_count;

    /* Step 5: Pre-clone quiescence + stop-the-world publication loop (retries ONLY on 0-poke transient refusals) */
    sh->target_pid = pid;
    sh->parent_tid = tid;
    sh->bias = bias;
    sh->owned = owned_detected;
    sh->fl23_relocated = fl23_relocated;
    sh->shadow_ptr = shadow_ptr;
    sh->word_count = word_count;
    sh->reconciled_slot = reconciled_slot;

    long final_rc = -11;
    u32 d_retries = 0, other_retries = 0;
    for (u32 attempt = 0; attempt < (CINE_MAX_D_RETRIES + CINE_MAX_OTHER_RETRIES); ++attempt) {
        parent_wait_quiescent(pid, sh->tids_a, sh->tids_b, &req->pre_quiesce_skips);
        if (!req->t_quiescent_ns) req->t_quiescent_ns = mono_now();

        req->attempts = attempt + 1u;
        sh->child_status = 0;
        sh->child_detail = 0;
        memset(&sh->commit_out, 0, sizeof(sh->commit_out));

        req->controller_unresolved = 1;
        long child = sys6(220, 0, 0, 0, 0, 0, 0); /* clone / fork */
        if (child == 0) run_child_controller(sh);
        if (child < 0) {
            req->controller_unresolved = 0;
            req->outcome = CINE_OUT_ERROR;
            req->status = (u64)child;
            req->detail = 40ULL;
            final_rc = child;
            break;
        }

        int exit_status = 0;
        long waited = 0;
        for (u32 w = 0; w < 5000u; ++w) {
            waited = sys6(260, child, (long)&exit_status, 0x40000001, 0, 0, 0);
            if (waited == child || (waited < 0 && waited != -4)) break;
            sleep_ns(1000000ULL);
        }
        if (waited != child || ((u32)exit_status & 0xffU)) {
            req->outcome = CINE_OUT_ERROR;
            req->status = (u64)-115;
            req->detail = (waited != child) ? 41ULL : (u64)(u32)exit_status;
            req->t_done_ns = mono_now();
            /* Do NOT unmap if child state is unresolved */
            return -115;
        }
        req->controller_unresolved = 0;
        __asm__ volatile("dmb ish" ::: "memory");

        req->threads_total = sh->threads_total;
        req->threads_seized = sh->threads_seized;
        req->threads_detached = sh->threads_detached;
        req->freeze_ns = sh->freeze_ns;
        req->last_child_status = sh->child_status;
        req->last_child_detail = sh->child_detail;
        req->commit_phase = sh->commit_out.phase;
        req->commit_error = (u64)sh->commit_out.error;
        req->rollback_verified = sh->commit_out.rollback_verified;
        req->uncertain = sh->commit_out.uncertain;

        if (sh->child_status == CHILD_OK && sh->commit_out.committed == 1 &&
            sh->threads_seized == sh->threads_detached) {
            req->words_written = sh->commit_out.confirmed_after;
            req->outcome = CINE_OUT_PUBLISHED;
            req->status = 0;
            req->detail = reconciled_slot;
            final_rc = 0;
            break;
        }

        /* Never retry after any poke or detach failure */
        int zero_pokes = (sh->commit_out.poke_calls == 0);
        if (sh->child_status == CHILD_D_STATE && zero_pokes) {
            ++req->d_state_refusals;
            if (++d_retries < CINE_MAX_D_RETRIES) {
                sleep_ns(150000000ULL);
                continue;
            }
            req->outcome = CINE_OUT_REFUSED_TRANSIENT;
            req->status = (u64)-11;
            req->detail = sh->child_detail;
            final_rc = -11;
            break;
        }
        if (zero_pokes && (sh->child_status == CHILD_CODE_BUSY ||
                           sh->child_status == CHILD_CHURN ||
                           sh->child_status == CHILD_BUDGET ||
                           sh->child_status == CHILD_SEIZE_FAIL ||
                           sh->child_status == CHILD_INTR_FAIL ||
                           sh->child_status == CHILD_WAIT_FAIL)) {
            if (sh->child_status == CHILD_CODE_BUSY) ++req->busy_refusals;
            if (++other_retries < CINE_MAX_OTHER_RETRIES) {
                sleep_ns(500000000ULL);
                continue;
            }
            req->outcome = CINE_OUT_REFUSED_TRANSIENT;
            req->status = (u64)-11;
            req->detail = sh->child_detail;
            final_rc = -11;
            break;
        }

        if (sh->child_status == CHILD_GUARD_MISMATCH) {
            req->outcome = CINE_OUT_REFUSED_GUARD;
            req->status = (u64)-116;
            req->detail = sh->child_detail;
            final_rc = -116;
        } else if (sh->child_status == CHILD_COMMIT_ROLLED) {
            req->outcome = CINE_OUT_ROLLED_BACK;
            req->status = (u64)-5;
            req->detail = sh->child_detail;
            final_rc = -5;
        } else {
            req->outcome = CINE_OUT_ERROR;
            req->status = (u64)-5;
            req->detail = sh->child_detail;
            final_rc = -5;
        }
        break;
    }

    sys6(215, reg, (long)CINE_SHARED_BYTES, 0, 0, 0, 0);
    req->t_done_ns = mono_now();
    return final_rc;
}
