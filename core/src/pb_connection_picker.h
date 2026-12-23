#ifndef PB_CONNECTION_PICKER_H
#define PB_CONNECTION_PICKER_H

/* A6700 2.00 scr7001_1005, group 0, layer 1. The native host retains key
 * and close ownership across PB page transitions. */
#define PB_PICKER_SCREEN                0x2A7u
#define PB_PICKER_VIRTUAL_PIN           1u
#define PB_PICKER_CTRL_VT_RVA           0x4D12EB0ULL
#define PB_PICKER_PRES_VT_RVA           0x4C6D060ULL
#define PB_PICKER_MANAGER_VT_RVA        0x4C7A0E8ULL
#define PB_PICKER_OPEN_CALL_RVA         0x29EE650ULL
#define PB_PICKER_OPEN_ORIG_RVA         0x29EE474ULL
#define PB_PICKER_OPEN_TRAMP_RVA        0x3783E90ULL
#define PB_PICKER_KEY_CALL_RVA          0x26CE4C0ULL
#define PB_PICKER_KEY_ORIG_RVA          0x26CDE0CULL
#define PB_PICKER_KEY_TRAMP_RVA         0x3783EA0ULL
#define PB_PICKER_PRES_UPDATE_RVA       0x25CAC08ULL
#define PB_PICKER_SELECT_LEAF_RVA       0x2185CB8ULL
#define PB_PICKER_CLOSE_RVA             0x29ED1D0ULL

#ifdef PB_NATIVE_FULLSCREEN_MENU
#define PB_PICKER_RETIRE_CALL_RVA       0x29EEAB8ULL
#define PB_PICKER_RETIRE_ORIG_RVA       0x2183C48ULL
#define PB_PICKER_RETIRE_TRAMP_RVA      0x3783EB0ULL
#include "pb_menu_panel_core.h"
#ifdef PB_NATIVE_A6700_PANEL
#include "pb_menu_panel_a6700.h"
#endif
#endif

static struct {
    pb_connection_controls controls;
    void *controller;
    void *presenter;
    pb_connection_view frame;
    u32 copied;
    char lines[3][96];
#ifdef PB_NATIVE_FULLSCREEN_MENU
    pb_panel_session panel;
#endif
} g_pb_connection_picker;

static u32 g_pb_connection_picker_ready;

static int pb_picker_objects_match(void *controller, void *presenter) {
    u64 bias = g_req.app_bias;
    u64 controller_vt, presenter_vt, manager, manager_vt, held_controller, held_presenter;
    u32 ctrl_id, presenter_id;
    return controller && presenter &&
           pb_mem_read_safe((u64)controller, &controller_vt, 8u) == 0 &&
           controller_vt == bias + PB_PICKER_CTRL_VT_RVA &&
           pb_mem_read_safe((u64)controller + 0x11B20u, &ctrl_id, 4u) == 0 && ctrl_id == PB_PICKER_SCREEN &&
           pb_mem_read_safe((u64)controller + 0x11B28u, &manager, 8u) == 0 &&
           pb_mem_read_safe(manager, &manager_vt, 8u) == 0 && manager_vt == bias + PB_PICKER_MANAGER_VT_RVA &&
           pb_mem_read_safe(manager + 0x2A8u, &held_controller, 8u) == 0 && held_controller == (u64)controller &&
           pb_mem_read_safe(manager + 0x280u, &held_presenter, 8u) == 0 && held_presenter == (u64)presenter &&
           pb_mem_read_safe((u64)presenter, &presenter_vt, 8u) == 0 && presenter_vt == bias + PB_PICKER_PRES_VT_RVA &&
           pb_mem_read_safe((u64)presenter + 0x18u, &presenter_id, 4u) == 0 && presenter_id == PB_PICKER_SCREEN;
}

