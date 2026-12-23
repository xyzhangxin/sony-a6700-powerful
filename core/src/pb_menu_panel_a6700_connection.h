#ifndef PB_MENU_PANEL_A6700_CONNECTION_H
#define PB_MENU_PANEL_A6700_CONNECTION_H

#define PB_STOCK_REMOTE_TABLE 0x50990b0u
#define PB_STOCK_VERSION_LIST_TABLE 0x50c13d0u
#define PB_STOCK_MENU_LIST_TABLE 0x508c270u
#define PB_STOCK_MENU_LIST_SCREEN 0x114eu
#define PB_STOCK_RADIO_TABLE  0x508c750u
#define PB_STOCK_PIN_TABLE    0x50c73d0u

static void pb_lcd_stock_word(u8 *field, u32 value) {
    memcpy(field, &value, sizeof(value));
}

/* The composite menu's header and rows own their text widgets. Feed those
 * widgets after stock layout has set their color, font and clipping. */
static int pb_lcd_stock_child_text(u8 *widget, const char *text) {
    if (!pb_lcd_scene_contains(widget, 0x210u)) return 0;
    u64 vtable, draw;
    memcpy(&vtable, widget, sizeof(vtable));
    if (pb_mem_read_safe(vtable + 0x150u, &draw, sizeof(draw)) != 0 ||
        draw != g_req.app_bias + 0x19a78e8u) return 0;
    memcpy(widget + 0x208u, &text, sizeof(text));
    PB_STOCK_METHOD(0x19a78e8, void (*)(void *))(widget);
    return 1;
}

static int pb_lcd_stock_list_text_sized(const char *title, const pb_panel_row *rows,
                                        u32 count, u32 focus, u32 page_size, const char *page) {
    u8 *list = pb_lcd_widget_model(1u, 0x17aa0u);
    u8 *header = pb_lcd_widget_model(5u, 0x6e0u);
    u8 *footer = pb_lcd_widget_model(6u, 0x34u);
    if (!list || !header || !footer || count > PB_MANAGEMENT_ROWS ||
        !pb_lcd_widget_text(7u, page)) return 0;

    /* Use the regular stock row style and leave the notification dots off. */
    list[0x2cu] = count != 0;
    for (u32 i = 0; i < count; ++i) {
        pb_lcd_stock_word(list + 0x30u + i * 4u, 0x02008dbfu);
        pb_lcd_stock_word(list + 0x80u + i * 4u, 0x02008dbfu);
        list[0x3960u + i] = 0;
        list[0x3974u + i] = 0;
    }
    pb_lcd_stock_word(list + 0x398cu, focus);
    pb_lcd_stock_word(list + 0x3990u, count);
    pb_lcd_stock_word(list + 0x3994u, page_size);
    pb_lcd_stock_word(header + 0x30u, 0x02008dbfu);
    pb_lcd_stock_word(footer + 0x30u, 6u);
    pb_lcd_activate_scene();
    if (!pb_lcd_stock_child_text(header + 0x328u, title)) return 0;

    for (u32 i = 0; i < count; ++i) {
        u8 *row;
        memcpy(&row, list + 0x17940u + 8u * i, sizeof(row));
        if (!pb_lcd_scene_contains(row, 0x2470u) ||
            !pb_lcd_stock_child_text(row + 0xa88u, rows[i].label) ||
            !pb_lcd_stock_child_text(row + 0x14a0u, rows[i].value ? rows[i].value : "")) return 0;
    }
    return 1;
}

static int pb_lcd_stock_list_text(const char *title, const pb_panel_row *rows,
                                  u32 count, u32 focus, const char *page) {
    return pb_lcd_stock_list_text_sized(title, rows, count, focus, count, page);
}

