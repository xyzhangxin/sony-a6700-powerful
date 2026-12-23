#ifndef PB_MENU_PANEL_A6700_RESULT_H
#define PB_MENU_PANEL_A6700_RESULT_H

/* The firmware's widget-only scene host takes its own layer and pool. The
 * stock descriptor entries keep their art, typography and positions. No
 * version presenter, controller or screen navigator is created here. */
#define PB_RESULT_HOST_BYTES  0xB91000u
#define PB_RESULT_BODY_TABLE  0x50C18B0u
#define PB_RESULT_WIDGET_SIZE 0x60u

#define PB_STOCK_MAX_WIDGETS 17u

typedef struct pb_stock_widget {
    u32 table;
    u32 index;
    u32 type;
} pb_stock_widget;

static struct {
    void *host;
    u32 screen;
    char lines[3][128];
#if PB_NATIVE_FULL_LIST
    char title[96];
    char list_labels[PB_MANAGEMENT_ROWS][96];
#else
    char list_labels[2][96];
#endif
    char page[16];
} g_pb_scene;
static void *g_pb_switch_host;
static const char *g_pb_switch_labels[2];
static char g_pb_switch_title[96];

#define PB_STOCK_METHOD(rva, signature) ((signature)(g_req.app_bias + (rva)))

static int pb_lcd_stock_methods_match(void) {
    static const struct { u32 rva, words[4]; } methods[] = {
        {0x195ac54u, {0xa9bb7bfdu, 0x910003fdu, 0xa90153f3u, 0xaa0003f3u}},
        {0x19453d4u, {0xa9b27bfdu, 0x910003fdu, 0xa9046bf9u, 0xaa0003fau}},
        {0x195b214u, {0xa9b97bfdu, 0x910003fdu, 0xa90153f3u, 0xaa0003f3u}},
        {0x1945208u, {0xa9bd7bfdu, 0xd28bba01u, 0x910003fdu, 0xa9025bf5u}},
        {0x19a78e8u, {0xa9be7bfdu, 0x910003fdu, 0x3947f001u, 0xf9000bf3u}},
        {PB_TEXT_ORIG_RVA, {0xa9be7bfdu, 0xf0015be2u, 0x910003fdu, 0x910083a3u}},
    };
    for (u32 i = 0; i < sizeof(methods) / sizeof(methods[0]); ++i) {
        u32 words[4];
        if (pb_mem_read_safe(g_req.app_bias + methods[i].rva, words, sizeof(words)) != 0 ||
            !pb_memeq((const u8 *)words, (const u8 *)methods[i].words, sizeof(words))) return 0;
    }
    return 1;
}

static void pb_lcd_destroy_stock_host(void *host) {
    PB_STOCK_METHOD(0x1945208, void (*)(void *))(host);
    (void)pb_sc(SYS_MUNMAP, (long)host, PB_RESULT_HOST_BYTES, 0, 0, 0, 0);
}

static void pb_lcd_retire_switch(void) {
    if (!g_pb_switch_host) return;
    memset(g_pb_switch_labels, 0, sizeof(g_pb_switch_labels));
    memset(g_pb_switch_title, 0, sizeof(g_pb_switch_title));
    pb_lcd_destroy_stock_host(g_pb_switch_host);
    g_pb_switch_host = 0;
}

static void pb_lcd_retire_scene(void) {
    if (!g_pb_scene.host) return;
    PB_LCD_METHOD(0x19125c, void (*)(void *,int))(g_pb_lcd.layer, 0);
    pb_lcd_retire_switch();
    pb_lcd_destroy_stock_host(g_pb_scene.host);
    memset(&g_pb_scene, 0, sizeof(g_pb_scene));
}

static void *pb_lcd_create_stock_host(u32 screen, const pb_stock_widget *widgets, u32 count) {
    if (count > PB_STOCK_MAX_WIDGETS || !pb_lcd_stock_methods_match()) return 0;

    _Alignas(8) u8 descriptors[PB_STOCK_MAX_WIDGETS][PB_RESULT_WIDGET_SIZE];
    for (u32 i = 0; i < count; ++i) {
        u64 type;
        u32 index;
        u64 address = g_req.app_bias + widgets[i].table + widgets[i].index * PB_RESULT_WIDGET_SIZE;
        if (pb_mem_read_safe(address, descriptors[i], PB_RESULT_WIDGET_SIZE) != 0) return 0;
        memcpy(&type, descriptors[i], sizeof(type));
        memcpy(&index, descriptors[i] + 8u, sizeof(index));
        if (type != g_req.app_bias + widgets[i].type || index != widgets[i].index) return 0;
    }
    long space = pb_sc(SYS_MMAP, 0, PB_RESULT_HOST_BYTES, 3, 0x22, -1, 0);
    if (space < 0) return 0;
    void *host = (void *)space;
    void *layer = g_pb_lcd.layer;
    PB_STOCK_METHOD(0x195ac54, void (*)(void *,u32,u32,void *,void *,void *,void *))(
        host, 0, g_pb_lcd.layer_id, layer, layer, layer, layer);
    PB_STOCK_METHOD(0x19453d4, void (*)(void *,u32,const void *,u64))(
        host, screen, descriptors, count);
    return host;
}

static int pb_lcd_open_scene(u32 screen, const pb_stock_widget *widgets, u32 count) {
    if (g_pb_scene.host && g_pb_scene.screen == screen) return 1;
    pb_lcd_retire_scene();
    g_pb_scene.host = pb_lcd_create_stock_host(screen, widgets, count);
    if (!g_pb_scene.host) return 0;
    g_pb_scene.screen = screen;
    return 1;
}

static int pb_lcd_host_contains(const void *host, const void *address, u32 size) {
    return address && (u64)address >= (u64)host &&
           (u64)address - (u64)host <= PB_RESULT_HOST_BYTES - size;
}