static void pb_picker_reset(void) {
#ifdef PB_NATIVE_FULLSCREEN_MENU
    pb_panel_session *panel = &g_pb_connection_picker.panel;
    pb_panel_hide(panel);
    if (panel->row == PB_ROW_ADV_ID) g_menu_uninstall_armed = 0;
    *panel = (pb_panel_session){0};
#endif
    pb_connection_controls *controls = &g_pb_connection_picker.controls;
    if (controls->host)
        (void)pb_connection_control_detach(controls, controls->host, controls->pages.generation);
    g_pb_connection_picker.controller = 0;
    g_pb_connection_picker.presenter = 0;
    g_pb_connection_picker.copied = 0;
    memset(&g_pb_connection_picker.frame, 0, sizeof(g_pb_connection_picker.frame));
    memset(g_pb_connection_picker.lines, 0, sizeof(g_pb_connection_picker.lines));
}

static void pb_picker_open_hook(void *controller) {
    typedef void (*open_fn)(void *);
    pb_picker_reset();
    ((open_fn)(g_req.app_bias + PB_PICKER_OPEN_ORIG_RVA))(controller);
    if (g_pb_connection_picker_ready) g_pb_connection_picker.controller = controller;
}

#ifdef PB_NATIVE_FULLSCREEN_MENU
/* The picker destructor reaches this call before freeing its first member.
 * The caller still holds the concrete controller in x19. A replacement
 * picker or a shutter-driven exit can retire the PB layer here. */
__attribute__((used, noinline))
static void pb_picker_retire_impl(void *member, void *controller) {
    typedef void (*retire_fn)(void *);
    if (controller && controller == g_pb_connection_picker.controller &&
        member == (u8 *)controller + 0x11B38u) pb_picker_reset();
    ((retire_fn)(g_req.app_bias + PB_PICKER_RETIRE_ORIG_RVA))(member);
}

__attribute__((naked, used))
static void pb_picker_retire_thunk(void *member __attribute__((unused))) {
    __asm__ volatile("mov x1, x19\n b pb_picker_retire_impl");
}
#endif

static void pb_picker_build_lines(void) {
    const pb_connection_view *frame = &g_pb_connection_picker.frame;
    memset(g_pb_connection_picker.lines, 0, sizeof(g_pb_connection_picker.lines));
    if (frame->page == PB_CONNECTION_PIN) {
        struct pb_buf line;
        jb_init(&line, g_pb_connection_picker.lines[0], sizeof(g_pb_connection_picker.lines[0]));
        jb_str(&line, "PIN  ");
        for (u32 i = 0; i < 4; ++i) {
            if (i == frame->cursor) jb_str(&line, "[");
            jb_raw(&line, frame->digits + i, 1);
            jb_str(&line, i == frame->cursor ? "] " : " ");
        }
        pb_strcopy(g_pb_connection_picker.lines[1], "上下改数字 · 左右移动", sizeof(g_pb_connection_picker.lines[1]));
        pb_strcopy(g_pb_connection_picker.lines[2], "确认保存 · MENU取消", sizeof(g_pb_connection_picker.lines[2]));
        return;
    }

    for (u32 i = 0; i < frame->count; ++i) {
        const pb_connection_entry *entry = &frame->entries[i];
        struct pb_buf line;
        jb_init(&line, g_pb_connection_picker.lines[i], sizeof(g_pb_connection_picker.lines[i]));
        jb_str(&line, entry->label);
        if (entry->number) {
            jb_str(&line, "  ");
            jb_u64(&line, entry->number);
        } else if (entry->text) {
            jb_str(&line, "  ");
            jb_str(&line, entry->text);
        }
    }
}

#if defined(PB_NATIVE_FULLSCREEN_MENU) && defined(PB_NATIVE_A6700_RESULT)
static void pb_picker_set_auto_title(void *presenter, int enabled) {
    static const char title[] = "自动连接";
    u64 models, type, model;
    const char *current;
    /* scr7001_1005, model 5 is No2_TitleText. The caller matched the
     * retained PB picker before changing the private text pointer. */
    if (pb_mem_read_safe((u64)presenter + 0x10u, &models, sizeof(models)) != 0 || !models ||
        pb_mem_read_safe(models + 0x78u, &type, sizeof(type)) != 0 ||
        pb_mem_read_safe(g_req.app_bias + 0x8343b90u, &model, sizeof(model)) != 0 || type != model ||
        pb_mem_read_safe(models + 0x88u, &model, sizeof(model)) != 0 || !model ||
        pb_mem_read_safe(model + 0x38u, &current, sizeof(current)) != 0) return;
    if (!enabled && current != title) return;
    const char *text = enabled ? title : 0;
    memcpy((void *)(model + 0x38u), &text, sizeof(text));
}
#endif