static int pb_lcd_render_settings_list(const pb_menu_panel *panel) {
    static const pb_stock_widget widgets[] = {
        {PB_STOCK_REMOTE_TABLE, 0u, 0x8344370u},  /* Background */
        {PB_STOCK_REMOTE_TABLE, 1u, 0x83442d0u},  /* Listfunctionanditem */
        {PB_STOCK_REMOTE_TABLE, 6u, 0x8344360u},  /* FooterBackground */
        {PB_STOCK_REMOTE_TABLE, 7u, 0x8344360u},  /* HeaderBackground */
        {PB_STOCK_REMOTE_TABLE, 9u, 0x8344360u},  /* Backgroundforarrow */
        {PB_STOCK_REMOTE_TABLE, 11u, 0x8343cd0u}, /* Menuheader */
        {PB_STOCK_REMOTE_TABLE, 12u, 0x8343d30u}, /* Footerguide */
        {PB_STOCK_REMOTE_TABLE, 15u, 0x8343b90u}, /* PageNo */
        {PB_STOCK_REMOTE_TABLE, 17u, 0x8344370u}, /* Arrowtoitemscreen */
        {PB_STOCK_REMOTE_TABLE, 2u, 0x8343b90u},  /* Bottom description */
    };
    if (!panel->count || panel->count > 3u || panel->focus >= panel->count ||
        !pb_lcd_open_scene(0x295u, widgets, sizeof(widgets) / sizeof(widgets[0])) ||
        !pb_lcd_widget_text(9u, panel->notice ? panel->notice : "")) return 0;
    pb_strcopy(g_pb_scene.list_labels[0], panel->title ? panel->title : "", sizeof(g_pb_scene.list_labels[0]));
    return pb_lcd_stock_list_text(g_pb_scene.list_labels[0], panel->rows, panel->count, panel->focus, "1/1");
}

static int pb_lcd_open_version_list(int footer_visible) {
    static const pb_stock_widget widgets[] = {
        {PB_STOCK_VERSION_LIST_TABLE, 0u, 0x8344370u},  /* Background */
        {PB_STOCK_VERSION_LIST_TABLE, 1u, 0x83442d0u},  /* Listfunctionanditem */
        {PB_STOCK_VERSION_LIST_TABLE, 2u, 0x8344360u},  /* FooterBackground */
        {PB_STOCK_VERSION_LIST_TABLE, 3u, 0x8344360u},  /* HeaderBackground */
        {PB_STOCK_VERSION_LIST_TABLE, 6u, 0x8343dc0u},  /* Backgroundforarrowtouch */
        {PB_STOCK_VERSION_LIST_TABLE, 7u, 0x8343cd0u},  /* Menuheader */
        {PB_STOCK_VERSION_LIST_TABLE, 8u, 0x8343d30u},  /* Footerguide */
        {PB_STOCK_VERSION_LIST_TABLE, 9u, 0x8343b90u},  /* PageNo */
        {PB_STOCK_VERSION_LIST_TABLE, 11u, 0x8344370u}, /* Arrowtoitemscreen */
        {PB_STOCK_VERSION_LIST_TABLE, 5u, 0x8343b90u},  /* BodyVersionNumber */
        {PB_STOCK_VERSION_LIST_TABLE, 4u, 0x8343b90u},  /* LensVersionNumber */
        {PB_STOCK_VERSION_LIST_TABLE, 10u, 0x8344370u}, /* Separator */
    };
    if (!pb_lcd_open_scene(0x1c6u, widgets, sizeof(widgets) / sizeof(widgets[0]))) return 0;
    u8 *separator = pb_lcd_widget_model(11u, 0x2du);
    if (!separator) return 0;
    separator[0x2cu] = footer_visible;
    return 1;
}

