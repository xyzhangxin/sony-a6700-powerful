/* AP-only startup stage. The detached boot worker owns this transaction. */
#include "boot-abi.h"
#include "fl23_fixed_calibration_identity.c"
#include "fl23_wbi_epoch_journal.c"
#include "ap-worker-profile.h"

void *memcpy(void *destination, const void *source, unsigned long bytes) {
    volatile u8 *to = destination;
    const volatile u8 *from = source;
    for (unsigned long i = 0; i < bytes; ++i) to[i] = from[i];
    return destination;
}

static int read_mapped(u64 address, void *out, u32 bytes) {
    int pipe[2];
    if (call(59, (long)pipe, 0x80000, 0, 0)) return -1;
    long written = call(64, pipe[1], address, bytes, 0);
    long received = written == bytes ? call(63, pipe[0], (long)out, bytes, 0) : -1;
    long first = call(CLOSE, pipe[0], 0, 0, 0);
    long second = call(CLOSE, pipe[1], 0, 0, 0);
    return received == bytes && !first && !second ? 0 : -1;
}

static int bytes_match(u64 address, const u8 *expected, u32 bytes) {
    u8 readback[FL23_APP_BOOT_CODE_BYTES];
    if (bytes > sizeof(readback) || read_mapped(address, readback, bytes)) return 0;
    for (u32 i = 0; i < bytes; ++i)
        if (readback[i] != expected[i]) return 0;
    return 1;
}

static int bind_osal(u64 app, FixedOsal *osal) {
    u64 mapped_base = 0, entry[8];
    for (u32 i = 0; i < 8; ++i) {
        const struct Fl23OsalBinding *row = &fl23_osal_bindings[i];
        if (!bytes_match(app + row->plt, row->app_code, sizeof(row->app_code)) ||
            read_mapped(app + row->slot, &entry[i], 8) || entry[i] < row->symbol ||
            entry[i] >= 0x8000000000ull) return -1;
        u64 candidate = entry[i] - row->symbol;
        if (!candidate || (candidate & 4095u) || (i && candidate != mapped_base) ||
            !bytes_match(entry[i], row->lib_code, sizeof(row->lib_code))) return -1;
        mapped_base = candidate;
    }
    *osal = (FixedOsal){(void *)entry[0], (void *)entry[1], (void *)entry[2], (void *)entry[3],
                        (void *)entry[4], (void *)entry[5], (void *)entry[6], (void *)entry[7]};
    return 0;
}

static u64 monotonic_ns(void) {
    long ts[2];
    if (call(113, 1, (long)ts, 0, 0) || ts[0] < 0 || ts[0] > 1000000000L ||
        ts[1] < 0 || ts[1] >= 1000000000L) return 0;
    return (u64)ts[0] * 1000000000ull + ts[1];
}

static long wait_background(void) {
    const long pause[2] = {0, 5000000};
    return call(101, (long)pause, 0, 0, 0);
}

/* The legacy dispatcher can schedule us before it returns from detach.
 * A restore retains the worker's original cookie only until pre-thaw reset. */
static long await_boot_context(const struct a1_boot_context *ctx, const BootJournal *journal,
                               u64 cookie, u64 *accepted_phase) {
    u64 start = 0;
    for (u32 poll = 0; ; ++poll) {
        u64 phase = __atomic_load_n(&journal->phase, __ATOMIC_ACQUIRE);
        if ((phase >> 32) != cookie || cookie == 0xffffffffu ||
            __atomic_load_n(&journal->ready, __ATOMIC_ACQUIRE) ||
            ((u32)phase && !valid_boot_phase(phase))) return -116;
        u64 parent = __atomic_load_n(&ctx->parent_state, __ATOMIC_ACQUIRE);
        long create = __atomic_load_n(&ctx->create_rc, __ATOMIC_ACQUIRE);
        long detach = __atomic_load_n(&ctx->detach_rc, __ATOMIC_ACQUIRE);
        if ((parent != 1 && parent != 2) || (create && create != -999) ||
            (detach && detach != -999)) return -22;
        if (start) {
            u64 now = monotonic_ns();
            if (!now || now < start) return -5;
            if (now - start > 250000000ull) return -110;
        }
        if (parent == 2 && !create && !detach && valid_boot_phase(phase)) {
            *accepted_phase = phase;
            return 0;
        }
        if (poll == 50) return -110;
        if (!start) {
            start = monotonic_ns();
            if (!start) return -5;
        }
        long status = wait_background();
        if (status) return status;
    }
}

