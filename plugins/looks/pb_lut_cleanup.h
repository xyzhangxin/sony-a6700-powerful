#ifndef PB_LUT_CLEANUP_H
#define PB_LUT_CLEANUP_H
#include "pb_cleanup_verified.h"

/* The combined plugin owns the look library and the former six-slot editor.
 * Use the runtime's slot path formatter and binding constants. */
static long lut_cleanup_verified(const struct pb_resource_request *r) {
    if (!pb_cleanup_request(r)) return -22;
    if (__atomic_load_n(&g_looks_wake.running, __ATOMIC_ACQUIRE) || g_looks_wake.spawned)
        return -16;
    static const char *const extensions[] = {".pblook", ".pblook.tmp", ".name", ".label"};
    char path[160];
    for (u32 slot = 1; slot <= 10; ++slot) {
        for (u32 i = 0; i < sizeof(extensions)/sizeof(*extensions); ++i) {
            looks_asset_path(path, slot, extensions[i]);
            long rc = pb_remove_verified(path, 0);
            if (rc) return rc;
        }
    }
    static const char *const files[] = {
        C_LOOKS_DIR "/state.a", C_LOOKS_DIR "/state.b", C_LOOKS_DIR "/state.tmp",
        C_LOOKS_DIR "/preview_slot", C_BIND_FILE_A, C_BIND_FILE_B, C_BIND_LEGACY_A, C_BIND_LEGACY_B
    };
    for (u32 i = 0; i < sizeof(files)/sizeof(*files); ++i) {
        long rc = pb_remove_verified(files[i], 0);
        if (rc) return rc;
    }
    long rc = pb_remove_verified(C_LOOKS_DIR, 1);
    return rc ? rc : pb_remove_verified(C_BIND_DIR, 1);
}
#endif