/* Called from the proven picker format path with the real presenter and row.
 * Keep stock rendering in charge of allocation, layout and text copying. */
static void pb_picker_format_begin(void *presenter, u32 row, u32 first_leaf) {
    if (!g_pb_connection_picker_ready) return;
#ifdef PB_NATIVE_FULLSCREEN_MENU
    pb_panel_session *panel = &g_pb_connection_picker.panel;
    u32 panel_leaf = row == PB_ROW_MANAGE_ID ? PB_LEAF_MANAGE_STATUS :
                     row == PB_ROW_VER_ID ? PB_LEAF_VER_CUR :
                     row == PB_ROW_ADV_ID ? PB_MENU_LEAF_DEV : 0u;
    if (g_pb_panel_adapter.begin && panel_leaf && first_leaf == panel_leaf &&
        pb_picker_objects_match(g_pb_connection_picker.controller, presenter)) {
        panel->row = row;
        g_pb_connection_picker.presenter = presenter;
        (void)pb_panel_top_row(panel);
        return;
    }
#endif
    if (row != PB_ROW_CONN_ID || first_leaf != PB_MENU_LEAF_WIFI) {
        if (presenter && presenter == g_pb_connection_picker.presenter) pb_picker_reset();
        return;
    }
    if (!pb_picker_objects_match(g_pb_connection_picker.controller, presenter)) return;
    pb_connection_controls *controls = &g_pb_connection_picker.controls;
    if (!controls->host && pb_connection_control_open_native(controls, presenter, PB_PICKER_VIRTUAL_PIN) != 0)
        return;
    if (controls->host != presenter) return;
    pb_connection_view *frame = &g_pb_connection_picker.frame;
    if (pb_connection_view_read(&controls->pages, frame) != 0) {
        g_pb_connection_picker.copied = 0;
        return;
    }
    if (frame->page == PB_CONNECTION_AUTO && frame->generation != controls->presented_generation) {
        for (u32 i = 0; i < frame->count; ++i) {
            if (frame->entries[i].selected) controls->focus = (u8)i;
        }
    }
    g_pb_connection_picker.presenter = presenter;
    g_pb_connection_picker.copied = 0;
#ifdef PB_NATIVE_FULLSCREEN_MENU
    if (g_pb_panel_adapter.begin) {
        panel->row = row;
#ifdef PB_NATIVE_A6700_RESULT
        pb_picker_set_auto_title(presenter, frame->page == PB_CONNECTION_AUTO);
        if (frame->page == PB_CONNECTION_AUTO && !panel->error) {
            pb_panel_hide(panel);
            pb_picker_build_lines();
            return;
        }
#endif
        if (pb_panel_connection(panel, frame, controls->focus, g_wifi.active)) {
            (void)pb_connection_presented(controls, presenter, frame);
            return;
        }
    }
#endif
    pb_picker_build_lines();
}

/* The caller already matched the exact PB leaf format buffer. Publish key
 * handlers only once all three corresponding native widgets received text. */
static const char *pb_picker_copy_line(u32 row, u32 index, u32 leaf) {
    pb_connection_controls *controls = &g_pb_connection_picker.controls;
    const pb_connection_view *frame = &g_pb_connection_picker.frame;
    if (row != PB_ROW_CONN_ID || index >= 3u || leaf != PB_MENU_LEAF_WIFI + index ||
        !g_pb_connection_picker.presenter || frame->generation != controls->pages.generation || controls->retiring_pin)
        return 0;
#ifdef PB_NATIVE_FULLSCREEN_MENU
    if (g_pb_connection_picker.panel.visible) return "";
#endif
    g_pb_connection_picker.copied |= 1u << index;
    if (g_pb_connection_picker.copied == 7u)
        (void)pb_connection_presented(controls, g_pb_connection_picker.presenter, frame);
    return g_pb_connection_picker.lines[index];
}