static long run_proof(FixedQueue *request, const FixedOsal *osal, const u64 *ready, u64 generation,
                      int (*publish)(u64, u32)) {
    const u64 start = monotonic_ns();
    if (!start) return -5;
    const u64 deadline = start + 2000000000ull;
    int status = fl23_fixed_ap_open(request, generation, 1, deadline, osal);
    if (status <= 0) return status < 0 ? -115 : -11;
    u64 previous = start;
    for (u32 attempt = 0; attempt < 402; ++attempt) {
        if ((__atomic_load_n(ready, __ATOMIC_ACQUIRE) >> 2) != generation) return -116;
        u64 now = monotonic_ns();
        if (!now || now < previous || now >= deadline) break;
        previous = now;
        status = fl23_fixed_ap_poll(request, now, osal, publish);
        if (status == 1) return 0;
        if (status < 0) return -115;
        if (status == 2) continue;
        if (wait_background()) break;
    }
    /* An ID from a restored stack is no proof of ownership. It may have
     * already been assigned to the current startup by the native service. */
    if ((__atomic_load_n(ready, __ATOMIC_ACQUIRE) >> 2) != generation) return -116;
    status = fl23_fixed_ap_poll(request, deadline, osal, publish);
    return status < 0 ? -115 : -110;
}

static long map_scratch(void) {
    register long x8 __asm__("x8") = 222;
    register long x0 __asm__("x0") = 0, x1 __asm__("x1") = PAGE_BYTES;
    register long x2 __asm__("x2") = 3, x3 __asm__("x3") = 0x22;
    register long x4 __asm__("x4") = -1, x5 __asm__("x5") = 0;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5) : "memory", "cc");
    return x0;
}

__attribute__((section(".text.stage_entry")))
long fl23_native_ap_worker(struct a1_boot_context *ctx) {
    long tid = call(178, 0, 0, 0, 0);
    if (!ctx || ctx->version != 1 || ctx->worker_state != 5 || !ctx->app_this || tid <= 0 ||
        !ctx->creator_tid || (u64)tid == ctx->creator_tid || ctx->pid != (u64)call(172, 0, 0, 0, 0) ||
        !ctx->bias || (ctx->bias & 4095) || ctx->bias >= 0x8000000000ull - FL23_APP_MAX_RVA) return -22;

    u64 app = ctx->bias;
    if (!bytes_match(app + FL23_APP_BOOT_ENTRY, fl23_app_boot_entry, sizeof(fl23_app_boot_entry)) ||
        !bytes_match(app + FL23_APP_MENU_ENTRY, fl23_app_menu_entry, sizeof(fl23_app_menu_entry)) ||
        !bytes_match(app + FL23_APP_BOOT_CODE, fl23_app_boot_code, sizeof(fl23_app_boot_code))) return -116;
    BootJournal *journal = (void *)(app + FL23_APP_BOOT_JOURNAL);
    u64 phase_ready[2], phase;
    if (read_mapped((u64)journal, phase_ready, sizeof(phase_ready)) || phase_ready[1]) return -116;
    long startup = await_boot_context(ctx, journal, phase_ready[0] >> 32, &phase);
    if (startup) return startup;
    FixedOsal osal;
    if (bind_osal(app, &osal)) return -116;

    long scratch = map_scratch();
    if (scratch <= 0 || ((u64)scratch & 4095u)) return -12;
    u64 generation = bind_boot_phase(journal, (u64 *)scratch, phase);
    long unmapped = call(215, scratch, PAGE_BYTES, 0, 0);
    if (unmapped || !generation) return -5;

    FixedQueue proof = {0};
    int (*publish)(u64, u32) = (void *)(app + FL23_APP_PUBLISH);
    long status = run_proof(&proof, &osal, &journal->ready, generation, publish);
    /* This existing gap follows the names observer. Preserve resource
     * identities when OSAL cannot confirm cleanup. */
    volatile u64 *diag = (void *)((u8 *)ctx + 4032u);
    diag[1] = generation;
    diag[2] = status;
    diag[3] = proof.queue;
    diag[4] = (u64)proof.unconfirmed;
    __atomic_store_n(diag, 0x3157464f4f525041ull, __ATOMIC_RELEASE);
    return status;
}
