#ifndef PB_MENU_PANEL_CORE_H
#define PB_MENU_PANEL_CORE_H
#define PB_STABLE_PANEL_SELECTION 1

#include "pb_menu_panel.h"

/* The adapter publishes an opaque PB layer on the GUI thread. `end` commits
 * all draw operations synchronously. `hide` must leave the stock layers intact. */
typedef struct pb_panel_adapter {
    pb_panel_paint paint;
    int (*begin)(void *context);
    int (*end)(void *context);
    void (*hide)(void *context);
} pb_panel_adapter;

enum pb_panel_modal {
    PB_PANEL_MODAL_NONE,
    PB_PANEL_MODAL_SWITCH,
#ifdef PB_DEVICE_DEV
    PB_PANEL_MODAL_DEV_CONFIRM,
#endif
    PB_PANEL_MODAL_APP_MODE,
    PB_PANEL_MODAL_CLEAR_CONFIRM,
    PB_PANEL_MODAL_CLEAR_RUNNING,
    PB_PANEL_MODAL_CLEAR_RESULT,
    PB_PANEL_MODAL_REBOOT_CONFIRM
};

typedef struct pb_panel_session {
    u32 row;
    u32 focus;
    u32 count;
    u32 actions[4];
    char installed_ids[PB_MAX_APPS][32];
    u8 visible;
    u8 error;
    u8 notice_restart;
#if PB_GUARDED_LIFECYCLE
    u8 auto_or_disabled;
#ifdef PB_DEVICE_DEV
    u8 manual_only;
#endif
#endif
    enum pb_panel_modal modal;
    u32 option_focus;
    enum pb_factory_step uninstall_step;
    struct pb_factory_result uninstall_result;
} pb_panel_session;

static pb_panel_adapter g_pb_panel_adapter;

#ifdef PB_NATIVE_A6700_RESULT
static int pb_lcd_render_stock(const pb_panel_adapter *adapter, const pb_menu_panel *panel);
#endif

/* Bound before the first AppFw picker opens in the opt-in build. */
__attribute__((visibility("default"), used))
int pb_menu_panel_bind(const pb_panel_adapter *adapter) {
    if (g_pb_panel_adapter.begin || !adapter || !adapter->paint.fill || !adapter->paint.text ||
        !adapter->begin || !adapter->end || !adapter->hide) return -22;
    g_pb_panel_adapter = *adapter;
    return 0;
}

static void pb_panel_hide(pb_panel_session *session) {
    if (!session->visible) return;
    session->visible = 0;
    g_pb_panel_adapter.hide(g_pb_panel_adapter.paint.context);
}

static int pb_panel_publish(pb_panel_session *session, const pb_menu_panel *panel) {
    const pb_panel_adapter *a = &g_pb_panel_adapter;
    if (!a->begin) return 0;
    if (a->begin(a->paint.context) != 0) {
        pb_panel_hide(session);
        return 0;
    }
#ifdef PB_NATIVE_A6700_RESULT
    if (!pb_lcd_render_stock(a, panel)) {
#if PB_NATIVE_FULL_LIST
        /* A failed list or confirmation must never enable a canvas menu. */
        if (panel->kind == PB_PANEL_MANAGEMENT ||
            (PB_ADVANCED_FULL_LIST && panel->kind == PB_PANEL_ADVANCED)) {
            session->visible = 0;
            a->hide(a->paint.context);
            return 0;
        }
#endif
        pb_panel_render(panel, &a->paint);
    }
#else
    pb_panel_render(panel, &a->paint);
#endif
    if (a->end(a->paint.context) != 0) {
        session->visible = 0;
        a->hide(a->paint.context);
        return 0;
    }
    session->visible = 1;
    return 1;
}

