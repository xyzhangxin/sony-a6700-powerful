#include "boot-abi.h"
#include "loader.c"
#include "fl23-fast-core-profile.h"

struct fl23_fast_request {
    u32 magic;
    u32 version;
    u64 bias;
    u64 generation;
    u64 owned_out;
    u64 status_detail;
    u64 saved_selector;
    u64 ap_published;
    u64 dispatch_armed;
    u64 controller_unresolved;
    u64 ctrl_attempts;
    u64 last_h14;
    u64 last_lifecycle;
    u64 last_plan_rc;
    u64 last_plan_error;
    u64 last_state_status;
    u64 last_state_error;
    u64 last_readers_status;
    u64 last_readers_tid;
    u64 last_readers_addr;
    u64 last_icon_status;
    u64 last_icon_lifecycle;
    u64 last_elapsed_stop_ns;
    u64 last_elapsed_total_ns;
    u64 uptime_entry_ns;
    u64 uptime_done_ns;
    u64 uptime_icon_ready_ns;
    u64 d_state_refusals;
    u64 budget_refusals;
    u64 last_h4_threads;
    u64 last_h7_seized;
    u64 last_h9_stopped;
    u64 last_h28_detail;
    u64 last_h29_expired;
    u64 pre_quiesce_skips;
    u64 other_refusals;
    u64 first_fail_h14;
    u64 first_fail_detail;
};

static void record_fl23_diag(struct a1_boot_context *c, long rc, const struct fl23_fast_request *req) {
    volatile u64 *d = (volatile u64 *)((u8 *)c + 416u);
    d[0] = 0;
    d[1] = 3;
    d[2] = (u64)rc;
    d[3] = req ? req->generation : 0;
    d[4] = req ? req->owned_out : 0;
    d[5] = req ? req->status_detail : 0;
    d[6] = req ? req->saved_selector : 0;
    d[7] = req ? req->ap_published : 0;
    d[8] = req ? req->dispatch_armed : 0;
    d[9] = req ? req->ctrl_attempts : 0;
    d[10] = req ? req->last_h14 : 0;
    d[11] = req ? req->last_lifecycle : 0;
    d[12] = req ? req->last_plan_rc : 0;
    d[13] = req ? req->last_plan_error : 0;
    d[14] = req ? req->last_state_status : 0;
    d[15] = req ? req->last_state_error : 0;
    d[16] = req ? req->last_readers_status : 0;
    d[17] = req ? req->last_readers_tid : 0;
    d[18] = req ? req->last_readers_addr : 0;
    d[19] = req ? req->last_icon_status : 0;
    d[20] = req ? req->last_icon_lifecycle : 0;
    d[21] = req ? req->last_elapsed_stop_ns : 0;
    d[22] = req ? req->last_elapsed_total_ns : 0;
    d[23] = req ? req->uptime_entry_ns : 0;
    d[24] = req ? req->uptime_done_ns : 0;
    d[25] = req ? req->uptime_icon_ready_ns : 0;
    d[26] = req ? req->d_state_refusals : 0;
    d[27] = req ? req->budget_refusals : 0;
    d[28] = req ? req->last_h4_threads : 0;
    d[29] = req ? req->last_h7_seized : 0;
    d[30] = req ? req->last_h9_stopped : 0;
    d[31] = req ? req->last_h28_detail : 0;
    d[32] = req ? req->last_h29_expired : 0;
    __atomic_store_n(d, 0x31534633324c4641ULL, __ATOMIC_RELEASE);
}

__attribute__((visibility("hidden")))
long fl23_native_fl23_stage_entry(struct a1_boot_context *c) {
    if (!c) return -22;
    if (c->version != 1 || c->worker_state != 5 || !c->bias || (c->bias & 4095) ||
        c->pid != (u64)a1_sc(172, 0, 0, 0, 0, 0, 0)) {
        record_fl23_diag(c, -22, 0);
        return -22;
    }
    if (c->reserved[6] || c->reserved[7] || c->reserved[10] || c->reserved[14]) {
        record_fl23_diag(c, -16, 0);
        return -16;
    }
    u64 ready = __atomic_load_n((const u64 *)(c->bias + FL23_FAST_READY_RVA), __ATOMIC_ACQUIRE);
    u64 generation = ready >> 2;
    if (!generation) {
        record_fl23_diag(c, -116, 0);
        return -116;
    }
    struct a1_loaded mod = {0};
    long rc = fl23_a1_load(fl23_fast_core_package, sizeof(fl23_fast_core_package), fl23_fast_core_digest, &mod);
    if (rc) {
        record_fl23_diag(c, rc, 0);
        return rc;
    }
    struct fl23_fast_request req = {
        .magic = 0x54533346u,
        .version = 3,
        .bias = c->bias,
        .generation = generation,
    };
    typedef long (*fast_entry_fn)(struct fl23_fast_request *);
    rc = ((fast_entry_fn)mod.entry)(&req);
    if (req.controller_unresolved) {
        record_fl23_diag(c, rc, &req);
        return rc;
    }
    long unmap_rc = a1_sc(215, mod.mapping, mod.bytes, 0, 0, 0, 0);
    if (!rc && unmap_rc) rc = unmap_rc;
    record_fl23_diag(c, rc, &req);
    if (!rc && req.owned_out) {
        volatile u64 *s = (volatile u64 *)((u8 *)c + 688u);
        volatile u64 *tim = (volatile u64 *)(req.owned_out + 0x1e5800ULL);
        tim[0] = 0;
        tim[1] = req.generation;
        tim[2] = s[0];
        tim[3] = s[1];
        tim[4] = req.uptime_entry_ns;
        tim[5] = req.uptime_icon_ready_ns;
        tim[6] = req.uptime_done_ns;
        tim[7] = 0;
        tim[8] = req.ctrl_attempts;
        tim[9] = req.d_state_refusals;
        tim[10] = req.budget_refusals;
        tim[11] = req.last_elapsed_stop_ns;
        tim[12] = req.last_elapsed_total_ns;
        tim[13] = 0;
        tim[14] = 0;
        tim[15] = 0;
        tim[16] = req.pre_quiesce_skips;
        tim[17] = req.other_refusals;
        tim[18] = req.first_fail_h14;
        tim[19] = req.first_fail_detail;
        tim[20] = 0;
        __atomic_store_n(tim, 0x314d495433324c46ULL, __ATOMIC_RELEASE);
        s[2] = (u64)tim;
    }
    return rc;
}
