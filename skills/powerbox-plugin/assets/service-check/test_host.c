/* Local contract tests only. Build separately from the AArch64 payload. */
#include <assert.h>
#include <string.h>
#include "plugin.c"

static long attach(unsigned row, unsigned title, unsigned value,
                   const char *(*radio)(unsigned, void *),
                   const char *(*main_text)(unsigned, unsigned, void *), void *ctx) {
    (void)row; (void)title; (void)value; (void)radio; (void)main_text; (void)ctx;
    assert(0 && "A read-only consumer must not register");
    return -1;
}
static long detach(unsigned row) {
    (void)row;
    assert(0 && "A read-only consumer must not unregister");
    return -1;
}
static struct pb_menu_hub_service menu = {PB_MENU_HUB_VERSION, 0, attach, detach};
static void *policy;
static int present;
static void *query(const char *name, u32 version) {
    if (!strcmp(name, "pb.menu_hub")) {
        assert(version == PB_MENU_HUB_VERSION);
        return present ? &menu : 0;
    }
    assert(version == 1);
    return !strcmp(name, PB_LOOK_NAME_POLICY) ? policy : 0;
}
static void check(struct pb_host_api *host, u64 expected) {
    struct pb_phase_result result = {0};
    assert(pb_app_entry(host, PB_OP_PHASE_RUN, 0, &result) == PB_OK);
    assert(result.detail == expected);
}
int main(void) {
    u64 state[512] = {0};
    struct pb_host_api host = {.abi_version=PB_ABI_VER, .app_state=state};
    check(&host, 0);
    host.service_query = query;
    check(&host, 1);
    present = 1;
    menu.version = 0;
    check(&host, 1);
    menu.version = PB_MENU_HUB_VERSION;
    menu.unregister_text_client = 0;
    check(&host, 1);
    menu.unregister_text_client = detach;
    policy = PB_LOOK_NAMES_OFF;
    check(&host, 3);
    policy = PB_LOOK_NAMES_ON;
    check(&host, 19);
    present = 0;
    policy = 0;
    check(&host, 1);
    assert(pb_app_entry(&host, PB_OP_STOP, 0, 0) == PB_OK);
    return 0;
}
