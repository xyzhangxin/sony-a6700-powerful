#ifndef PB_MENU_HUB_H
#define PB_MENU_HUB_H
/* v2 retains v1's ABI and clears client strings from recycled stock widgets. */
#define PB_MENU_HUB_VERSION 2u
struct pb_menu_hub_service {
    unsigned int version, reserved;
    long (*register_text_client)(unsigned int row_id, unsigned int title_res, unsigned int value_res,
        const char *(*radio_text)(unsigned int, void *),
        const char *(*main_text)(unsigned int, unsigned int, void *), void *ctx);
    long (*unregister_text_client)(unsigned int row_id);
};
#endif
