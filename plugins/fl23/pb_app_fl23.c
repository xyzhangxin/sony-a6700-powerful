/* PowerBox Native PIC App: FL23 Creative Look Runtime Adapter (Type B).
 *
 * Wraps the hardware-verified fl23_fast_core_package (passed as SHA-256 pinned aux_blob
 * inside com.powerbox.fl23.pb) and publishes "pb.fl23.runtime" v1 on the PowerBox named
 * service bus so downstream Apps discover owned_base and generation cleanly.
 */
#include "pb_app.h"

/* Shared FL23 runtime interface published via service bus as "pb.fl23.runtime" v1 */
struct pb_fl23_runtime_service {
    u64 generation;
    u64 owned_base;
    u64 saved_selector;
    u64 ap_published;
};


#include "pb_fl23_pin.h"
#include "fl23_fixed_calibration_identity.c"
#include "ap-worker-profile.h"

#ifndef FL23_RUNTIME_SERVICE
#define FL23_RUNTIME_SERVICE "pb.fl23.runtime"
#endif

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
    const void *checkpoint_context;
    void (*record_checkpoint)(const void *, u32);
};

struct fl23_app_priv {
    struct pb_fl23_runtime_service svc;
    u64 published_once;
    u64 last_rc;
    i64 cp_witness_rc;
};
_Static_assert(sizeof(struct fl23_fast_request) == 312u, "FL23 diagnostic request ABI");

static void fl23_checkpoint(const void *context, u32 checkpoint) {
    const struct pb_host_api *host = context;
    if (!host->service_query) return;
    const struct pb_phase_checkpoint_service *service =
        host->service_query(PB_PHASE_CHECKPOINT_SERVICE, 1u);
    if (service && service->record) service->record(host, checkpoint);
}

__attribute__((visibility("hidden")))
void *memset(void *dst, int v, unsigned long n) {
    volatile u8 *d = dst;
    for (unsigned long i = 0; i < n; ++i) d[i] = (u8)v;
    return dst;
}

__attribute__((visibility("hidden")))
void *memcpy(void *dst, const void *src, unsigned long n) {
    volatile u8 *d = dst;
    const volatile u8 *s = src;
    for (unsigned long i = 0; i < n; ++i) d[i] = s[i];
    return dst;
}

static long fl23_wait_5ms(void) {
    const long pause[2] = {0, 5000000};
    register long x8 __asm__("x8") = 101;
    register long x0 __asm__("x0") = (long)pause;
    register long x1 __asm__("x1") = 0;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1) : "memory", "cc");
    return x0;
}

static int fl23_bytes_match(const struct pb_host_api *host, u64 address,
                            const u8 *expected, u32 bytes) {
    u8 readback[FL23_APP_BOOT_CODE_BYTES];
    if (!host->mem_read_safe || bytes > sizeof(readback) ||
        host->mem_read_safe(address, readback, bytes) != 0)
        return 0;
    for (u32 i = 0; i < bytes; ++i)
        if (readback[i] != expected[i]) return 0;
    return 1;
}

static int fl23_bind_osal(const struct pb_host_api *host, u64 app, FixedOsal *osal) {
    u64 mapped_base = 0, entry[8];
    for (u32 i = 0; i < 8u; ++i) {
        const struct Fl23OsalBinding *row = &fl23_osal_bindings[i];
        if (!fl23_bytes_match(host, app + row->plt, row->app_code, sizeof(row->app_code)) ||
            host->mem_read_safe(app + row->slot, &entry[i], 8u) != 0 ||
            entry[i] < row->symbol || entry[i] >= 0x8000000000ULL)
            return -1;
        u64 candidate = entry[i] - row->symbol;
        if (!candidate || (candidate & 4095u) || (i && candidate != mapped_base) ||
            !fl23_bytes_match(host, entry[i], row->lib_code, sizeof(row->lib_code)))
            return -1;
        mapped_base = candidate;
    }
    *osal = (FixedOsal){
        (void *)entry[0], (void *)entry[1], (void *)entry[2], (void *)entry[3],
        (void *)entry[4], (void *)entry[5], (void *)entry[6], (void *)entry[7],
    };
    return 0;
}

