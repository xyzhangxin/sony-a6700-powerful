#include "pb_app.h"

/* Counts successful starts during one module lifetime, not camera shutter events. */
struct State { u32 active; u32 starts; };
_Static_assert(sizeof(struct State) <= 4096, "app state too large");

long pb_app_entry(const struct pb_host_api *h, u32 op, u32 idx, void *arg) {
    if (!h || h->abi_version != PB_ABI_VER || !h->app_state || idx)
        return PB_ERR_FATAL;
    struct State *s = h->app_state;
    struct pb_phase_result *out = arg;
    if (op == PB_OP_PROBE) return PB_OK;
    if (op == PB_OP_PHASE_RUN) {
        if (s->active) {
            if (out) out->detail = s->starts;
            return PB_OK_ALREADY;
        }
        s->active = 1;
        ++s->starts;
    } else if (op == PB_OP_STOP) {
        s->active = 0;
    } else return PB_ERR_NOTSUP;
    if (out) out->detail = s->starts;
    return PB_OK;
}