static int pb_panel_connection(pb_panel_session *session, const pb_connection_view *frame,
                               u32 focus, int wifi_active) {
    if (frame->closing) return 0;
    pb_panel_row rows[3] = {0};
    pb_menu_panel panel = {.kind = PB_PANEL_CONNECTION, .title = frame->title, .rows = rows,
                           .count = frame->count, .focus = focus};
    char port[12];
    struct pb_buf number;
    if (frame->page == PB_CONNECTION_PIN) {
        panel.kind = PB_PANEL_PIN;
        panel.focus = frame->cursor;
        memcpy(panel.digits, frame->digits, sizeof(panel.digits));
    } else {
        for (u32 i = 0; i < frame->count; ++i) {
            const pb_connection_entry *entry = &frame->entries[i];
            rows[i] = (pb_panel_row){.label = entry->label, .value = entry->text,
                                     .action = entry->action != PB_CONNECTION_READ_ONLY,
                                     .more = entry->action != PB_CONNECTION_READ_ONLY,
                                     .selected = entry->selected};
        }
        if (frame->page == PB_CONNECTION_AUTO) {
            panel.kind = PB_PANEL_OPTIONS;
        } else if (frame->page == PB_CONNECTION_INFO) {
            panel.kind = PB_PANEL_INFO;
            jb_init(&number, port, sizeof(port));
            jb_u64(&number, frame->entries[1].number);
            rows[1].value = port;
            if (!rows[0].value || !*rows[0].value || pb_streq(rows[0].value, "0.0.0.0", 16u))
                rows[0].value = wifi_active ? "等待分配" : "未连接";
        }
    }
    if (session->error) panel.notice = "操作失败，请重试";
    return pb_panel_publish(session, &panel);
}

static u32 pb_panel_build_management(pb_panel_session *session, pb_panel_row *rows,
                                     char labels[][96]) {
#ifdef PB_STABLE_PANEL_SELECTION
    /* Rebuilding overwrites installed_ids. Never bind an open detail to a
     * replacement in the same position, including across page boundaries. */
    char selected[32] = {0};
    if (session->focus < session->count && session->focus < PB_MAX_APPS)
        memcpy(selected, session->installed_ids[session->focus], sizeof(selected));
#endif
    u32 count = 0;
    for (u32 i = 0; i < g_app_count; ++i) {
        const struct pb_loaded_app *app = &g_apps[i];
        if (!pb_menu_app_is_installed(app)) continue;
        if (app->man.display_name[0]) {
            memcpy(labels[count], app->man.display_name, sizeof(app->man.display_name));
            labels[count][sizeof(app->man.display_name)] = 0;
        } else {
            pb_strcopy(labels[count], app->man.app_id, sizeof(app->man.app_id));
        }
        rows[count] = (pb_panel_row){
            .label = labels[count], .action = 1u,
            .value = app->quarantined ? "隔离" :
                     app->needs_reboot ? "待重启" :
                     pb_persistent(app) ? "已启用" :
                     app->running ? (app->config_mode == PB_MODE_DISABLED ? "运行·已禁" :
                                     app->config_mode == PB_MODE_AUTO ? "运行·自启" : "运行·手动") :
                     app->config_mode == PB_MODE_DISABLED ? "已禁用" :
                     app->config_mode == PB_MODE_AUTO ? "自启" : "手动"
        };
        memcpy(session->installed_ids[count], app->man.app_id, sizeof(app->man.app_id));
        count++;
    }
#ifdef PB_STABLE_PANEL_SELECTION
    session->count = count;
    if (selected[0]) {
        for (u32 i = 0; i < count; ++i) {
            if (pb_streq(selected, session->installed_ids[i], sizeof(selected))) {
                session->focus = i;
                return count;
            }
        }
    }
    if (session->focus >= count) session->focus = count ? count - 1u : 0u;
    session->modal = PB_PANEL_MODAL_NONE;
    session->option_focus = session->notice_restart = session->error = 0;
#endif
    return count;
}