/* Perform the real AP->CP fixed-calibration proof so CP's pin_note_epoch commits
 * `generation` into CP .Lepoch_witness BEFORE bit 1 of 0x148e8bc8 is set.
 * Never forge bit 1 when the CP proof cannot be verified. */
static long fl23_confirm_cp_epoch_witness(const struct pb_host_api *host, u64 generation,
                                          int (*publish)(u64, u32)) {
    u64 app = host->app_bias;
    if (!app || (app & 4095u) || app >= 0x8000000000ULL - FL23_APP_MAX_RVA ||
        !host->mem_read_safe || !host->monotonic_ns || !fl23_valid_generation(generation))
        return -22;
    const u64 *ready = (const u64 *)(app + FL23_APP_BOOT_JOURNAL + 8u);
    u64 cur = __atomic_load_n(ready, __ATOMIC_ACQUIRE);
    if ((cur >> 2) != generation) return -116;
    if (cur & 2u) return 0;

    if (!fl23_bytes_match(host, app + FL23_APP_BOOT_ENTRY, fl23_app_boot_entry, sizeof(fl23_app_boot_entry)) ||
        !fl23_bytes_match(host, app + FL23_APP_MENU_ENTRY, fl23_app_menu_entry, sizeof(fl23_app_menu_entry)) ||
        !fl23_bytes_match(host, app + FL23_APP_BOOT_CODE, fl23_app_boot_code, sizeof(fl23_app_boot_code)))
        return -116;

    FixedOsal osal;
    if (fl23_bind_osal(host, app, &osal) != 0) return -116;

    const u64 start = host->monotonic_ns();
    if (!start) return -5;
    const u64 deadline = start + 2000000000ULL;
    FixedQueue proof;
    memset(&proof, 0, sizeof(proof));
    int status = fl23_fixed_ap_open(&proof, generation, 1u, deadline, &osal);
    if (status <= 0) return status < 0 ? -115 : -11;

    u64 previous = start;
    for (u32 attempt = 0; attempt < 402u; ++attempt) {
        if ((__atomic_load_n(ready, __ATOMIC_ACQUIRE) >> 2) != generation) return -116;
        u64 now = host->monotonic_ns();
        if (!now || now < previous || now >= deadline) break;
        previous = now;
        status = fl23_fixed_ap_poll(&proof, now, &osal, publish);
        if (status == 1) return 0;
        if (status < 0) return -115;
        if (status == 2) continue;
        if (fl23_wait_5ms()) break;
    }
    if ((__atomic_load_n(ready, __ATOMIC_ACQUIRE) >> 2) != generation) return -116;
    status = fl23_fixed_ap_poll(&proof, deadline, &osal, publish);
    return status < 0 ? -115 : -110;
}

