#ifndef PB_MENU_PANEL_H
#define PB_MENU_PANEL_H

/* PowerBox owns these full-screen pages on a 640 × 480 logical surface.
 * A panel adapter scales the coordinates and clips text to each box. */
enum pb_panel_kind {
    PB_PANEL_LIST, PB_PANEL_INFO, PB_PANEL_PIN, PB_PANEL_RESULT, PB_PANEL_OPTIONS,
    PB_PANEL_CONNECTION, PB_PANEL_ADVANCED, PB_PANEL_CONFIRM, PB_PANEL_PROGRESS,
    PB_PANEL_MANAGEMENT
};
enum pb_panel_align { PB_PANEL_LEFT, PB_PANEL_CENTER, PB_PANEL_RIGHT };

typedef struct pb_panel_paint {
    void *context;
    void (*fill)(void *, int, int, int, int, u32);
    void (*text)(void *, int, int, int, int, u32, enum pb_panel_align, const char *);
} pb_panel_paint;

typedef struct pb_panel_row {
    const char *label;
    const char *value;
    u8 action;
    u8 more;
    u8 selected;
} pb_panel_row;

#define PB_PANEL_VISIBLE_ROWS 5u
/* scr7001_1004 has a 585 x 378 list. Preserve the page geometry of
 * earlier cores, including the two-row version widget in 1.0.8. */
#if PB_CORE_VERSION_CODE >= 10100ULL
#define PB_MANAGEMENT_ROWS 7u
#define PB_ADVANCED_FULL_LIST 1
#else
#define PB_MANAGEMENT_ROWS 6u
#define PB_ADVANCED_FULL_LIST 0
#endif
#if defined(PB_CORE_VERSION_CODE) && PB_CORE_VERSION_CODE > 10008ULL
#define PB_NATIVE_FULL_LIST 1
#else
#define PB_NATIVE_FULL_LIST 0
#endif

typedef struct pb_menu_panel {
    enum pb_panel_kind kind;
    const char *title;
    const char *notice;
    const pb_panel_row *rows;
    const struct pb_menu_panel *options;
    u32 count;
    u32 focus;
    char digits[4];
} pb_menu_panel;

#define PB_PANEL_BG     0x101418u
#define PB_PANEL_ROW    0x1E242Au
#define PB_PANEL_LINE   0x343C43u
#define PB_PANEL_ACCENT 0xCE4C17u
#define PB_PANEL_TEXT   0xF4F4F4u
#define PB_PANEL_MUTED  0xBBC4CDu

static inline void pb_panel_fill(const pb_panel_paint *p, int x, int y, int w, int h, u32 color) {
    p->fill(p->context, x, y, w, h, color);
}

static inline void pb_panel_text(const pb_panel_paint *p, int x, int y, int w, int size,
                                 u32 color, enum pb_panel_align align, const char *text) {
    if (text && *text) p->text(p->context, x, y, w, size, color, align, text);
}

static inline void pb_panel_render_options(const pb_menu_panel *panel, const pb_panel_paint *p) {
    pb_panel_fill(p, 64, 92, 512, 294, PB_PANEL_LINE);
    pb_panel_fill(p, 65, 93, 510, 292, PB_PANEL_ROW);
    pb_panel_text(p, 84, 110, 474, 30, PB_PANEL_TEXT, PB_PANEL_LEFT, panel->title);
    for (u32 i = 0; i < panel->count; ++i) {
        int y = 160 + (int)i * 55;
        const pb_panel_row *row = &panel->rows[i];
        if (i == panel->focus) pb_panel_fill(p, 80, y, 480, 50, PB_PANEL_ACCENT);
        if (panel->kind != PB_PANEL_CONFIRM) {
            pb_panel_fill(p, 98, y + 13, 20, 20, PB_PANEL_TEXT);
            pb_panel_fill(p, 101, y + 16, 14, 14, PB_PANEL_ROW);
            if (row->selected) pb_panel_fill(p, 104, y + 19, 8, 8, PB_PANEL_TEXT);
        }
        pb_panel_text(p, 134, y + 8, 410, 27, PB_PANEL_TEXT, PB_PANEL_LEFT, row->label);
    }
    pb_panel_text(p, 84, 341, 468, 20, PB_PANEL_MUTED, PB_PANEL_RIGHT, "确认选择  /  MENU 返回");
}

