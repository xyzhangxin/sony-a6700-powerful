/* Keep the frozen FL23 publisher and name service unchanged. */
#include "fl23_names.inc"
#include "pb_cleanup_verified.h"

__attribute__((visibility("default")))
long pb_app_entry(const struct pb_host_api *host, u32 op, u32 phase, void *arg) {
    if (op != PB_OP_RESOURCE) return fl23_names_entry(host, op, phase, arg);
    if (!host || host->abi_version != PB_ABI_VER || !host->app_state) return PB_ERR_FATAL;
    /* No editable assets. The core represents unsupported describe/list as null/[]. */
    if (phase || !pb_cleanup_request(arg)) return PB_ERR_NOTSUP;
    struct fl23_names_state *s = host->app_state;
    if (__atomic_load_n(&s->busy, __ATOMIC_ACQUIRE) || s->active || s->uncertain ||
        s->app.published_once || s->app.svc.ap_published) return -16;
    /* /setting/fl23 is the base carrier, not FL23's private state. */
    return pb_remove_verified("/setting/fl23nbk", 0);
}