__attribute__((visibility("default")))
long pb_app_entry(const struct pb_host_api *host, u32 op, u32 phase_idx, void *arg) {
    if (!host || host->abi_version != PB_ABI_VER || !host->app_state) return PB_ERR_FATAL;
    struct fl23_app_priv *priv = (struct fl23_app_priv *)host->app_state;
    struct pb_phase_result *res = (struct pb_phase_result *)arg;

    if (op == PB_OP_PROBE) {
        if (!host->aux_data || host->aux_bytes < 128u || !host->boot_generation || !host->app_bias) {
            if (res) res->detail = 0x464c3031ULL; /* FL01 */
            return PB_ERR_FATAL;
        }
        return PB_OK;
    }

    if (op == PB_OP_STATUS) {
        struct pb_app_status *st = (struct pb_app_status *)arg;
        if (st) {
            st->running = priv->published_once ? 1u : 0u;
            st->hot_stop_ready = 0u;
            st->generation = priv->svc.generation;
            st->detail = priv->svc.owned_base;
        }
        return PB_OK;
    }

    if (op == PB_OP_STOP) {
        return PB_ERR_NOTSUP; /* FL23 runtime pins live App tables until reboot */
    }

#define FL23_FAST_READY_RVA   0x148e8bc8ULL
#define FL23_FAST_PUBLISH_RVA 0x378e180ULL

    if (op == PB_OP_PHASE_RUN && phase_idx == 0u) {
        fl23_checkpoint(host, 1u);
        /* PowerBox base has zero FL23 worker code; com.powerbox.fl23 owns its own readiness epoch. */
        typedef int (*fl23_publish_fn)(u64, u32);
        fl23_publish_fn publish = (fl23_publish_fn)(host->app_bias + FL23_FAST_PUBLISH_RVA);
        u64 ready = __atomic_load_n((const u64 *)(host->app_bias + FL23_FAST_READY_RVA), __ATOMIC_ACQUIRE);
        u64 generation = ready >> 2;
        if (!generation) {
            generation = host->boot_generation ? host->boot_generation : 1ULL;
            int prc = publish(generation, 0u);
            if (prc != 0) {
                ready = __atomic_load_n((const u64 *)(host->app_bias + FL23_FAST_READY_RVA), __ATOMIC_ACQUIRE);
                generation = ready >> 2;
                if (!generation) {
                    if (res) {
                        res->retry_hint_ms = 250u;
                        res->detail = (u64)prc;
                    }
                    return PB_RETRY_TRANSIENT;
                }
            }
        }

        /* WBI2 fast idempotency if already published in this process */
        fl23_checkpoint(host, 2u);
        if (priv->published_once && host->boot_kind == PB_TRIG_WBI2_WAKE) {
            priv->cp_witness_rc = fl23_confirm_cp_epoch_witness(host, generation, publish);
            priv->svc.generation = generation;
            (void)host->service_register(FL23_RUNTIME_SERVICE, 1u, &priv->svc);
            if (res) res->detail = priv->svc.owned_base;
            return PB_OK_ALREADY;
        }

        struct pb_a1_loaded mod;
        memset(&mod, 0, sizeof(mod));
        const u8 *pin = pb_fl23_aux_digest_enabled ? pb_fl23_aux_digest : 0;
        fl23_checkpoint(host, 3u);
        long rc = host->load_a1(host->aux_data, host->aux_bytes, pin, &mod);
        if (rc != 0) {
            if (res) res->detail = (u64)rc;
            return PB_ERR_FATAL;
        }

        struct fl23_fast_request req;
        memset(&req, 0, sizeof(req));
        req.magic = 0x54533346u; /* "F3ST" */
        req.version = 4u;
        req.bias = host->app_bias;
        req.generation = generation;
        req.checkpoint_context = host;
        req.record_checkpoint = fl23_checkpoint;

        typedef long (*fast_entry_fn)(struct fl23_fast_request *);
        fl23_checkpoint(host, 4u);
        rc = ((fast_entry_fn)mod.entry)(&req);
        fl23_checkpoint(host, 5u);

        if (!req.controller_unresolved) {
            (void)host->unmap_a1(&mod);
        }

        priv->last_rc = (u64)rc;
        fl23_checkpoint(host, 6u);
        if (req.controller_unresolved) {
            if (res) res->detail = req.status_detail ? req.status_detail : (u64)rc;
            return PB_ERR_UNCERTAIN;
        }
        if (rc != 0) {
            if (res) res->detail = req.status_detail ? req.status_detail : (u64)rc;
            if (rc == -11 || rc == -16 || rc == -116) {
                if (res) res->retry_hint_ms = 250u;
                return PB_RETRY_TRANSIENT;
            }
            return PB_ERR_FATAL;
        }

        /* Confirm CP calibration & commit epoch witness on CP before publishing bit 1. */
        fl23_checkpoint(host, 7u);
        priv->cp_witness_rc = fl23_confirm_cp_epoch_witness(host, generation, publish);
        priv->svc.generation = generation;
        priv->svc.owned_base = req.owned_out;
        priv->svc.saved_selector = req.saved_selector;
        priv->svc.ap_published = req.ap_published;
        priv->published_once = 1u;
        (void)host->service_register(FL23_RUNTIME_SERVICE, 1u, &priv->svc);

        fl23_checkpoint(host, 8u);

        if (res) res->detail = req.owned_out;
        return req.ap_published ? PB_OK : PB_OK_ALREADY;
    }

    return PB_ERR_FATAL;
}