#if PB_NATIVE_FULL_LIST
static int pb_lcd_open_management_list(int show_up, int show_down) {
    /* Stock A6700 2.00 full-height submenu list (scr7001_1004, 585x378 list
     * widget with native header, PageNo, footer, back arrow and page arrows). */
    static const pb_stock_widget widgets[] = {
        {PB_STOCK_MENU_LIST_TABLE, 0u, 0x8344370u},  /* Background */
        {PB_STOCK_MENU_LIST_TABLE, 11u, 0x83442d0u}, /* Listfunctionanditem (55,46,585x378) */
        {PB_STOCK_MENU_LIST_TABLE, 1u, 0x8344360u},  /* FooterBackground */
        {PB_STOCK_MENU_LIST_TABLE, 2u, 0x8344360u},  /* HeaderBackground */
        {PB_STOCK_MENU_LIST_TABLE, 3u, 0x8344360u},  /* Backgroundforarrow */
        {PB_STOCK_MENU_LIST_TABLE, 6u, 0x8343cd0u},  /* Menuheader */
        {PB_STOCK_MENU_LIST_TABLE, 5u, 0x8343d30u},  /* Footer */
        {PB_STOCK_MENU_LIST_TABLE, 7u, 0x8343b90u},  /* PageNo */
        {PB_STOCK_MENU_LIST_TABLE, 4u, 0x8343dc0u},  /* Backgroundforarrowtouch */
        {PB_STOCK_MENU_LIST_TABLE, 8u, 0x8344370u},  /* Arrowtoitemscreen (<) */
        {PB_STOCK_MENU_LIST_TABLE, 9u, 0x8344370u},  /* Lowerarrowforpage (down) */
        {PB_STOCK_MENU_LIST_TABLE, 10u, 0x8344370u}, /* Upperarrowforpage (up) */
    };
    if (!pb_lcd_open_scene(PB_STOCK_MENU_LIST_SCREEN, widgets,
                           sizeof(widgets) / sizeof(widgets[0]))) return 0;
    u8 *lower = pb_lcd_widget_model(10u, 0x2du);
    u8 *upper = pb_lcd_widget_model(11u, 0x2du);
    if (!lower || !upper) return 0;
    lower[0x2cu] = show_down != 0;
    upper[0x2cu] = show_up != 0;
    return 1;
}

static int pb_lcd_render_management(const pb_menu_panel *panel) {
    if (!panel->count) {
        if (!pb_lcd_open_management_list(0, 0)) return 0;
        pb_strcopy(g_pb_scene.title, panel->title ? panel->title : "", sizeof(g_pb_scene.title));
        const char *empty_text = panel->notice ? panel->notice : "暂无已安装功能";
        pb_strcopy(g_pb_scene.list_labels[0], empty_text, sizeof(g_pb_scene.list_labels[0]));
        pb_panel_row empty_row = {.label = g_pb_scene.list_labels[0], .value = ""};
        return pb_lcd_stock_list_text_sized(g_pb_scene.title, &empty_row, 1u,
                                            0xffffffffu, PB_MANAGEMENT_ROWS, "");
    }
    if (panel->focus >= panel->count) return 0;
    const u32 page = panel->focus / PB_MANAGEMENT_ROWS;
    const u32 first = page * PB_MANAGEMENT_ROWS;
    const u32 pages = (panel->count + PB_MANAGEMENT_ROWS - 1u) / PB_MANAGEMENT_ROWS;
    const u32 count = panel->count - first > PB_MANAGEMENT_ROWS
                    ? PB_MANAGEMENT_ROWS : (panel->count - first);
    if (!pb_lcd_open_management_list(pages > 1u && page > 0u,
                                     pages > 1u && page + 1u < pages)) return 0;
    pb_strcopy(g_pb_scene.title, panel->title ? panel->title : "", sizeof(g_pb_scene.title));
    pb_panel_row rows[PB_MANAGEMENT_ROWS];
    for (u32 i = 0; i < count; ++i) {
        rows[i] = panel->rows[first + i];
        pb_strcopy(g_pb_scene.list_labels[i], rows[i].label ? rows[i].label : "",
                   sizeof(g_pb_scene.list_labels[i]));
        rows[i].label = g_pb_scene.list_labels[i];
    }
    struct pb_buf page_buf;
    jb_init(&page_buf, g_pb_scene.page, sizeof(g_pb_scene.page));
    jb_u64(&page_buf, page + 1u);
    jb_str(&page_buf, "/");
    jb_u64(&page_buf, pages);
    return pb_lcd_stock_list_text_sized(g_pb_scene.title, rows, count,
                                        panel->focus - first, PB_MANAGEMENT_ROWS,
                                        g_pb_scene.page);
}
#else
static int pb_lcd_render_management(const pb_menu_panel *panel) {
    if (!pb_lcd_open_version_list(panel->notice != 0) ||
        !pb_lcd_widget_text(9u, panel->notice ? panel->notice : "") || !pb_lcd_widget_text(10u, "")) return 0;
    if (!panel->count) return pb_lcd_stock_list_text(panel->title, 0, 0, 0, "");
    if (panel->focus >= panel->count) return 0;
    /* The Version layout has two stock row widgets. Page the PB list through
     * those same widgets and keep widget text alive until the scene retires. */
    const u32 first = panel->focus & ~1u;
    const u32 count = panel->count - first > 1u ? 2u : 1u;
    pb_panel_row rows[2];
    for (u32 i = 0; i < count; ++i) {
        rows[i] = panel->rows[first + i];
        pb_strcopy(g_pb_scene.list_labels[i], rows[i].label, sizeof(g_pb_scene.list_labels[i]));
        rows[i].label = g_pb_scene.list_labels[i];
    }
    struct pb_buf page;
    jb_init(&page, g_pb_scene.page, sizeof(g_pb_scene.page));
    jb_u64(&page, first / 2u + 1u);
    jb_str(&page, "/");
    jb_u64(&page, (panel->count + 1u) / 2u);
    return pb_lcd_stock_list_text(panel->title, rows, count, panel->focus - first, g_pb_scene.page);
}
#endif