static void pb_panel_build_versions(pb_panel_row *rows, char labels[][96]) {
    struct pb_buf value;
    jb_init(&value, labels[0], sizeof(labels[0]));
    jb_str(&value, "v" PB_CORE_VERSION_STR);
    rows[0] = (pb_panel_row){.label = "核心版本", .value = labels[0]};
    jb_init(&value, labels[1], sizeof(labels[1]));
    u64 menu_version = pb_menu_active_version();
    if (menu_version) jb_u64(&value, menu_version);
    else jb_str(&value, "内置");
    rows[1] = (pb_panel_row){.label = "菜单版本", .value = labels[1]};
    if (g_core_state_valid && g_core_state.pending_status == PB_CORE_PENDING_STAGED && g_core_state.pending_ver) {
        jb_init(&value, labels[2], sizeof(labels[2]));
        jb_str(&value, "已准备 v");
        pb_append_ver_code(&value, g_core_state.pending_ver);
        jb_str(&value, "，请断电重启查看版本号");
        rows[2] = (pb_panel_row){.label = labels[2]};
    }
}

static int pb_panel_uninstall_status(pb_panel_session *session) {
    static const char *const stages[] = {
        "1/4 检查卸载条件",
        "2/4 按依赖顺序移除功能",
        "3/4 恢复并校验原厂启动区",
        "4/4 清理 PowerBox 文件",
        "正在回写并校验已移除功能",
    };
    const struct pb_factory_result *result = &session->uninstall_result;
    int running = session->modal == PB_PANEL_MODAL_CLEAR_RUNNING;
    pb_panel_row rows[2] = {{0}, {0}};
    if (running) {
        rows[0].label = stages[session->uninstall_step];
        rows[1].label = "请保持相机通电";
    } else if (!result->err) {
        rows[0].label = "PowerBox 已清空";
        rows[1].label = "原厂启动已恢复，请重启";
    } else if (result->err == -16) {
        rows[0].label = "已有卸载任务在执行";
        rows[1].label = "请等待该任务结束";
    } else if (result->stock_boot_restored) {
        rows[0].label = "原厂启动已恢复";
        rows[1].label = "仍有文件未清理";
    } else if (result->failed_stage == 1u) {
        rows[0].label = "卸载检查未通过";
        rows[1].label = "PowerBox 尚未卸载";
    } else if (result->rollback_verified) {
        rows[0].label = "功能卸载失败";
        rows[1].label = "已回写并校验原状态";
    } else {
        rows[0].label = "卸载未完成，恢复状态待确认";
        rows[1].label = "请保持通电，通过 USB 恢复";
    }
    pb_menu_panel panel = {.kind = running ? PB_PANEL_PROGRESS : PB_PANEL_RESULT,
                           .title = "清空PowerBox", .rows = rows, .count = 2};
    return pb_panel_publish(session, &panel);
}

static void pb_panel_uninstall_progress(void *context, enum pb_factory_step step) {
    pb_panel_session *session = context;
    session->uninstall_step = step;
    (void)pb_panel_uninstall_status(session);
}

static u32 pb_panel_switch_flag(const pb_panel_session *session) {
    return session->actions[session->focus] == PB_MENU_LEAF_SAFE ?
           PB_CFG_SAFE_NEXT_BOOT : PB_CFG_DEV_MODE;
}

