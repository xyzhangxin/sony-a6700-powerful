/* Presence only. No registrations, callbacks, storage or menu mutations.
 * The minimal offline host has no service bus. An actual PB host can differ.
 * See references/services.md for the result bits and limits. */
#include "pb_app.h"
#include "pb_menu_hub.h"
#include "pb_look_name_policy.h"

static u64 available(const struct pb_host_api *h) {
    if (!h->service_query) return 0;
    u64 bits = 1;
    const struct pb_menu_hub_service *hub =
        h->service_query("pb.menu_hub", PB_MENU_HUB_VERSION);
    if (hub && hub->version == PB_MENU_HUB_VERSION &&
        hub->register_text_client && hub->unregister_text_client) bits |= 2;
    if (h->service_query(PB_PHASE_CHECKPOINT_SERVICE, 1)) bits |= 4;
    if (h->service_query("pb.clook.registry", 1)) bits |= 8;
    if (pb_look_names_enabled(h)) bits |= 16;
    if (h->service_query("pb.fl23.runtime", 1)) bits |= 32;
    return bits;
}

long pb_app_entry(const struct pb_host_api *h, u32 op, u32 idx, void *arg) {
    if (!h || h->abi_version != PB_ABI_VER || !h->app_state || idx) return PB_ERR_FATAL;
    if (op == PB_OP_PROBE || op == PB_OP_STOP) return PB_OK;
    if (op != PB_OP_PHASE_RUN) return PB_ERR_NOTSUP;
    if (!arg) return PB_ERR_FATAL;
    ((struct pb_phase_result *)arg)->detail = available(h);
    return PB_OK;
}