static int pb_lcd_render_connection_info(const pb_menu_panel *panel) {
    if (panel->count != 3u || !pb_lcd_open_version_list(1)) return 0;

    /* The stock version lines are read-only and separate from the PIN action. */
    for (u32 i = 0; i < 2u; ++i) {
        pb_lcd_result_line(g_pb_scene.lines[i], sizeof(g_pb_scene.lines[i]), &panel->rows[i]);
        if (!pb_lcd_widget_text(9u + i, g_pb_scene.lines[i])) return 0;
    }
    pb_panel_row pin = panel->rows[2];
    pin.value = panel->notice;
    return pb_lcd_stock_list_text(panel->title, &pin, 1u, 0u, "1/1");
}

static int pb_lcd_render_switch(const pb_menu_panel *options) {
    static const pb_stock_widget widgets[] = {
        {PB_STOCK_RADIO_TABLE, 0u, 0x8343cc0u}, /* Background to block touch */
        {PB_STOCK_RADIO_TABLE, 1u, 0x8344360u}, /* Background */
        {PB_STOCK_RADIO_TABLE, 2u, 0x8344370u}, /* Dialog base */
        {PB_STOCK_RADIO_TABLE, 3u, 0x8344370u}, /* Scroll bar background */
        {PB_STOCK_RADIO_TABLE, 4u, 0x83441e0u}, /* Setting list */
        {PB_STOCK_RADIO_TABLE, 5u, 0x8343b90u}, /* Title */
        {PB_STOCK_RADIO_TABLE, 6u, 0x8343dc0u}, /* Back arrow background */
        {PB_STOCK_RADIO_TABLE, 7u, 0x8343d30u}, /* Footer guide */
        {PB_STOCK_RADIO_TABLE, 8u, 0x8344370u}, /* Back arrow */
    };
    if (!options) {
        pb_lcd_retire_switch();
        return 1;
    }
    if (options->count != 2u || options->focus >= 2u) return 0;
    if (!g_pb_switch_host) {
        g_pb_switch_host = pb_lcd_create_stock_host(0x2a7u, widgets,
                                                     sizeof(widgets) / sizeof(widgets[0]));
        if (!g_pb_switch_host) return 0;
    }
    u8 *scrollbar = pb_lcd_host_model(g_pb_switch_host, 3u, 0x2du);
    u8 *list = pb_lcd_host_model(g_pb_switch_host, 4u, 0xd960u);
    u8 *title = pb_lcd_host_model(g_pb_switch_host, 5u, 0x40u);
    u8 *footer = pb_lcd_host_model(g_pb_switch_host, 7u, 0x34u);
    if (!scrollbar || !list || !title || !footer) return 0;
    scrollbar[0x2cu] = 0;
    pb_strcopy(g_pb_switch_title, options->title ? options->title : "", sizeof(g_pb_switch_title));
    const char *sw_title = g_pb_switch_title;
    memcpy(title + 0x38u, &sw_title, sizeof(sw_title));
    pb_lcd_stock_word(footer + 0x30u, 6u);

    /* Stock SettingList model as populated by the A6700 2.00 radio presenter.
     * The Bluetooth leaves are used only as sources of localized On/Off text. */
    for (u32 i = 0; i < 2u; ++i) {
        const char *lbl = options->rows[i].label;
        int use_stock_onoff = (options->kind != PB_PANEL_CONFIRM) && lbl &&
                              (pb_streq(lbl, "开", 4u) || pb_streq(lbl, "关", 4u));
        g_pb_switch_labels[i] = use_stock_onoff ? 0 : lbl;
        u32 label = PB_STOCK_METHOD(PB_TEXT_ORIG_RVA, u32 (*)(u32, void *))(
            0x986u + i, list + 0x3b4u + i * 0x2d4u);
        pb_lcd_stock_word(list + 0x15cu + i * 4u, label);
        pb_lcd_stock_word(list + 0x288u + i * 4u, 0xffffffffu);
        pb_lcd_stock_word(list + 0xd7d0u + i * 4u, 9u + i);
        list[0xd908u + i] = 0;
    }
    pb_lcd_stock_word(list + 0xd8fcu, 9u + options->focus);
    pb_lcd_stock_word(list + 0xd900u, 2u);
    pb_lcd_stock_word(list + 0xd904u, 0u);
    pb_lcd_stock_word(list + 0xd954u, 0x0207a02au);
    list[0xd958u] = 0;
    u32 active = options->rows[0].selected ? 9u : options->rows[1].selected ? 10u : 0xffffffffu;
    pb_lcd_stock_word(list + 0xd95cu, active);
    PB_STOCK_METHOD(0x195b214, void (*)(void *,int))(g_pb_switch_host, 1);
    return 1;
}