static int pb_panel_top_row(pb_panel_session *session) {
    if (session->modal == PB_PANEL_MODAL_CLEAR_RUNNING || session->modal == PB_PANEL_MODAL_CLEAR_RESULT)
        return pb_panel_uninstall_status(session);
    pb_panel_row rows[PB_MAX_APPS] = {0};
    char labels[PB_MAX_APPS][96];
    pb_panel_row choices[2] = {{0}, {0}};
    pb_menu_panel options = {.kind = PB_PANEL_OPTIONS, .rows = choices,
                             .count = 2, .focus = session->option_focus};
    pb_menu_panel panel = {.kind = PB_PANEL_LIST, .rows = rows};
    switch (session->row) {
    case PB_ROW_MANAGE_ID:
        panel.title = pb_menu_row_title(0);
        panel.kind = PB_PANEL_MANAGEMENT;
        panel.count = pb_panel_build_management(session, rows, labels);
        if (!panel.count) {
            panel.notice = "暂无已安装功能";
            session->modal = PB_PANEL_MODAL_NONE;
        } else if (session->modal == PB_PANEL_MODAL_APP_MODE) {
            if (session->focus >= panel.count) session->focus = 0;
            const char *id = session->installed_ids[session->focus];
            const struct pb_loaded_app *found = 0;
            for (u32 i = 0; i < g_app_count; ++i) {
                if (pb_menu_app_is_installed(&g_apps[i]) && pb_streq(g_apps[i].man.app_id, id, 32u)) {
                    found = &g_apps[i];
                    break;
                }
            }
            if (found && pb_persistent(found)) {
                pb_panel_row native_rows[2] = {
                    {.label = "固件写入状态", .value = found->needs_reboot ? "待重启" : "已启用", .action = 0u},
                    {.label = "在相机原生菜单中开关", .value = "", .action = 0u},
                };
                pb_menu_panel detail = {
                    .kind = PB_PANEL_RESULT,
                    .title = rows[session->focus].label,
                    .rows = native_rows,
                    .count = 2u,
                    .focus = 0u,
                    .notice = found->needs_reboot ? "已写入闪存，请重启后生效" : "按中键或返回退出；卸载请在网页操作",
                };
                return pb_panel_publish(session, &detail);
            }
            if (found) {
                pb_panel_row detail_rows[3] = {
                    {.label = "本次启用",
                     .value = found->needs_reboot ? "待重启" : found->running ? "运行中" : "", .action = 1u},
                    {.label = "开机自启", .value = (found->config_mode == PB_MODE_AUTO) ? "开" : "关", .action = 1u},
                    {.label = "停用",
                     .value = (found->config_mode == PB_MODE_DISABLED) ? (found->running ? "重启生效" : "已停用") : "",
                     .action = 1u},
                };
                if (session->option_focus >= 3u) session->option_focus = 0u;
                pb_menu_panel detail = {
                    .kind = PB_PANEL_CONNECTION,
                    .title = rows[session->focus].label,
                    .rows = detail_rows,
                    .count = 3u,
                    .focus = session->option_focus,
                    .notice = session->error ? "操作失败，请重试" :
                              (session->notice_restart == 2u || found->needs_reboot) ? "已写入闪存，请重启后生效" :
                              session->notice_restart == 1u ? "不支持热停，重启后生效" : 0,
                };
#if PB_GUARDED_LIFECYCLE
                if (pb_guarded(found)) {
                    /* Keep the same mode IDs, but omit "run once" for plugins
                     * which must preserve their settings entry across boots. */
                    session->auto_or_disabled = 1;
                    if (!session->option_focus) session->option_focus = 1u;
                    detail.rows = detail_rows + 1;
                    detail.count = 2u;
                    detail.focus = session->option_focus - 1u;
                    if (found->config_mode == PB_MODE_AUTO)
                        detail_rows[1].value = found->running ? "运行中" : "已开启";
                    if (session->error) detail.notice = "操作未完成，请检查设置和运行状态";
                }
#endif
#ifdef PB_DEVICE_DEV
                session->manual_only = pb_personal(&found->hdr);
                if (session->manual_only) {
                    detail_rows[1] = detail_rows[2];
                    detail.count = 2;
                    detail.focus = session->option_focus == 2u;
                    if (!pb_personal_allowed(found)) detail.notice = "请先开启开发者模式";
                }
#endif
                return pb_panel_publish(session, &detail);
            } else {
                session->modal = PB_PANEL_MODAL_NONE;
            }
        }
        break;
    case PB_ROW_VER_ID:
        panel.title = pb_menu_row_title(2);
        panel.kind = PB_PANEL_RESULT;
        pb_panel_build_versions(rows, labels);
        panel.count = rows[2].label ? 3u : 2u;
        break;
    case PB_ROW_ADV_ID: {
        /* The full-height list has no bottom description widget. */
        panel.title = PB_ADVANCED_FULL_LIST && session->error ?
                      "高级设置 · 操作失败，请重试" : pb_menu_row_title(3);
#ifdef PB_DEVICE_DEV
        if (session->error == 2u) panel.title = "请先停用第三方插件";
#endif
        panel.kind = PB_PANEL_ADVANCED;
        panel.count = 4;
        session->actions[0] = PB_MENU_LEAF_DEV;
        session->actions[1] = PB_MENU_LEAF_SAFE;
        session->actions[2] = PB_MENU_LEAF_REBOOT;
        session->actions[3] = PB_MENU_LEAF_UNINSTALL;
        rows[0] = (pb_panel_row){.label = "开发者模式",
                                .value = (g_cfg.flags & PB_CFG_DEV_MODE) ? "开" : "关", .action = 1u};
        rows[1] = (pb_panel_row){.label = "下次安全模式",
                                .value = (g_cfg.flags & PB_CFG_SAFE_NEXT_BOOT) ? "开" : "关", .action = 1u};
        rows[2] = (pb_panel_row){.label = "冷重启相机", .action = 1u};
        rows[3] = (pb_panel_row){.label = pb_menu_uninstall_label(), .action = 1u};
#ifdef PB_DEVICE_DEV
        if (session->modal == PB_PANEL_MODAL_DEV_CONFIRM) {
            choices[0].label = "取消";
            choices[1].label = "确认开启开发者模式";
            options.kind = PB_PANEL_CONFIRM;
            options.title = "第三方插件可能损坏相机";
            panel.options = &options;
        } else
#endif
        if (session->modal == PB_PANEL_MODAL_SWITCH) {
            int enabled = !!(g_cfg.flags & pb_panel_switch_flag(session));
            choices[0] = (pb_panel_row){.label = "开", .selected = enabled};
            choices[1] = (pb_panel_row){.label = "关", .selected = !enabled};
            options.title = rows[session->focus].label;
            panel.options = &options;
        } else if (session->modal == PB_PANEL_MODAL_CLEAR_CONFIRM) {
            choices[0].label = "取消";
            choices[1].label = "确认";
            options.kind = PB_PANEL_CONFIRM;
            options.title = "确认清空PowerBox";
            panel.options = &options;
        } else if (session->modal == PB_PANEL_MODAL_REBOOT_CONFIRM) {
            choices[0].label = "取消";
            choices[1].label = "确认";
            options.kind = PB_PANEL_CONFIRM;
            options.title = "确认冷重启相机";
            panel.options = &options;
        }
        break;
    }
    default:
        return 0;
    }
    if (session->focus >= panel.count) session->focus = 0;
    session->count = panel.count;
    panel.focus = session->focus;
    if (session->error) panel.notice = "操作失败，请重试";
    int drawn = pb_panel_publish(session, &panel);
#ifdef PB_STABLE_PANEL_SELECTION
    if (panel.options && !drawn) {
        /* A failed redraw invalidates the previous confirmation. Reopen on
         * the same row, requiring a fresh, visible choice. */
        session->modal = PB_PANEL_MODAL_NONE;
        session->option_focus = 0;
        g_menu_uninstall_armed = 0;
    }
#endif
    return drawn;
}

