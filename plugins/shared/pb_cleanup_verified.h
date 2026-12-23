#ifndef PB_CLEANUP_VERIFIED_H
#define PB_CLEANUP_VERIFIED_H
#include "pb_freestanding.h"

/* Only the package's fixed private paths. Never derive a target from a request.
 * A retry may find part of the set already gone. An inaccessible path is not
 * proof of absence. AT_REMOVEDIR refuses unexpected children without recursion. */
static long pb_remove_verified(const char *path, int directory) {
    long rc = pb_sc(35 /* unlinkat */, AT_FDCWD, (long)path, directory ? 0x200 : 0, 0, 0, 0);
    if (rc && rc != -2) return rc;
    rc = pb_sc(SYS_FACCESSAT, AT_FDCWD, (long)path, 0, 0, 0, 0);
    return rc == -2 ? PB_OK : rc ? rc : -5;
}

static int pb_cleanup_request(const struct pb_resource_request *r) {
    return r && r->version == PB_RESOURCE_ABI && r->action == PB_RESOURCE_CLEANUP &&
           !r->slot && !r->name && !r->input && !r->input_bytes && !r->output && !r->output_cap;
}
#endif