static int pb_lcd_render_connection_pin(const pb_menu_panel *panel) {
    static const pb_stock_widget widgets[] = {
        {PB_STOCK_PIN_TABLE, 0u, 0x8344360u}, /* Background */
        {PB_STOCK_PIN_TABLE, 1u, 0x8343b90u}, /* Messagestring */
        {PB_STOCK_PIN_TABLE, 2u, 0x8344370u}, /* Header background */
        {PB_STOCK_PIN_TABLE, 4u, 0x8343b90u}, /* Title */
        {PB_STOCK_PIN_TABLE, 5u, 0x8344370u}, /* PIN value background */
        {PB_STOCK_PIN_TABLE, 6u, 0x8343b90u}, /* Pincodevalue */
        {PB_STOCK_PIN_TABLE, 7u, 0x8343db0u}, /* Buttonbackground */
        {PB_STOCK_PIN_TABLE, 8u, 0x8343b90u}, /* Buttonstring */
        {PB_STOCK_PIN_TABLE, 9u, 0x8343b90u}, /* Pincodestring */
    };
    if (!pb_lcd_open_scene(0x175u, widgets, sizeof(widgets) / sizeof(widgets[0]))) return 0;
    struct pb_buf digits;
    jb_init(&digits, g_pb_scene.lines[0], sizeof(g_pb_scene.lines[0]));
    for (u32 i = 0; i < sizeof(panel->digits); ++i) {
        if (i == panel->focus) jb_str(&digits, "[");
        jb_raw(&digits, &panel->digits[i], 1u);
        if (i == panel->focus) jb_str(&digits, "]");
        if (i + 1u < sizeof(panel->digits)) jb_str(&digits, "  ");
    }
    const char *guide = panel->notice ? panel->notice : "上下改数字，左右移位\nMENU 取消";
    u8 *ok = pb_lcd_widget_model(6u, 0x40u);
    if (!ok || !pb_lcd_widget_text(1u, guide) || !pb_lcd_widget_text(3u, panel->title) ||
        !pb_lcd_widget_text(5u, g_pb_scene.lines[0]) || !pb_lcd_widget_text(7u, "确定") ||
        !pb_lcd_widget_text(8u, "PIN")) return 0;
    ok[0x3cu] = 1u;
    pb_lcd_activate_scene();
    return 1;
}

#undef PB_STOCK_REMOTE_TABLE
#undef PB_STOCK_VERSION_LIST_TABLE
#undef PB_STOCK_MENU_LIST_TABLE
#undef PB_STOCK_MENU_LIST_SCREEN
#undef PB_STOCK_RADIO_TABLE
#undef PB_STOCK_PIN_TABLE
#endif
