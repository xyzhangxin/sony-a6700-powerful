#ifndef PB_LOOK_NAME_POLICY_H
#define PB_LOOK_NAME_POLICY_H

#include "pb_app.h"

/* The service bus is cleared at boot. Its opaque value is an enum, never an
 * address. A disabled value remains safe after the provider has been removed.
 * Consumers query at presentation time and never retain a provider pointer. */
#define PB_LOOK_NAME_POLICY "pb.look_names.zh.v1"
#define PB_LOOK_NAMES_ON  ((void *)0x4e5a4801UL)
#define PB_LOOK_NAMES_OFF ((void *)0x4e5a4802UL)
static inline int pb_look_names_enabled(const struct pb_host_api *host) {
    return host && host->service_query &&
           host->service_query(PB_LOOK_NAME_POLICY,1u) == PB_LOOK_NAMES_ON;
}

/* Optional FL23 subscriber. Only FL23, which pins its own instance until a
 * reboot, registers this interface. Its code owns the menu and its refresh. */
#define PB_LOOK_FL23_REFRESH "pb.fl23.names.v1"
struct pb_look_fl23_status {
    u32 layout, full, short_count, verified, changes, rollbacks;
};
struct pb_look_fl23_refresh {
    u64 boot;
    void *ctx;
    long (*sync)(void *ctx);
    long (*read)(void *ctx, struct pb_look_fl23_status *out);
};
#endif