static int pb_lcd_scene_contains(const void *address, u32 size) {
    return pb_lcd_host_contains(g_pb_scene.host, address, size);
}

static u8 *pb_lcd_host_model(void *host, u32 slot, u32 bytes) {
    void *model = 0;
    memcpy(&model, (u8 *)host + 0x20u + 0x18u * slot, sizeof(model));
    return pb_lcd_host_contains(host, model, bytes) ? model : 0;
}

static u8 *pb_lcd_widget_model(u32 slot, u32 bytes) {
    return pb_lcd_host_model(g_pb_scene.host, slot, bytes);
}

static const char *pb_lcd_switch_text(const void *format) {
    if (!g_pb_switch_host) return 0;
    u8 *list = pb_lcd_host_model(g_pb_switch_host, 4u, 0xd960u);
    if (!list) return 0;
    for (u32 i = 0; i < 2u; ++i) {
        if (format == list + 0x3b4u + i * 0x2d4u) return g_pb_switch_labels[i];
    }
    return 0;
}

static int pb_lcd_widget_text(u32 slot, const char *text) {
    u8 *model = pb_lcd_widget_model(slot, 0x40u);
    if (!model) return 0;
    memcpy(model + 0x38u, &text, sizeof(text));
    return 1;
}

static void pb_lcd_activate_scene(void) {
    PB_STOCK_METHOD(0x195b214, void (*)(void *,int))(g_pb_scene.host, 1);
}

static void pb_lcd_result_line(char *text, u32 capacity, const pb_panel_row *row) {
    struct pb_buf out;
    jb_init(&out, text, capacity);
    jb_str(&out, row->label);
    if (row->value) {
        jb_str(&out, "  ");
        jb_str(&out, row->value);
    }
}

static int pb_lcd_render_result(const pb_menu_panel *panel) {
    static const pb_stock_widget widgets[] = {
        {PB_RESULT_BODY_TABLE, 0u, 0x8344360u},  /* No15_Background */
        {PB_RESULT_BODY_TABLE, 1u, 0x8344370u},  /* No14_HeaderArea */
        {PB_RESULT_BODY_TABLE, 2u, 0x8344370u},  /* No12_FooterGuideArea */
        {PB_RESULT_BODY_TABLE, 3u, 0x8343b90u},  /* No1_Title */
        {PB_RESULT_BODY_TABLE, 6u, 0x8343b90u},  /* No4_updateversioninformation */
        {PB_RESULT_BODY_TABLE, 7u, 0x8343b90u},  /* No2_bodyinformation */
        {PB_RESULT_BODY_TABLE, 10u, 0x8343db0u}, /* No11_BackgroundforOKbutton */
        {PB_RESULT_BODY_TABLE, 11u, 0x8343b90u}, /* No3_versionbody */
        {PB_RESULT_BODY_TABLE, 12u, 0x8343b90u}, /* No7_OKbutton */
    };
    if (panel->count < 2u || !pb_lcd_open_scene(0x1c7u, widgets, sizeof(widgets) / sizeof(widgets[0])))
        return 0;

    pb_lcd_result_line(g_pb_scene.lines[0], sizeof(g_pb_scene.lines[0]), &panel->rows[0]);
    pb_lcd_result_line(g_pb_scene.lines[1], sizeof(g_pb_scene.lines[1]), &panel->rows[1]);
    g_pb_scene.lines[2][0] = 0;
    if (panel->count > 2u)
        pb_lcd_result_line(g_pb_scene.lines[2], sizeof(g_pb_scene.lines[2]), &panel->rows[2]);

    u8 *ok = pb_lcd_widget_model(6u, 0x40u);
    u8 *ok_text = pb_lcd_widget_model(8u, 0x40u);
    if (!ok || !ok_text || !pb_lcd_widget_text(3u, panel->title) ||
        !pb_lcd_widget_text(4u, g_pb_scene.lines[2]) || !pb_lcd_widget_text(5u, g_pb_scene.lines[0]) ||
        !pb_lcd_widget_text(7u, g_pb_scene.lines[1])) return 0;
    /* The stock focus writer for tp_button_01 sets this byte. */
    ok[0x2cu] = ok_text[0x2cu] = panel->kind != PB_PANEL_PROGRESS;
    ok[0x3cu] = ok[0x2cu];
    pb_lcd_activate_scene();
    return 1;
}

#include "pb_menu_panel_a6700_connection.h"

static int pb_lcd_render_stock(const pb_panel_adapter *adapter, const pb_menu_panel *panel) {
    if (adapter->begin != pb_lcd_begin) return 0;
    int drawn = 0;
    switch (panel->kind) {
    case PB_PANEL_RESULT:
    case PB_PANEL_PROGRESS: drawn = pb_lcd_render_result(panel); break;
    case PB_PANEL_CONNECTION: drawn = pb_lcd_render_settings_list(panel); break;
#if PB_ADVANCED_FULL_LIST
    case PB_PANEL_ADVANCED:
#endif
    case PB_PANEL_MANAGEMENT:
        drawn = pb_lcd_render_management(panel) && pb_lcd_render_switch(panel->options);
        break;
#if !PB_ADVANCED_FULL_LIST
    case PB_PANEL_ADVANCED:
        drawn = pb_lcd_render_settings_list(panel) && pb_lcd_render_switch(panel->options);
        break;
#endif
    case PB_PANEL_INFO: drawn = pb_lcd_render_connection_info(panel); break;
    case PB_PANEL_PIN: drawn = pb_lcd_render_connection_pin(panel); break;
    default: break;
    }
    if (!drawn) pb_lcd_retire_scene();
    return drawn;
}

#undef PB_STOCK_METHOD
#endif