static __attribute__((used,noinline)) int pb_panel_top_event(pb_panel_session *session, u32 event_id) {
    if (session->modal == PB_PANEL_MODAL_CLEAR_RUNNING) return PB_CONNECTION_HANDLED;
    if (session->modal == PB_PANEL_MODAL_CLEAR_RESULT) {
        if (event_id != 0x0201000cu && event_id != 0x02010006u && event_id != 0x0201000fu)
            return PB_CONNECTION_HANDLED;
        session->modal = PB_PANEL_MODAL_NONE;
        return PB_CONNECTION_REDRAW;
    }
    if (session->modal == PB_PANEL_MODAL_APP_MODE) {
        switch (event_id) {
        case 0x02010000u: case 0x02010002u:
#if PB_GUARDED_LIFECYCLE
#ifdef PB_DEVICE_DEV
            if (session->manual_only) session->option_focus = 0;
            else
#endif
            if (session->option_focus > session->auto_or_disabled) --session->option_focus;
#else
            if (session->option_focus) --session->option_focus;
#endif
            session->notice_restart = 0;
            session->error = 0;
            break;
        case 0x02010003u: case 0x02010005u:
#ifdef PB_DEVICE_DEV
            if (session->manual_only) session->option_focus = 2;
            else
#endif
            if (session->option_focus < 2u) ++session->option_focus;
            session->notice_restart = 0;
            session->error = 0;
            break;
        case 0x02010006u: case 0x0201000fu:
            session->modal = PB_PANEL_MODAL_NONE;
            session->notice_restart = 0;
            session->error = 0;
            break;
        case 0x0201000cu: {
            for (u32 i = 0; i < g_app_count; ++i) {
                if (pb_menu_app_is_installed(&g_apps[i]) &&
                    pb_streq(g_apps[i].man.app_id, session->installed_ids[session->focus], 32u) &&
                    pb_persistent(&g_apps[i])) {
                    session->modal = PB_PANEL_MODAL_NONE;
                    session->notice_restart = 0;
                    session->error = 0;
                    return PB_CONNECTION_REDRAW;
                }
            }
            struct pb_manual_request mreq = {0};
            mreq.magic = 0x314e414d42500000ULL;
            mreq.op = 3u;
            pb_strcopy(mreq.app_id, session->installed_ids[session->focus], sizeof(mreq.app_id));
            mreq.mode_arg = (session->option_focus == 0u) ? PB_MODE_MANUAL :
                            (session->option_focus == 1u) ? PB_MODE_AUTO : PB_MODE_DISABLED;
            session->notice_restart = 0;
            long rc = pb_core_manual_op(&mreq);
            if (rc == 0) {
                const struct pb_loaded_app *found = 0;
                for (u32 i = 0; i < g_app_count; ++i) {
                    if (pb_menu_app_is_installed(&g_apps[i]) &&
                        pb_streq(g_apps[i].man.app_id, mreq.app_id, 32u)) {
                        found = &g_apps[i];
                        break;
                    }
                }
                if (found) {
                    if ((session->option_focus == 0u || session->option_focus == 1u) && !found->running) {
                        if (found->needs_reboot) {
                            session->notice_restart = 2u;
                        } else {
                            mreq.op = 1u;
                            rc = pb_core_manual_op(&mreq);
                        }
                    } else if (session->option_focus == 2u && found->running) {
                        if (found->hdr.flags & PB_PKG_FLAG_HOT_STOP) {
                            mreq.op = 2u;
                            rc = pb_core_manual_op(&mreq);
                        } else {
                            session->notice_restart = 1u;
                        }
                    }
                }
            }
            session->error = rc != 0;
            break;
        }
        default: return PB_CONNECTION_HANDLED;
        }
        return PB_CONNECTION_REDRAW;
    }
    if (session->modal != PB_PANEL_MODAL_NONE) {
        switch (event_id) {
        case 0x02010000u: case 0x02010002u: session->option_focus = 0; break;
        case 0x02010003u: case 0x02010005u: session->option_focus = 1; break;
        case 0x02010006u: case 0x0201000fu: session->modal = PB_PANEL_MODAL_NONE; break;
        case 0x0201000cu:
#ifdef PB_DEVICE_DEV
            if (session->modal == PB_PANEL_MODAL_DEV_CONFIRM) {
                session->error = session->option_focus == 1u && pb_set_config_flag(PB_CFG_DEV_MODE,1) != 0;
                session->modal = PB_PANEL_MODAL_NONE;
                session->option_focus = 0;
                return PB_CONNECTION_REDRAW;
            }
            if (session->modal == PB_PANEL_MODAL_SWITCH && pb_panel_switch_flag(session)==PB_CFG_DEV_MODE) {
                if (!session->option_focus && !(g_cfg.flags & PB_CFG_DEV_MODE)) {
                    session->modal = PB_PANEL_MODAL_DEV_CONFIRM;
                    session->option_focus = 0;
                    session->error = 0;
                } else {
                    long rc = pb_set_config_flag(PB_CFG_DEV_MODE,session->option_focus==0);
                    session->error = rc && pb_personal_busy() ? 2u : rc!=0;
                    session->modal = PB_PANEL_MODAL_NONE;
                }
                return PB_CONNECTION_REDRAW;
            }
#endif
            if (session->modal == PB_PANEL_MODAL_SWITCH) {
                session->error = pb_set_config_flag(pb_panel_switch_flag(session), session->option_focus == 0) != 0;
                session->modal = PB_PANEL_MODAL_NONE;
            } else if (session->modal == PB_PANEL_MODAL_REBOOT_CONFIRM) {
                if (session->option_focus == 1u) {
                    u32 rsn = 0u;
                    session->error = pb_cold_reboot_fire_now(&rsn) != 0;
                }
                session->modal = PB_PANEL_MODAL_NONE;
            } else if (session->option_focus == 1u) {
                session->modal = PB_PANEL_MODAL_CLEAR_RUNNING;
                (void)pb_factory_uninstall_observed(0, 0, 0, &session->uninstall_result,
                                                    pb_panel_uninstall_progress, session);
                session->modal = PB_PANEL_MODAL_CLEAR_RESULT;
            } else {
                session->modal = PB_PANEL_MODAL_NONE;
            }
            break;
        default: return PB_CONNECTION_HANDLED;
        }
        return PB_CONNECTION_REDRAW;
    }
    if (event_id == 0x0201000fu || (session->row == PB_ROW_VER_ID && event_id == 0x0201000cu) ||
        ((session->row == PB_ROW_ADV_ID || session->row == PB_ROW_MANAGE_ID) && event_id == 0x02010006u))
        return PB_CONNECTION_EXIT;
    if (session->row == PB_ROW_VER_ID || !session->count) return PB_CONNECTION_HANDLED;
    switch (event_id) {
    case 0x02010000u: case 0x02010002u:
        if (session->focus) --session->focus;
        break;
    case 0x02010003u: case 0x02010005u:
        if (session->focus + 1u < session->count) ++session->focus;
        break;
    case 0x0201000cu: {
        if (session->row == PB_ROW_MANAGE_ID) {
            const char *id = session->installed_ids[session->focus];
            for (u32 i = 0; i < g_app_count; ++i) {
                const struct pb_loaded_app *app = &g_apps[i];
                if (!pb_menu_app_is_installed(app) || !pb_streq(app->man.app_id, id, 32u)) continue;
                session->modal = PB_PANEL_MODAL_APP_MODE;
                session->option_focus = (app->config_mode == PB_MODE_AUTO) ? 1u :
                                        (app->config_mode == PB_MODE_DISABLED) ? 2u : 0u;
#if PB_GUARDED_LIFECYCLE
                session->auto_or_disabled = (u8)pb_guarded(app);
                if (session->auto_or_disabled && !session->option_focus) session->option_focus = 1u;
#endif
                session->notice_restart = 0;
                session->error = 0;
                return PB_CONNECTION_REDRAW;
            }
            session->error = 0;
            return PB_CONNECTION_REDRAW;
        }
        u32 action = session->actions[session->focus];
        if (action == PB_MENU_LEAF_DEV || action == PB_MENU_LEAF_SAFE) {
            session->modal = PB_PANEL_MODAL_SWITCH;
            session->option_focus = !(g_cfg.flags & pb_panel_switch_flag(session));
            session->error = 0;
            return PB_CONNECTION_REDRAW;
        }
        if (action == PB_MENU_LEAF_REBOOT) {
            session->modal = PB_PANEL_MODAL_REBOOT_CONFIRM;
            session->option_focus = 0;
            session->error = 0;
            return PB_CONNECTION_REDRAW;
        }
        if (action == PB_MENU_LEAF_UNINSTALL) {
            if (g_pb_factory_uninstalled) return PB_CONNECTION_HANDLED;
            session->modal = PB_PANEL_MODAL_CLEAR_CONFIRM;
            session->option_focus = 0;
            session->error = 0;
            return PB_CONNECTION_REDRAW;
        }
        session->error = action && pb_menu_leaf_confirm(action) != 0;
        return PB_CONNECTION_REDRAW;
    }
    default:
        return PB_CONNECTION_HANDLED;
    }
    if (session->row == PB_ROW_ADV_ID && session->actions[session->focus] != PB_MENU_LEAF_UNINSTALL)
        g_menu_uninstall_armed = 0;
    session->error = 0;
    return PB_CONNECTION_REDRAW;
}

#endif