static inline void pb_panel_render(const pb_menu_panel *panel, const pb_panel_paint *p) {
    pb_panel_fill(p, 0, 0, 640, 480, PB_PANEL_BG);
    pb_panel_text(p, 24, 14, 592, 20, PB_PANEL_MUTED, PB_PANEL_LEFT, "PowerBox");
    pb_panel_text(p, 24, 38, 592, 32, PB_PANEL_TEXT, PB_PANEL_LEFT,
                  panel->kind == PB_PANEL_OPTIONS ? "连接管理" : panel->title);
    pb_panel_fill(p, 24, 83, 592, 1, PB_PANEL_LINE);

    if (panel->kind == PB_PANEL_OPTIONS) {
        pb_panel_render_options(panel, p);
    } else if (panel->kind == PB_PANEL_PIN) {
        for (u32 i = 0; i < 4u; ++i) {
            int x = 134 + (int)i * 96;
            u32 active = i == panel->focus;
            char digit[2] = {panel->digits[i], 0};
            pb_panel_fill(p, x, 160, 84, 84, active ? PB_PANEL_ACCENT : PB_PANEL_ROW);
            pb_panel_text(p, x, 174, 84, 48, PB_PANEL_TEXT, PB_PANEL_CENTER, digit);
        }
        pb_panel_text(p, 24, 272, 592, 23, PB_PANEL_MUTED, PB_PANEL_CENTER, "上下改数字 · 左右移动");
        pb_panel_text(p, 24, 386, 592, 22, PB_PANEL_TEXT, PB_PANEL_CENTER, "确认保存  /  MENU 取消");
    } else {
        const u32 first = (panel->kind == PB_PANEL_LIST || panel->kind == PB_PANEL_MANAGEMENT) &&
                          panel->focus >= PB_PANEL_VISIBLE_ROWS
                        ? panel->focus - PB_PANEL_VISIBLE_ROWS + 1u : 0u;
        for (u32 i = first; i < panel->count && i - first < PB_PANEL_VISIBLE_ROWS; ++i) {
            const pb_panel_row *row = &panel->rows[i];
            int y = 104 + (int)(i - first) * 54;
            int focused = panel->kind != PB_PANEL_RESULT &&
                          panel->kind != PB_PANEL_PROGRESS && i == panel->focus;
            int active = focused && row->action;
            if (panel->kind != PB_PANEL_RESULT && panel->kind != PB_PANEL_PROGRESS)
                pb_panel_fill(p, 24, y, 592, 49, active ? PB_PANEL_ACCENT :
                              focused ? PB_PANEL_LINE : PB_PANEL_ROW);
            int label_width = row->value ? 268 : 546;
            int value_width = row->more ? 226 : 272;
            pb_panel_text(p, 38, y + 8, label_width, 26, PB_PANEL_TEXT, PB_PANEL_LEFT, row->label);
            pb_panel_text(p, 328, y + 10, value_width, 24, active ? PB_PANEL_TEXT : PB_PANEL_MUTED,
                          PB_PANEL_RIGHT, row->value);
            if (row->more) pb_panel_text(p, 564, y + 7, 36, 28, PB_PANEL_TEXT, PB_PANEL_CENTER, ">");
        }
        if (panel->kind == PB_PANEL_RESULT) {
            pb_panel_fill(p, 232, 368, 176, 50, PB_PANEL_ACCENT);
            pb_panel_text(p, 232, 378, 176, 28, PB_PANEL_TEXT, PB_PANEL_CENTER, "确定");
        } else if (panel->kind != PB_PANEL_PROGRESS) {
            pb_panel_text(p, 24, 433, 592, 20, PB_PANEL_MUTED, PB_PANEL_RIGHT, "MENU 返回");
        }
    }
    pb_panel_text(p, 24, panel->kind == PB_PANEL_RESULT ? 316 : 393, 592, 20,
                  PB_PANEL_MUTED, PB_PANEL_CENTER, panel->notice);
    if (panel->options) pb_panel_render_options(panel->options, p);
}

#endif