__attribute__((used, noinline))
static u32 pb_picker_key_impl(void *closure, const u8 *event, void *controller) {
    typedef u32 (*invoke_fn)(void *, const void *);
    invoke_fn original = (invoke_fn)(g_req.app_bias + PB_PICKER_KEY_ORIG_RVA);
    pb_connection_controls *controls = &g_pb_connection_picker.controls;
    void *presenter = g_pb_connection_picker.presenter;
    if (!event || !g_pb_connection_picker_ready ||
        controller != g_pb_connection_picker.controller ||
        !presenter || !pb_picker_objects_match(controller, presenter))
        return original(closure, event);

    u32 event_id;
    memcpy(&event_id, event + 8u, 4u);
#ifdef PB_NATIVE_FULLSCREEN_MENU
    pb_panel_session *panel = &g_pb_connection_picker.panel;
    if (panel->visible && panel->row == g_pb_radio_row && panel->row != PB_ROW_CONN_ID) {
        /* Leave non-menu controls, such as the shutter, with AppFw. */
        if (event_id < 0x02010000u || event_id > 0x02010010u) return original(closure, event);
        int update = pb_panel_top_event(panel, event_id);
        if (update == PB_CONNECTION_EXIT) {
            typedef void (*close_fn)(void *);
            pb_picker_reset();
            ((close_fn)(g_req.app_bias + PB_PICKER_CLOSE_RVA))(controller);
        } else if (update == PB_CONNECTION_REDRAW) {
            (void)pb_panel_top_row(panel);
        }
        return 1;
    }
#endif
    if (g_pb_radio_row != PB_ROW_CONN_ID || controls->host != presenter) return original(closure, event);
    u64 generation = controls->presented_generation;
    int result = pb_connection_control_a6700_event(controls, presenter, generation, event_id);
    if (result == PB_CONNECTION_UNHANDLED) return original(closure, event);
#ifdef PB_NATIVE_FULLSCREEN_MENU
    if (panel->visible) {
        panel->error = result < 0;
        if (panel->error) (void)pb_panel_connection(panel, &g_pb_connection_picker.frame,
                                                    controls->focus, g_wifi.active);
    }
#endif
    if (result == PB_CONNECTION_RETIRE_PIN) {
        /* This child is local to the retained picker. Revoke its frame before
         * restoring the parent's actions. Sony's pending close stays unused. */
        controls->presented_generation = 0;
        memset(g_pb_connection_picker.lines, 0, sizeof(g_pb_connection_picker.lines));
        result = pb_connection_control_pin_retired(controls, presenter, generation, PB_PICKER_VIRTUAL_PIN);
    }
    if (result == PB_CONNECTION_EXIT) {
        typedef void (*close_fn)(void *);
        pb_picker_reset();
        ((close_fn)(g_req.app_bias + PB_PICKER_CLOSE_RVA))(controller);
    } else if (result == PB_CONNECTION_REDRAW) {
        typedef void (*select_fn)(void *, u32);
        typedef void (*update_fn)(void *, u32);
        u32 focus = controls->pages.page == PB_CONNECTION_PIN ? 0u : controls->focus;
        if (controls->pages.page == PB_CONNECTION_AUTO && !controls->presented_generation)
            focus = pb_connection_policy();
        /* This is the stock picker selector, invoked only while the same PB
         * controller and presenter are held. Its three backing leaves stay
         * fixed as PB switches the meanings of its displayed rows. */
        ((select_fn)(g_req.app_bias + PB_PICKER_SELECT_LEAF_RVA))((u8 *)controller + 0x11B38u,
                                                               PB_MENU_LEAF_WIFI + focus);
        ((update_fn)(g_req.app_bias + PB_PICKER_PRES_UPDATE_RVA))(presenter, 1u);
    }
    return 1;
}

__attribute__((naked, used))
static u32 pb_picker_key_thunk(void *closure __attribute__((unused)), const void *event __attribute__((unused))) {
    __asm__ volatile("mov x2, x22\n b pb_picker_key_impl");
}

#endif
