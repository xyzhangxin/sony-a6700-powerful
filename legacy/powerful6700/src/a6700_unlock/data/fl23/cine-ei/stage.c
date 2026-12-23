/* Flat PIC Stage 5 loader for boot-mounted RAM Cine EI / Cine EI Quick. */
#include "boot-abi.h"
#include "loader.c"
#include "cine-ei-boot-profile.h"

#define CINE_BOOT_MAGIC     0x314945454e494346ULL
#define CINE_BOOT_VERSION   1u
#define CINE_CTX_DIAG_OFF   2816u
#define CINE_OWNED_DIAG_OFF 0x1e5c00ULL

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
_Static_assert(sizeof(struct cine_ei_boot_request) == 256, "cine_ei_boot_request size mismatch");

static void copy_diag(volatile u64 *dst, const struct cine_ei_boot_request *req) {
    const u64 *src = (const u64 *)req;
    dst[0] = 0;
    for (u32 i = 1; i < 32u; ++i) dst[i] = src[i];
    __atomic_store_n(&dst[0], src[0], __ATOMIC_RELEASE);
}

__attribute__((visibility("hidden")))
long fl23_cine_ei_stage_entry(struct a1_boot_context *c) {
    if (!c || c->version != 1 || c->worker_state != 5 || !c->bias || (c->bias & 4095ULL))
        return -22;

    const volatile u64 *fl23_d = (const volatile u64 *)((const u8 *)c + 416u);
    u64 generation = (fl23_d[0] == 0x31534633324c4641ULL) ? fl23_d[3] : 0ULL;
    u64 owned_in   = (fl23_d[0] == 0x31534633324c4641ULL) ? fl23_d[4] : 0ULL;

    struct cine_ei_boot_request req;
    for (u32 i = 0; i < 32u; ++i) ((u64 *)&req)[i] = 0;
    req.magic = CINE_BOOT_MAGIC;
    req.version = CINE_BOOT_VERSION;
    req.generation = generation;
    req.bias = c->bias;
    req.owned_in = owned_in;

    struct a1_loaded mod = {0};
    long rc = fl23_a1_load(cine_ei_core_package, sizeof(cine_ei_core_package), cine_ei_core_digest, &mod);
    if (rc) {
        req.outcome = 6;
        req.status = (u64)rc;
        req.detail = 0xeeeeeeeeULL;
        copy_diag((volatile u64 *)((u8 *)c + CINE_CTX_DIAG_OFF), &req);
        return rc;
    }

    typedef long (*cine_entry_fn)(struct cine_ei_boot_request *);
    rc = ((cine_entry_fn)mod.entry)(&req);

    if (!req.controller_unresolved) {
        long unmap_rc = a1_sc(215, mod.mapping, mod.bytes, 0, 0, 0, 0);
        if (!rc && unmap_rc) rc = unmap_rc;
    }

    copy_diag((volatile u64 *)((u8 *)c + CINE_CTX_DIAG_OFF), &req);
    u64 diag_owned = req.owned_detected ? req.owned_detected : owned_in;
    if (diag_owned >= 4096ULL && diag_owned < 0x8000000000ULL - 0x200000ULL) {
        copy_diag((volatile u64 *)(diag_owned + CINE_OWNED_DIAG_OFF), &req);
    }
    return rc;
}
