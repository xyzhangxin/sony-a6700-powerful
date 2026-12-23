#ifndef PB_APP_H
#define PB_APP_H

#include "pb_format.h"

/* Standard return codes for all .pb App phases & operations */
#define PB_OK                   0L
#define PB_OK_ALREADY           1L   /* Idempotent fast return (e.g. WBI2 wake) */
#define PB_RETRY_TRANSIENT      2L   /* Transiently not ready -> deferred retry queue */
#define PB_ERR_FATAL           -1L   /* Deterministic refusal (guard mismatch, unsupported) */
#define PB_ERR_UNCERTAIN       -2L   /* Mid-write/controller uncertain -> stop & pin */
#define PB_ERR_NOTSUP          -3L   /* Operation unsupported (e.g. hot_stop) */

/* Single-entry dispatcher ops for Type B Native PIC Apps */
#define PB_OP_PROBE             1u
#define PB_OP_PHASE_RUN         2u
#define PB_OP_STOP              3u
#define PB_OP_STATUS            4u
#define PB_OP_RESOURCE          5u /* Pure resource operation; never starts the runtime phase. */

#define PB_RESOURCE_ABI 1u
#define PB_RESOURCE_DESCRIBE 1u
#define PB_RESOURCE_LIST 2u
#define PB_RESOURCE_READ 3u
#define PB_RESOURCE_WRITE 4u
#define PB_RESOURCE_DELETE 5u
#define PB_RESOURCE_CLEANUP 6u
#define PB_RESOURCE_PREFLIGHT 7u /* Read only, slot zero, no I/O buffers. Only zero authorizes the action. */

struct pb_resource_request {
    u32 version, action, slot, duration_ms;
    const char *name;
    const u8 *input;
    u64 input_bytes;
    u8 *output;
    u64 output_cap, output_bytes;
    char content_type[48];
};

/* Named service bus limits */
#define PB_MAX_SERVICES         16u

struct pb_a1_loaded {
    u64 version;
    u64 state;
    u64 mapping;
    u64 bytes;
    u64 entry;
    long error;
    long cleanup_error;
    u64 reserved;
};
_Static_assert(sizeof(struct pb_a1_loaded) == 64, "pb_a1_loaded matches a1_loaded ABI");

struct pb_phase_result {
    u64 detail;
    u32 retry_hint_ms;
    u32 reserved;
};

struct pb_app_status {
    u32 running;
    u32 hot_stop_ready;
    u64 generation;
    u64 detail;
};

/* Optional host-owned service. Only the active phase can record a checkpoint. */
struct pb_host_api;
#define PB_PHASE_CHECKPOINT_SERVICE "pb.phase.checkpoint"
struct pb_phase_checkpoint_service {
    void (*record)(const struct pb_host_api *host, u32 checkpoint);
};

/* Host API v1 injected into every Native PIC App */
struct pb_host_api {
    u32 abi_version;
    u32 boot_kind;
    u64 app_bias;
    u64 boot_generation;
    u64 pid;
    void *boot_ctx;
    void *app_state;
    const u8 *aux_data;
    u64 aux_bytes;

    long (*mem_read_safe)(u64 va, void *out, u32 bytes);
    long (*patch_apply)(const struct pb_patch_record *recs, u32 count, u64 *detail_out);
    long (*patch_revert)(const struct pb_patch_record *recs, u32 count, u64 *detail_out);
    long (*load_a1)(const u8 *pkg, u64 len, const u8 *expected_sha, struct pb_a1_loaded *out);
    long (*unmap_a1)(struct pb_a1_loaded *mod);
    long (*service_register)(const char *name, u32 version, void *iface);
    void *(*service_query)(const char *name, u32 min_version);
    u64  (*monotonic_ns)(void);
    u32  (*readiness_mask)(void);
};

typedef long (*pb_app_entry_fn)(const struct pb_host_api *host, u32 op, u32 phase_idx, void *arg);

struct pb_core_request {
    u64 magic;           /* 0x3145524f43425000ULL */
    u64 version;         /* 1 */
    u64 app_bias;
    u64 boot_generation;
    u32 boot_kind;
    u32 readiness_mask;
    u64 base_caps_mask;
    void *boot_ctx;
    u64 out_status;
    u64 out_log_ptr;
    u64 out_manual_fn;
    u64 out_control_fn;
};

struct pb_control_request {
    u64 magic;           /* 0x314c544342500000ULL */
    u32 op;
    u32 arg0;
    u64 in_ptr;
    u64 in_len;
    u64 out_ptr;
    u64 out_cap;
    i64 out_status;
    u64 out_len;
};

struct pb_manual_request {
    u64 magic;           /* 0x314e414d42500000ULL */
    u32 op;
    u32 mode_arg;
    char app_id[32];
    i64 out_status;
    u64 out_detail;
};

#endif /* PB_APP_H */
