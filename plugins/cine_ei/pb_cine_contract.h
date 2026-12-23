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

#define CINE_BOOT_MAGIC          0x314945454e494346ULL /* "FCINEEI1" */
#define CINE_BOOT_VERSION        1u
#define CORE_BYTES 30096u
static const u8 core_pin[32]={216,225,192,37,1,126,29,226,54,90,7,45,166,105,253,59,149,219,13,198,171,201,239,185,228,19,234,77,125,39,213,5};
