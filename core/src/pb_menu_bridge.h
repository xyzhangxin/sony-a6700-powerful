/* PowerBox v2 On-Camera Native 2nd-Level Menu Bridge (A6700 FW 2.00).
 *
 * Pure RAM native menu integration (ZERO firmware writes, ZERO WBI writes, ZERO CP writes):
 *   - Relocates the 8-tab Menu Root Table (0x4EA8A68 -> 0x44B8AB0, 63,752 B) into resident RAM
 *     g_pb_menu_root[64,320 B], appending a brand-new 2nd-level page #14 (page_id=0x3E, title
 *     "PowerBox") directly under Setup (tab 7, page_count 14 -> 15).
 *   - Exposes 4 clean 3rd-level menu rows inside PowerBox (0x3E):
 *       1. 0x23E8 "PB管理"   : Loading progress / boot status + installed .pb feature switches
 *       2. 0x23F8 "连接信息" : 3 lines — IP / 端口 / PIN (clicking IP toggles wireless console)
 *       3. 0x23FC "版本号"   : Current core version / pending or rolled-back version / last boot
 *       4. 0x2400 "高级设置" : 开发者模式 / 清空PowerBox (2-step atomic nflasha uninstall) /
 *                              开机自启无线 / 下次安全模式
 *   - Installs 4 verified A6700 2.00 dynamic UTF-8 text hooks via unused RX trampoline cave
 *     0x3783E40..0x3783E7F (strictly separate from Custom Shutter Sound's 0x3783E00..0x3783E3F):
 *       1. 0x29EF67C (value_text)      -> tracks 4th-level picker format buffers for all 4 rows
 *       2. 0x1984E7C (radio_text_copy) -> dynamic UTF-8 labels for 4th-level picker items
 *       3. 0x198348C (main_text_copy)  -> 3rd-level row titles (x20+64) + right-side summaries (x27)
 *       4. Native title rendering     -> PowerBox page title and outer row previews
 */
#ifndef PB_MENU_BRIDGE_H
#define PB_MENU_BRIDGE_H

/* A6700 2.00 verified native menu offsets */
#define PB_ROW_MAP_HOLDER_RVA          0x4ED20F0ULL
#define PB_LEAF_MAP_HOLDER_RVA         0x4E490C8ULL
#define PB_PARENT_MAP_HOLDER_RVA       0x4EDE648ULL
#define PB_MAP_INSERT_16_RVA           0x236BB6CULL
#define PB_MAP_INSERT_8_RVA            0x236C4BCULL
#define PB_MENU_COMMON_HELPER_RVA      0x2351858ULL

/* Menu Root Table (Setup tab 7 -> 2nd-level PowerBox page #14) */
#define PB_MENU_ROOT_PTR_RVA           0x4EA8A68ULL
#define PB_MENU_ROOT_ORIG_RVA          0x44B8AB0ULL
#define PB_MENU_TAB_COUNT              8u
#define PB_MENU_SETUP_TAB_IDX          7u
#define PB_MENU_SETUP_TAB_TITLE        0x0200623Au
#define PB_MENU_SETUP_ORIG_PAGES       14u
#define PB_MENU_TAB_STRIDE             0x1F20u
#define PB_MENU_PAGE_STRIDE            0x238u
#define PB_MENU_ROOT_ORIG_SIZE         (8u + PB_MENU_TAB_COUNT * PB_MENU_TAB_STRIDE)
#define PB_MENU_ROOT_NEW_SIZE          (PB_MENU_ROOT_ORIG_SIZE + PB_MENU_PAGE_STRIDE)
#define PB_POWERBOX_PAGE_ID            0x3Eu
#define PB_SETUP_OPTION_PARENT_ID      0x820u

/* Verified A6700 2.00 text hook sites & non-overlapping trampoline cave (0x3783E40..0x3783E7F) */
#define PB_TEXT_CALL_RVA               0x29EF67CULL
#define PB_TEXT_ORIG_RVA               0x22DC0A0ULL
#define PB_TEXT_TRAMP_RVA              0x3783E40ULL
#define PB_RADIO_COPY_CALL_RVA         0x1984E7CULL
#define PB_TEXT_COPY_ORIG_RVA          0x176A1C0ULL
#define PB_RADIO_COPY_TRAMP_RVA        0x3783E50ULL
#define PB_MAIN_COPY_CALL_RVA          0x198348CULL
#define PB_MAIN_COPY_TRAMP_RVA         0x3783E60ULL
#define PB_LABEL_SET_CALL_RVA          0x19A76A4ULL
#define PB_LABEL_SET_RESOURCE_RVA      0x176BB40ULL
#define PB_LABEL_SET_UTF8_RVA          0x1769E30ULL
#define PB_LABEL_SET_TRAMP_RVA         0x3783E70ULL
#define PB_MODEL_UNLOCK_CALL_RVA      0x22E3504ULL
#define PB_MODEL_UNLOCK_RVA           0x313759CULL
#define PB_MODEL_UNLOCK_TRAMP_RVA     0x3783E80ULL
#define PB_MYMENU_PRUNE_CALL_RVA      0x22DE270ULL
#define PB_MYMENU_PRUNE_ORIG_RVA      0x22D2E18ULL
#define PB_MYMENU_PRUNE_TRAMP_RVA     0x3783F40ULL
#define PB_MYMENU_IS_VALID_CONT_RVA   0x22E4120ULL
#define PB_MYMENU_IS_VALID_ROW_RVA    0x22E4280ULL
#define PB_MYMENU_LIVE_BASE_RVA       0x8D6103CULL
#define PB_MYMENU_GROUP_STRIDE        0x54u
#define PB_MYMENU_EMPTY_ID            0x820u
#define PB_MYMENU_CTX_INIT_RVA        0x2D1B0BCULL
#define PB_MYMENU_CTX_FINI_RVA        0x2D1B0CCULL
#define PB_MYMENU_SET_API_RVA         0x2D9D764ULL
#define PB_MYMENU_SET_CALL_RVA        0x2D9D7E0ULL
#define PB_MYMENU_SET_ORIG_RVA        0x2D9D514ULL
#define PB_MYMENU_SET_TRAMP_RVA       0x3783F50ULL
#define PB_MYMENU_CLR_CALL_RVA        0x2D9DAD8ULL
#define PB_MYMENU_CLR_ORIG_RVA        0x2D9D818ULL
#define PB_MYMENU_CLR_TRAMP_RVA       0x3783F60ULL

/* Private markers checked against stock appFw and the stock CN/EN resources.
 * The old 0x0204EBE8-0x0204EBEC IDs are entries in Sony's language bank. */
#define PB_PAGE_TITLE_RES              0x0204F800u /* "PowerBox" */
#define PB_ROW_MANAGE_TITLE_RES        0x0204F801u /* "PB管理" */
#define PB_ROW_CONN_TITLE_RES          0x0204F802u /* "连接信息" */
#define PB_ROW_VER_TITLE_RES           0x0204F803u /* "版本号" */
#define PB_ROW_ADV_TITLE_RES           0x0204F804u /* "高级设置" */
#define PB_LEAF_VALUE_RES              0x02009306u

/* Row and leaf IDs have DISTINCT native maps and caches. The stock row and
 * leaf namespaces overlap numerically. A6700 2.00 stock maxima are row 0x534,
 * container 0x520 and leaf 0x1298 (source SHA e65fd595...b0ef3).
 * Stock cache consumers index by ID*24 without bounds checks. Do not reuse
 * the historical high row IDs for new builds: being absent from the maps
 * does not imply that an ID fits the native caches.
 * Evidence: output/运行/PowerBox/原生菜单接入/native-cache-container-evidence-20261208.json
 * and audit_native_menu_cache.py. This fixes ID bounds, not GUI locking. */
#define PB_MENU_ROW_COUNT              4u
#if PB_NATIVE_MENU_V1
#define PB_MENU_ROW_ID                 0x600u
#define PB_ROW_MANAGE_ID               0x600u
#define PB_LEAF_MANAGE_STATUS          0x2000u
#define PB_MENU_LEAF_APP_BASE          0x2001u
#define PB_ROW_CONN_ID                 0x601u
#define PB_MENU_LEAF_WIFI              0x2010u
#define PB_LEAF_CONN_PORT              0x2011u
#define PB_LEAF_CONN_PIN               0x2012u
#define PB_ROW_VER_ID                  0x602u
#define PB_LEAF_VER_CUR                0x2013u
#define PB_LEAF_VER_PENDING            0x2014u
#define PB_LEAF_VER_PREV               0x2015u
#define PB_ROW_ADV_ID                  0x603u
#define PB_MENU_LEAF_DEV               0x2016u
#define PB_MENU_LEAF_UNINSTALL         0x2017u
#define PB_MENU_LEAF_WIFI_BOOT         0x2018u /* Not mounted by v2.2.0. */
#define PB_MENU_LEAF_SAFE              0x2019u
#else
#define PB_MENU_ROW_ID                 0x23E8u /* Row 0: PB管理 */
#define PB_ROW_MANAGE_ID               0x23E8u
#define PB_LEAF_MANAGE_STATUS          0x23E9u
#define PB_MENU_LEAF_APP_BASE          0x23EAu /* 0x23EA..0x23F1 (8 dynamic app slots) */

#define PB_ROW_CONN_ID                 0x23F8u /* Row 1: 连接信息 */
#define PB_MENU_LEAF_WIFI              0x23F9u /* Line 1: IP */
#define PB_LEAF_CONN_PORT              0x23FAu /* Line 2: 端口 */
#define PB_LEAF_CONN_PIN               0x23FBu /* Line 3: PIN */

#define PB_ROW_VER_ID                  0x23FCu /* Row 2: 版本号 */
#define PB_LEAF_VER_CUR                0x23FDu /* 当前版本 */
#define PB_LEAF_VER_PENDING            0x23FEu /* 待启用/回退状态 */
#define PB_LEAF_VER_PREV               0x23FFu /* 上次启动 */

#define PB_ROW_ADV_ID                  0x2400u /* Row 3: 高级设置 */
#define PB_MENU_LEAF_DEV               0x2401u /* 开发者模式 */
#define PB_MENU_LEAF_UNINSTALL         0x2402u /* 清空PowerBox (2-step atomic nflasha uninstall) */
#define PB_MENU_LEAF_WIFI_BOOT         0x2403u /* 开机自启无线 */
#define PB_MENU_LEAF_SAFE              0x2404u /* 下次安全模式 */
#endif

#define PB_MENU_MOUNT_APP_SLOTS        8u
#define PB_MENU_MAX_APP_LEAVES         8u
#define PB_MANAGE_LEAF_COUNT           (1u + PB_MENU_MOUNT_APP_SLOTS) /* 9 */
#define PB_CONN_LEAF_COUNT             3u
#define PB_VER_LEAF_COUNT              3u
#if PB_NATIVE_MENU_V1
#define PB_ADV_LEAF_COUNT              3u
#define PB_ADV_UNINSTALL_ORDINAL       2u
#else
#define PB_ADV_LEAF_COUNT              4u
#define PB_ADV_UNINSTALL_ORDINAL       1u
#endif

#define PB_TOTAL_LEAVES                (PB_MANAGE_LEAF_COUNT + PB_CONN_LEAF_COUNT + PB_VER_LEAF_COUNT + PB_ADV_LEAF_COUNT)
#define PB_MENU_MAX_LEAVES             24u

/* Mount status flags (stored in g_menu_mount_flags for diagnostics; all 7 bits = 0x7F = 127) */
#define PB_MENU_F_DESCS_READY          (1u << 0)
#define PB_MENU_F_MAPS_INSERTED        (1u << 1)
#define PB_MENU_F_PAGE_APPENDED        (1u << 2)
#define PB_MENU_F_TEXT_HOOKED          (1u << 3)
#define PB_MENU_F_RADIO_HOOKED         (1u << 4)
#define PB_MENU_F_MAIN_HOOKED          (1u << 5)
#define PB_MENU_F_LABELS_HOOKED        (1u << 6)
#define PB_MENU_F_CACHE_READY          (1u << 7)
#define PB_MENU_F_MODEL_HOOKED         (1u << 8)
#define PB_MENU_F_MYMENU_HOOKED        (1u << 9)
#define PB_MENU_F_MYMENU_WRITE_HOOKED  (1u << 10)

struct pb_menu_pair16 {
    u32 id;
    u32 zero;
    u64 address;
};

struct pb_menu_pair8 {
    u32 id;
    u32 parent;
};

/* Shared Menu Hub Service ("pb.menu_hub" v1) for future .pb Apps */
struct pb_menu_ext_client {
    u32 used;
    u32 row_id;
    u32 title_res;
    u32 value_res;
    const char *(*radio_text)(u32 leaf_id, void *ctx);
    const char *(*main_text)(u32 title_res, u32 value_res, void *ctx);
    void *ctx;
};

#include "pb_menu_hub.h"

/* Forward declarations from pb_loader_core.c */
static long pb_spawn_wifi_daemon(void);
static long pb_code_write_guarded(u64 va, const void *expected, const void *replacement, u32 len);
static long pb_rodata_write_guarded(u64 va, const void *expected, const void *replacement, u32 len);

static u32 g_menu_registered = 0;
static u32 g_menu_uninstall_armed = 0;
static i64 g_menu_uninstall_err = 0;

/* Resident relocated Menu Root Table (64,320 B in .bss) */
static u8 g_pb_menu_root[PB_MENU_ROOT_NEW_SIZE] __attribute__((aligned(16)));

#include "pb_menu_ready.h"
static long pb_menu_app_ready_visible(const struct pb_loaded_app *a) {
    if (!(g_menu_mount_flags & PB_MENU_F_PAGE_APPENDED)) return -1;
    long visible = -1;
    const struct pb_addr_claim *claims = app_claims(a);
    for (u32 j = 0; j < a->man.claim_count; ++j) {
        u32 *count = 0, value = 0;
        long rc = pb_menu_ready_count(g_pb_menu_root, PB_MENU_ROOT_ORIG_RVA,
            PB_MENU_ROOT_ORIG_SIZE, &claims[j], 1u, &count, &value);
        if (rc < 0) return -2;
        if (!rc) {
            if (__atomic_load_n(count, __ATOMIC_ACQUIRE) != value) return 0;
            visible = 1;
        }
    }
    return visible;
}
static long pb_menu_sync_ready_rows(void) {
    /* Before the first copy there is no private page to publish. */
    if (!*(u32 *)g_pb_menu_root) return 0;
    for (u32 pass = 0; pass < 2u; ++pass) {
        for (u32 a = 0; a < g_app_count; ++a) {
            if (!g_apps[a].used) continue;
            const struct pb_addr_claim *claims = app_claims(&g_apps[a]);
            for (u32 j = 0; j < g_apps[a].man.claim_count; ++j) {
                u32 *count = 0, value = 0;
                long rc = pb_menu_ready_count(g_pb_menu_root, PB_MENU_ROOT_ORIG_RVA,
                    PB_MENU_ROOT_ORIG_SIZE, &claims[j], g_apps[a].running, &count, &value);
                if (rc < 0) return rc;
                if (!rc && pass) __atomic_store_n(count, value, __ATOMIC_RELEASE);
            }
        }
    }
    return 0;
}

/* Persistent static descriptors & UTF-8 text buffers (Sony TextSprite retains char* until paint) */
static u8 g_pb_row_descs[PB_MENU_ROW_COUNT][0xB0] __attribute__((aligned(16)));
static u8 g_pb_manage_leaves[PB_MANAGE_LEAF_COUNT][0xA0] __attribute__((aligned(16)));
static u8 g_pb_conn_leaves[PB_CONN_LEAF_COUNT][0xA0] __attribute__((aligned(16)));
static u8 g_pb_ver_leaves[PB_VER_LEAF_COUNT][0xA0] __attribute__((aligned(16)));
static u8 g_pb_adv_leaves[PB_ADV_LEAF_COUNT][0xA0] __attribute__((aligned(16)));
static const struct {
    u32 row;
    u32 count;
    const u8 (*leaves)[0xA0];
} g_pb_groups[PB_MENU_ROW_COUNT] = {
    { PB_ROW_MANAGE_ID, PB_MANAGE_LEAF_COUNT, g_pb_manage_leaves },
    { PB_ROW_CONN_ID, PB_CONN_LEAF_COUNT, g_pb_conn_leaves },
    { PB_ROW_VER_ID, PB_VER_LEAF_COUNT, g_pb_ver_leaves },
    { PB_ROW_ADV_ID, PB_ADV_LEAF_COUNT, g_pb_adv_leaves },
};

static const char g_pb_page_title[] = "PowerBox";
static const char g_pb_row_titles[PB_MENU_ROW_COUNT][24] = {
#ifdef PB_NATIVE_CONNECTION_PICKER
    "PB功能管理",
    "连接管理",
#else
    "PB管理",
    "连接信息",
#endif
    "版本号",
    "高级设置",
};

static const char *pb_menu_row_title(u32 row) {
#ifdef PB_MENU_UPDATES
    _Static_assert(PB_MENU_ROW_COUNT == PB_MENU_TITLE_COUNT, "PowerBox menu title count");
    const struct pb_menu_revision *active = __atomic_load_n(&g_pb_menu_active, __ATOMIC_ACQUIRE);
    if (active) return active->data.titles[row];
#endif
    return g_pb_row_titles[row];
}

static char g_pb_summary_texts[PB_MENU_ROW_COUNT][96];
static char g_pb_leaf_text[16][96];

/* GUI-thread-only format buffer tracking for 4th-level radio picker list */
static u64 g_pb_radio_formats[16];
static u32 g_pb_radio_leaf_ids[16];
static u32 g_pb_radio_row = 0;

/* External .pb menu text clients */
#define PB_MAX_MENU_EXT_CLIENTS 4u
static struct pb_menu_ext_client g_menu_ext[PB_MAX_MENU_EXT_CLIENTS];
/* Retain pointer identities after unregister to clear recycled stock widgets.
 * Clients pin their strings for this boot, matching native descriptor lifetime. */
static const char *g_ext_text_owned[PB_MAX_MENU_EXT_CLIENTS][17];
static int pb_menu_ext_text_owned(const char *text) {
    if (!text) return 0;
    for (u32 c = 0; c < PB_MAX_MENU_EXT_CLIENTS; ++c)
        for (u32 i = 0; i < 17u; ++i)
            if (g_ext_text_owned[c][i] == text) return 1;
    return 0;
}
static u64 g_ext_radio_formats[16];
static u32 g_ext_radio_leaves[16];
static u32 g_ext_radio_row = 0;

static int pb_is_pb_row(u32 row_id) {
    return row_id == PB_ROW_MANAGE_ID || row_id == PB_ROW_CONN_ID ||
           row_id == PB_ROW_VER_ID || row_id == PB_ROW_ADV_ID;
}

static long pb_menu_hub_register(u32 row_id, u32 title_res, u32 value_res,
                                  const char *(*radio_text)(u32, void *),
                                  const char *(*main_text)(u32, u32, void *),
                                  void *ctx) {
    if (!row_id || pb_is_pb_row(row_id)) return -22;
    for (u32 i = 0; i < PB_MAX_MENU_EXT_CLIENTS; ++i) {
        if (g_menu_ext[i].used && g_menu_ext[i].row_id == row_id) {
            if (g_menu_ext[i].ctx != ctx || g_menu_ext[i].radio_text != radio_text ||
                g_menu_ext[i].main_text != main_text) return -16;
            g_menu_ext[i].title_res = title_res;
            g_menu_ext[i].value_res = value_res;
            g_menu_ext[i].radio_text = radio_text;
            g_menu_ext[i].main_text = main_text;
            g_menu_ext[i].ctx = ctx;
            return 0;
        }
    }
    for (u32 i = 0; i < PB_MAX_MENU_EXT_CLIENTS; ++i) {
        if (!g_menu_ext[i].used) {
            g_menu_ext[i].row_id = row_id;
            g_menu_ext[i].title_res = title_res;
            g_menu_ext[i].value_res = value_res;
            g_menu_ext[i].radio_text = radio_text;
            g_menu_ext[i].main_text = main_text;
            g_menu_ext[i].ctx = ctx;
            __atomic_store_n(&g_menu_ext[i].used, 1u, __ATOMIC_RELEASE);
            return 0;
        }
    }
    return -12;
}

static long pb_menu_hub_unregister(u32 row_id) {
    for (u32 i = 0; i < PB_MAX_MENU_EXT_CLIENTS; ++i) {
        if (g_menu_ext[i].used && g_menu_ext[i].row_id == row_id) {
            memset(&g_menu_ext[i], 0, sizeof(g_menu_ext[i]));
            return 0;
        }
    }
    return -2;
}

static struct pb_menu_hub_service g_menu_hub_svc;

static void pb_menu_put32(u8 *p, u32 off, u32 v) { memcpy(p + off, &v, 4u); }
static void pb_menu_put16(u8 *p, u32 off, u16 v) { memcpy(p + off, &v, 2u); }
static void pb_menu_put64(u8 *p, u32 off, u64 v) { memcpy(p + off, &v, 8u); }

static u32 pb_encode_bl(u64 from_rva, u64 to_rva) {
    i64 delta = (i64)to_rva - (i64)from_rva;
    return 0x94000000u | ((u32)(delta >> 2) & 0x03ffffffu);
}

static int pb_menu_app_is_installed(const struct pb_loaded_app *app) {
    return app->used && !app->ephemeral;
}

static int pb_menu_nth_app(u32 slot) {
    u32 seen = 0;
    for (u32 i = 0; i < g_app_count; ++i) {
        if (!pb_menu_app_is_installed(&g_apps[i])) continue;
        if (seen == slot) return (int)i;
        seen++;
    }
    return -1;
}

static void pb_append_ver_code(struct pb_buf *b, u64 v) {
    jb_u64(b, v / 10000ULL);
    jb_raw(b, ".", 1);
    jb_u64(b, (v / 100ULL) % 100ULL);
    jb_raw(b, ".", 1);
    jb_u64(b, v % 100ULL);
}

/* ---- Right-Hand Summary Texts for the 4 Third-Level Rows ---- */
static const char *pb_menu_row_summary(u32 row_idx) {
    if (row_idx >= PB_MENU_ROW_COUNT) return 0;
    struct pb_buf b;
    jb_init(&b, g_pb_summary_texts[row_idx], sizeof(g_pb_summary_texts[row_idx]));

    if (row_idx == 0u) { /* PB管理 */
        if (g_pb_factory_uninstalled) {
            jb_str(&b, "已清空·请重启");
        } else if (g_boot_in_progress) {
            jb_str(&b, "加载中 ");
            jb_u64(&b, g_boot_done); jb_raw(&b, "/", 1); jb_u64(&b, g_boot_total ? g_boot_total : 1u);
            if (g_boot_cur_name[0]) { jb_raw(&b, " ", 1); jb_str(&b, g_boot_cur_name); }
        } else if (g_sd_state == PB_SD_SAFE_TRIGGERED || g_log.safe_mode) {
            jb_str(&b, "安全模式");
        } else {
            u32 cnt = 0;
            for (u32 i = 0; i < g_app_count; ++i) if (pb_menu_app_is_installed(&g_apps[i])) cnt++;
            jb_str(&b, "已装 "); jb_u64(&b, cnt); jb_str(&b, " 项");
        }
        return g_pb_summary_texts[0];
    }
    if (row_idx == 1u) { /* 连接信息 */
        if (g_wifi.active) {
            pb_refresh_wlan_ip();
            if (pb_streq(g_wifi.wlan_ip, "0.0.0.0", 16)) {
                jb_str(&b, "待连WiFi");
            } else {
                jb_str(&b, g_wifi.wlan_ip);
                jb_raw(&b, ":", 1);
                jb_u64(&b, g_wifi.port);
            }
        } else {
            jb_str(&b, "已关闭");
        }
        return g_pb_summary_texts[1];
    }
    if (row_idx == 2u) { /* 版本号 */
        jb_str(&b, "v"); jb_str(&b, PB_CORE_VERSION_STR);
        if (g_core_state_valid && g_core_state.pending_status == PB_CORE_PENDING_STAGED && g_core_state.pending_ver) {
            jb_str(&b, " (待重启)");
        } else if (g_core_state_valid && g_core_state.pending_status == PB_CORE_PENDING_ROLLED_BACK) {
            jb_str(&b, " (已回退)");
        }
        return g_pb_summary_texts[2];
    }
    /* row_idx == 3u: 高级设置 */
    if (g_pb_factory_uninstalled) {
        jb_str(&b, "已清空·请重启");
    } else {
        jb_str(&b, (g_cfg.flags & PB_CFG_DEV_MODE) ? "开发者:开" : "开发者:关");
    }
    return g_pb_summary_texts[3];
}

static const char *pb_menu_uninstall_label(void) {
    if (g_pb_factory_uninstalled) return "已清空并恢复原厂 · 请重启";
    if (g_menu_uninstall_armed) return "再按确认: 彻底清空PowerBox";
    if (g_menu_uninstall_err) return "清空受阻: 请用电脑USB恢复";
    return "清空PowerBox";
}

static long pb_menu_leaf_label(u32 leaf_id, char *out, u32 cap) {
    if (!out || cap < 16u) return -22;
    struct pb_buf b;
    jb_init(&b, out, cap);

    /* Row titles */
    if (leaf_id == PB_ROW_MANAGE_ID) { jb_str(&b, pb_menu_row_title(0)); return 0; }
    if (leaf_id == PB_ROW_CONN_ID)   { jb_str(&b, pb_menu_row_title(1)); return 0; }
    if (leaf_id == PB_ROW_VER_ID)    { jb_str(&b, pb_menu_row_title(2)); return 0; }
    if (leaf_id == PB_ROW_ADV_ID)    { jb_str(&b, pb_menu_row_title(3)); return 0; }

    /* ---- Row 0 (PB管理) leaves ---- */
    if (leaf_id == PB_LEAF_MANAGE_STATUS) {
        if (g_boot_in_progress) {
            jb_str(&b, "加载中 ");
            jb_u64(&b, g_boot_done); jb_raw(&b, "/", 1); jb_u64(&b, g_boot_total ? g_boot_total : 1u);
            jb_raw(&b, " ", 1); jb_str(&b, g_boot_cur_name[0] ? g_boot_cur_name : "核心");
            return 0;
        }
        u32 qcnt = 0, acnt = 0;
        for (u32 i = 0; i < g_app_count; ++i) {
            if (!pb_menu_app_is_installed(&g_apps[i])) continue;
            acnt++;
            if (g_apps[i].quarantined) qcnt++;
        }
        if (qcnt > 0u) {
            jb_str(&b, "解除隔离 ("); jb_u64(&b, qcnt); jb_str(&b, "项)");
        } else if (g_sd_state == PB_SD_SAFE_TRIGGERED) {
            jb_str(&b, "SD安全模式: 业务功能已跳过");
        } else if (g_log.safe_mode) {
            jb_str(&b, "安全模式: 仅核心运行");
        } else if (acnt == 0u) {
            jb_str(&b, "就绪 · 暂无功能(请用网页安装)");
        } else {
            jb_str(&b, "运行正常 · 已安装 "); jb_u64(&b, acnt); jb_str(&b, " 项");
        }
        return 0;
    }
    if (leaf_id >= PB_MENU_LEAF_APP_BASE && leaf_id < PB_MENU_LEAF_APP_BASE + PB_MENU_MAX_APP_LEAVES) {
        int idx = pb_menu_nth_app(leaf_id - PB_MENU_LEAF_APP_BASE);
        if (idx < 0) { jb_str(&b, "[空槽]"); return -2; }
        const struct pb_loaded_app *a = &g_apps[idx];
        if (a->quarantined) jb_str(&b, "[隔离] ");
        else if (a->running) jb_str(&b, "[运行] ");
        else if (pb_persistent(a)) jb_str(&b, a->needs_reboot ? "[待重启] " : "[已启用] ");
        else if (a->config_mode == PB_MODE_AUTO) jb_str(&b, "[自启] ");
        else if (a->config_mode == PB_MODE_DISABLED) jb_str(&b, "[禁用] ");
        else jb_str(&b, "[手动] ");
        jb_str(&b, a->man.display_name[0] ? a->man.display_name : a->man.app_id);
        return 0;
    }

    /* ---- Row 1 (连接信息) leaves: IP / 端口 / PIN 分三行 ---- */
    if (leaf_id == PB_MENU_LEAF_WIFI) {
        if (g_wifi.active) {
            if (pb_streq(g_wifi.wlan_ip, "0.0.0.0", 16)) pb_refresh_wlan_ip();
            jb_str(&b, "IP: ");
            jb_str(&b, pb_streq(g_wifi.wlan_ip, "0.0.0.0", 16) ? "等待Wi-Fi分配" : g_wifi.wlan_ip);
        } else {
            jb_str(&b, "IP: 未开启 (按确认启动)");
        }
        return 0;
    }
    if (leaf_id == PB_LEAF_CONN_PORT) {
        jb_str(&b, "端口: ");
        jb_u64(&b, g_wifi.port ? g_wifi.port : PB_HTTP_PORT);
        if (!g_wifi.active) jb_str(&b, " (已关闭)");
        return 0;
    }
    if (leaf_id == PB_LEAF_CONN_PIN) {
        jb_str(&b, "PIN: ");
        jb_str(&b, g_wifi.pin[0] ? g_wifi.pin : "6700");
        return 0;
    }

    /* ---- Row 2 (版本号) leaves ---- */
    if (leaf_id == PB_LEAF_VER_CUR) {
        jb_str(&b, "当前版本: v");
        jb_str(&b, PB_CORE_VERSION_STR);
        if (g_core_just_confirmed) jb_str(&b, " (已生效)");
        return 0;
    }
    if (leaf_id == PB_LEAF_VER_PENDING) {
        if (g_core_state_valid && g_core_state.pending_status == PB_CORE_PENDING_STAGED && g_core_state.pending_ver) {
            jb_str(&b, "待启用: v"); pb_append_ver_code(&b, g_core_state.pending_ver); jb_str(&b, " (请重启)");
        } else if (g_core_state_valid && g_core_state.pending_status == PB_CORE_PENDING_ROLLED_BACK && g_core_state.failed_ver) {
            jb_str(&b, "已回退: v"); pb_append_ver_code(&b, g_core_state.failed_ver); jb_str(&b, " 启动失败");
        } else {
            jb_str(&b, "待启用版本: 无");
        }
        return 0;
    }
    if (leaf_id == PB_LEAF_VER_PREV) {
#ifdef PB_MENU_UPDATES
        u64 menu_version = pb_menu_active_version();
        if (menu_version) {
            jb_str(&b, "菜单版本: ");
            jb_u64(&b, menu_version);
            jb_str(&b, " · ");
        }
#endif
        if (g_prev_boot_valid) {
            jb_str(&b, "上次启动: #"); jb_u64(&b, g_prev_boot_log.boot_gen);
            jb_str(&b, g_prev_boot_log.phases_failed ? " 有异常" : " 正常");
        } else {
            jb_str(&b, "本次启动: #"); jb_u64(&b, g_log.boot_gen);
            jb_str(&b, g_log.phases_failed ? " 有异常" : " 正常");
        }
        return 0;
    }

    /* ---- Row 3 (高级设置) leaves ---- */
    if (leaf_id == PB_MENU_LEAF_DEV) {
        jb_str(&b, (g_cfg.flags & PB_CFG_DEV_MODE) ? "开发者模式: 开" : "开发者模式: 关");
        return 0;
    }
    if (leaf_id == PB_MENU_LEAF_UNINSTALL) {
        jb_str(&b, pb_menu_uninstall_label());
        return 0;
    }
    if (leaf_id == PB_MENU_LEAF_WIFI_BOOT) {
        jb_str(&b, (g_cfg.flags & PB_CFG_WIFI_ON_BOOT) ? "开机自启无线: 开" : "开机自启无线: 关");
        return 0;
    }
    if (leaf_id == PB_MENU_LEAF_SAFE) {
        jb_str(&b, (g_cfg.flags & PB_CFG_SAFE_NEXT_BOOT) ? "下次安全模式: 开" : "下次安全模式: 关");
        return 0;
    }
    return -22;
}

static long pb_menu_start_wifi(void) {
    long rc = pb_wireless_start();
    if (rc == 0) (void)pb_spawn_wifi_daemon();
    return rc;
}

static long pb_menu_app_confirm(const struct pb_loaded_app *app) {
    struct pb_manual_request mreq = {0};
    mreq.magic = 0x314e414d42500000ULL;
    pb_strcopy(mreq.app_id, app->man.app_id, sizeof(mreq.app_id));
    if (app->running && (app->hdr.flags & PB_PKG_FLAG_HOT_STOP)) {
        mreq.op = 2u;
    } else if (!app->running && app->config_mode != PB_MODE_DISABLED) {
        mreq.op = 1u;
    } else {
        mreq.op = 3u;
        if (app->config_mode == PB_MODE_AUTO) mreq.mode_arg = PB_MODE_MANUAL;
        else if (app->config_mode == PB_MODE_MANUAL) mreq.mode_arg = PB_MODE_DISABLED;
        else mreq.mode_arg = PB_MODE_AUTO;
    }
    return pb_core_manual_op(&mreq);
}

static long pb_menu_leaf_confirm(u32 leaf_id) {
    if (leaf_id != PB_MENU_LEAF_UNINSTALL) {
        g_menu_uninstall_armed = 0;
        g_menu_uninstall_err = 0;
    }
    if (leaf_id == PB_MENU_LEAF_UNINSTALL) {
        if (g_pb_factory_uninstalled) return 0;
        struct pb_factory_result fres;
        if (!g_menu_uninstall_armed) {
            long drc = pb_factory_uninstall(1 /* dry_run */, 0, &fres);
            if (drc != 0) {
                g_menu_uninstall_err = drc;
                return drc;
            }
            g_menu_uninstall_err = 0;
            g_menu_uninstall_armed = 1u;
            return 0;
        }
        g_menu_uninstall_armed = 0;
        long rc = pb_factory_uninstall(0, 0, &fres);
        if (rc != 0) g_menu_uninstall_err = rc;
        return rc;
    }
    if (leaf_id == PB_MENU_LEAF_WIFI) {
        if (g_wifi.active) {
            pb_wireless_stop();
            return 0;
        }
        return pb_menu_start_wifi();
    }
    if (leaf_id == PB_LEAF_CONN_PORT) {
        pb_refresh_wlan_ip();
        return 0;
    }
    if (leaf_id == PB_LEAF_CONN_PIN || leaf_id == PB_LEAF_VER_CUR ||
        leaf_id == PB_LEAF_VER_PENDING || leaf_id == PB_LEAF_VER_PREV) {
        return 0;
    }
    if (leaf_id == PB_MENU_LEAF_DEV) {
#ifdef PB_MENU_UPDATES
        return pb_set_config_flag(PB_CFG_DEV_MODE, !(g_cfg.flags & PB_CFG_DEV_MODE));
#else
        g_cfg.flags ^= PB_CFG_DEV_MODE;
        g_log.config_flags = g_cfg.flags;
        return pb_cfg_save();
#endif
    }
    if (leaf_id == PB_MENU_LEAF_WIFI_BOOT) {
        g_cfg.flags ^= PB_CFG_WIFI_ON_BOOT;
        if (!(g_cfg.flags & PB_CFG_WIFI_ON_BOOT)) g_cfg.flags &= ~PB_CFG_WIFI_NO_IDLE;
        g_log.config_flags = g_cfg.flags;
        return pb_cfg_save();
    }
    if (leaf_id == PB_MENU_LEAF_SAFE) {
#ifdef PB_MENU_UPDATES
        return pb_set_config_flag(PB_CFG_SAFE_NEXT_BOOT, !(g_cfg.flags & PB_CFG_SAFE_NEXT_BOOT));
#else
        g_cfg.flags ^= PB_CFG_SAFE_NEXT_BOOT;
        g_log.config_flags = g_cfg.flags;
        return pb_cfg_save();
#endif
    }
    if (leaf_id == PB_LEAF_MANAGE_STATUS) {
        u32 cleared = 0;
        for (u32 i = 0; i < g_app_count; ++i) {
            if (pb_menu_app_is_installed(&g_apps[i]) && g_apps[i].quarantined) {
                g_apps[i].quarantined = 0;
                struct pb_config_entry *ce = pb_cfg_find_or_add(g_apps[i].man.app_id, (u8)g_apps[i].config_mode);
                if (ce) ce->quarantined = 0;
                cleared++;
            }
        }
        return cleared ? pb_cfg_save() : 0;
    }
    if (leaf_id >= PB_MENU_LEAF_APP_BASE && leaf_id < PB_MENU_LEAF_APP_BASE + PB_MENU_MAX_APP_LEAVES) {
        int idx = pb_menu_nth_app(leaf_id - PB_MENU_LEAF_APP_BASE);
        return idx < 0 ? -2 : pb_menu_app_confirm(&g_apps[idx]);
    }
    return -22;
}

/* ---- Sony A6700 Native Row & Leaf Callbacks (GUI Thread) ---- */
static u32 pb_menu_cb_get(void) { return 0u; }

static void pb_menu_cb_set_noop(u32 ordinal) { (void)ordinal; }

static void pb_menu_cb_set_adv(u32 ordinal) {
    /* Moving highlight away from 清空PowerBox disarms confirmation. */
    if (ordinal != PB_ADV_UNINSTALL_ORDINAL) g_menu_uninstall_armed = 0;
}

static void pb_menu_cb_confirm(u32 leaf_id) {
    if (leaf_id == PB_MENU_LEAF_DEV || leaf_id == PB_MENU_LEAF_SAFE ||
        leaf_id == PB_MENU_LEAF_UNINSTALL) return;
    (void)pb_menu_leaf_confirm(leaf_id);
}

static u32 pb_menu_cb_inhibit_always_on(void) { return 0u; }

#define PB_APP_SLOT_INHIBIT(N) \
static u32 pb_menu_cb_inhibit_app_##N(void) { \
    return pb_menu_nth_app(N) >= 0 ? 0u : 1u; \
}
PB_APP_SLOT_INHIBIT(0) PB_APP_SLOT_INHIBIT(1) PB_APP_SLOT_INHIBIT(2) PB_APP_SLOT_INHIBIT(3)
PB_APP_SLOT_INHIBIT(4) PB_APP_SLOT_INHIBIT(5) PB_APP_SLOT_INHIBIT(6) PB_APP_SLOT_INHIBIT(7)
#undef PB_APP_SLOT_INHIBIT

/* ---- Sony A6700 Verified Dynamic Text Hooks (GUI Thread) ---- */
#ifdef PB_NATIVE_CONNECTION_PICKER
#ifndef PB_MENU_UPDATES
#error The native connection picker requires PB_MENU_UPDATES
#endif
#include "pb_connection_picker.h"
#endif

static int pb_ptr_in(const char *p, const void *base, u64 bytes) {
    if (!p) return 0;
    u64 a = (u64)p, lo = (u64)base;
    return a >= lo && a < lo + bytes;
}

static int pb_menu_owns_title(const char *title) {
#ifdef PB_MENU_UPDATES
    if (pb_ptr_in(title, g_pb_menu_revisions, sizeof(g_pb_menu_revisions))) return 1;
#endif
    return pb_ptr_in(title, g_pb_row_titles, sizeof(g_pb_row_titles));
}

static int pb_menu_row_index_for_title(u32 title) {
    u32 idx = title - PB_ROW_MANAGE_TITLE_RES;
    return idx < PB_MENU_ROW_COUNT ? (int)idx : -1;
}

__attribute__((used, noinline))
static u32 pb_value_text_impl(u32 leaf, void *format, u32 row, u64 index,
                              void *presenter __attribute__((unused))) {
    if (!index) {
        memset(g_pb_radio_formats, 0, sizeof(g_pb_radio_formats));
        memset(g_pb_radio_leaf_ids, 0, sizeof(g_pb_radio_leaf_ids));
        g_pb_radio_row = row;
        memset(g_ext_radio_formats, 0, sizeof(g_ext_radio_formats));
        memset(g_ext_radio_leaves, 0, sizeof(g_ext_radio_leaves));
        g_ext_radio_row = row;
#ifdef PB_NATIVE_CONNECTION_PICKER
        pb_picker_format_begin(presenter, row, leaf);
#endif
    }
    for (u32 i = 0; i < 16u; ++i) {
        if (g_pb_radio_formats[i] == (u64)format) g_pb_radio_formats[i] = 0;
        if (g_ext_radio_formats[i] == (u64)format) g_ext_radio_formats[i] = 0;
    }
    typedef u32 (*orig_text_fn)(u32, void *);
    u32 res = ((orig_text_fn)(g_req.app_bias + PB_TEXT_ORIG_RVA))(leaf, format);
    if (format && index < 16u && pb_is_pb_row(row) && g_pb_radio_row == row) {
        g_pb_radio_formats[index] = (u64)format;
        g_pb_radio_leaf_ids[index] = leaf;
    } else if (format && index < 16u) {
        for (u32 c = 0; c < PB_MAX_MENU_EXT_CLIENTS; ++c) {
            if (g_menu_ext[c].used && g_menu_ext[c].row_id == row && g_menu_ext[c].radio_text) {
                g_ext_radio_formats[index] = (u64)format;
                g_ext_radio_leaves[index] = leaf;
                break;
            }
        }
    }
    return res;
}

__attribute__((naked, used))
static u32 pb_value_text_thunk(u32 leaf __attribute__((unused)), void *format __attribute__((unused))) {
    __asm__ volatile("mov w2, w24\n mov x3, x20\n mov x4, x19\n b pb_value_text_impl");
}

__attribute__((used, noinline))
static void *pb_radio_text_copy_impl(void *dst, const void *src, u64 bytes,
                                      void *child, u64 caller) {
    typedef void *(*orig_copy_fn)(void *, const void *, u64);
    void *result = ((orig_copy_fn)(g_req.app_bias + PB_TEXT_COPY_ORIG_RVA))(dst, src, bytes);
    if (child && caller == g_req.app_bias + PB_RADIO_COPY_CALL_RVA + 4u &&
        dst == (u8 *)child + 0x58 && bytes == 0x2d4u) {
        const char *text = 0;
#if defined(PB_NATIVE_CONNECTION_PICKER) && defined(PB_NATIVE_FULLSCREEN_MENU) && defined(PB_NATIVE_A6700_PANEL) && defined(PB_NATIVE_A6700_RESULT)
        text = pb_lcd_switch_text(src);
#endif
        if (!text && pb_is_pb_row(g_pb_radio_row)) {
            for (u32 i = 0; i < 16u; ++i) {
                if (g_pb_radio_formats[i] && g_pb_radio_formats[i] == (u64)src) {
#ifdef PB_NATIVE_CONNECTION_PICKER
                    text = pb_picker_copy_line(g_pb_radio_row, i, g_pb_radio_leaf_ids[i]);
#endif
                    if (!text) {
                        (void)pb_menu_leaf_label(g_pb_radio_leaf_ids[i], g_pb_leaf_text[i], sizeof(g_pb_leaf_text[i]));
                        text = g_pb_leaf_text[i];
                    }
                    break;
                }
            }
        } else if (!text) {
            for (u32 c = 0; c < PB_MAX_MENU_EXT_CLIENTS; ++c) {
                if (g_menu_ext[c].used && g_menu_ext[c].row_id == g_ext_radio_row && g_menu_ext[c].radio_text) {
                    for (u32 i = 0; i < 16u; ++i) {
                        if (g_ext_radio_formats[i] && g_ext_radio_formats[i] == (u64)src) {
                            text = g_menu_ext[c].radio_text(g_ext_radio_leaves[i], g_menu_ext[c].ctx);
                            if (text) g_ext_text_owned[c][i] = text;
                            break;
                        }
                    }
                    break;
                }
            }
        }
        const char *prev = 0;
        memcpy(&prev, (u8 *)child + 0x38, sizeof(prev));
        if (text) prev = text;
        else if (pb_ptr_in(prev, g_pb_leaf_text, sizeof(g_pb_leaf_text))) prev = 0;
        else if (pb_menu_ext_text_owned(prev)) prev = 0;
#ifdef PB_NATIVE_CONNECTION_PICKER
        else if (pb_ptr_in(prev, g_pb_connection_picker.lines, sizeof(g_pb_connection_picker.lines))) prev = 0;
#endif
        memcpy((u8 *)child + 0x38, &prev, sizeof(prev));
    }
    return result;
}

__attribute__((naked, used))
static void *pb_radio_text_copy_thunk(void *dst __attribute__((unused)),
                                       const void *src __attribute__((unused)),
                                       u64 bytes __attribute__((unused))) {
    __asm__ volatile("mov x3, x4\n mov x4, x30\n b pb_radio_text_copy_impl");
}

__attribute__((used, noinline))
static void *pb_main_text_copy_impl(void *dst, const void *src, u64 bytes,
                                     void *child, const void *view, u64 index, u64 caller, void *row_ctrl) {
    typedef void *(*orig_copy_fn)(void *, const void *, u64);
    void *result = ((orig_copy_fn)(g_req.app_bias + PB_TEXT_COPY_ORIG_RVA))(dst, src, bytes);
    if (child && view && index < 21u &&
        caller == g_req.app_bias + PB_MAIN_COPY_CALL_RVA + 4u &&
        dst == (u8 *)child + 0x58 && bytes == 0x2d4u &&
        src == (const u8 *)view + 0x5f0 + index * 0x2d4u) {
        u32 title = 0, res = 0;
        memcpy(&title, (const u8 *)view + 0x200 + index * 4u, 4u);
        memcpy(&res, (const u8 *)child + 0x30, 4u);

        int pb_idx = pb_menu_row_index_for_title(title);

        /* 1. Left-side 3rd-level row title widget: *(void **)((u8 *)row_ctrl + 64) */
        if (row_ctrl) {
            void *title_w = 0;
            memcpy(&title_w, (const u8 *)row_ctrl + 64u, sizeof(title_w));
            if (title_w) {
                const char *tprev = 0;
                memcpy(&tprev, (u8 *)title_w + 0x38, sizeof(tprev));
                if (pb_idx >= 0) {
                    tprev = pb_menu_row_title((u32)pb_idx);
                } else if (pb_menu_owns_title(tprev)) {
                    tprev = 0;
                }
                memcpy((u8 *)title_w + 0x38, &tprev, sizeof(tprev));
            }
        }

        /* 2. Right-side 3rd-level row summary value widget: child ([x20, #320]) */
        const char *text = 0;
        if (pb_idx >= 0 && res == PB_LEAF_VALUE_RES) {
            text = pb_menu_row_summary((u32)pb_idx);
        } else {
            for (u32 c = 0; c < PB_MAX_MENU_EXT_CLIENTS; ++c) {
                if (g_menu_ext[c].used && g_menu_ext[c].main_text &&
                    g_menu_ext[c].title_res == title && g_menu_ext[c].value_res == res) {
                    text = g_menu_ext[c].main_text(title, res, g_menu_ext[c].ctx);
                    if (text) g_ext_text_owned[c][16] = text;
                    break;
                }
            }
        }
        const char *prev = 0;
        memcpy(&prev, (u8 *)child + 0x38, sizeof(prev));
        if (text) prev = text;
        else if (pb_ptr_in(prev, g_pb_summary_texts, sizeof(g_pb_summary_texts))) prev = 0;
        else if (pb_menu_ext_text_owned(prev)) prev = 0;
        memcpy((u8 *)child + 0x38, &prev, sizeof(prev));
    }
    return result;
}

__attribute__((naked, used))
static void *pb_main_text_copy_thunk(void *dst __attribute__((unused)),
                                      const void *src __attribute__((unused)),
                                      u64 bytes __attribute__((unused))) {
    __asm__ volatile("mov x3, x27\n mov x4, x19\n mov w5, w22\n mov x6, x30\n mov x7, x20\n b pb_main_text_copy_impl");
}

/* Route PB title markers at the same text rendering step for page titles and
 * previews. Each call sets the current text, including when a sprite is reused
 * by an adjacent stock page. */
static void pb_menu_set_resource_label(void *sprite, u32 resource) {
    typedef void (*set_resource_fn)(void *, u32);
    typedef void (*set_utf8_fn)(void *, const char *);
    int row = pb_menu_row_index_for_title(resource);
    const char *label = resource == PB_PAGE_TITLE_RES ? g_pb_page_title : 0;
#ifdef PB_MENU_UPDATES
    if (resource == PB_PAGE_TITLE_RES || row >= 0) pb_menu_activate_data();
#endif
    if (row >= 0) label = pb_menu_row_title((u32)row);

    if (label) {
        ((set_utf8_fn)(g_req.app_bias + PB_LABEL_SET_UTF8_RVA))(sprite, label);
    } else {
        ((set_resource_fn)(g_req.app_bias + PB_LABEL_SET_RESOURCE_RVA))(sprite, resource);
    }
}

/* ---- Build A6700 2.00 Native Row & Leaf Descriptors in PowerBox Resident Memory ---- */
static void pb_init_one_row(u8 *row, u64 bias, u32 title_res, u32 leaf_count, u64 leaves_va, void (*set_cb)(u32)) {
    memset(row, 0, 0xB0);
    pb_menu_put32(row, 0x00, title_res);
    pb_menu_put32(row, 0x04, 0xFFFFFFFFu);
    pb_menu_put32(row, 0x08, 0xFFFFFFFFu);
    pb_menu_put32(row, 0x0C, title_res);
    pb_menu_put32(row, 0x10, 0xFFFFFFFFu);
    pb_menu_put32(row, 0x14, PB_SETUP_OPTION_PARENT_ID);
    pb_menu_put32(row, 0x18, 0x1C5u);
    pb_menu_put32(row, 0x1C, 0x1C5u);
    pb_menu_put32(row, 0x20, 0x2A7u);
    pb_menu_put32(row, 0x24, 0x42Bu);
    pb_menu_put32(row, 0x28, 0x101u);
    for (u32 dst = 0; dst < 10u; ++dst) pb_menu_put16(row, 0x2C + dst * 2u, 1u);
    pb_menu_put32(row, 0x40, leaf_count);
    pb_menu_put64(row, 0x48, leaves_va);
    pb_menu_put32(row, 0x50, 0xFFFFFFFFu);
    pb_menu_put32(row, 0x54, 0x1D61u);
    pb_menu_put32(row, 0x58, 0x200Bu);
    pb_menu_put64(row, 0x60, bias + PB_MENU_COMMON_HELPER_RVA);
    pb_menu_put64(row, 0x68, (u64)pb_menu_cb_get);
    pb_menu_put64(row, 0x70, (u64)set_cb);
    pb_menu_put64(row, 0x78, (u64)pb_menu_cb_confirm);
    pb_menu_put64(row, 0x98, 0ULL);
    pb_menu_put32(row, 0xA8, 0x2944u);
    pb_menu_put32(row, 0xAC, PB_SETUP_OPTION_PARENT_ID);
}

static void pb_init_one_leaf(u8 *lf, u64 bias, u32 leaf_id, u32 ordinal, u64 inhibit_fn) {
    memset(lf, 0, 0xA0);
    pb_menu_put32(lf, 0x00, leaf_id);
    pb_menu_put32(lf, 0x04, PB_LEAF_VALUE_RES);
    pb_menu_put32(lf, 0x08, 0xFFFFFFFFu);
    pb_menu_put32(lf, 0x0C, 0xFFFFFFFFu);
    pb_menu_put32(lf, 0x10, 0xFFFFFFFFu);
    pb_menu_put32(lf, 0x14, 0x42Bu);
    pb_menu_put32(lf, 0x18, 0x101u);
    for (u32 dst = 0; dst < 10u; ++dst) pb_menu_put16(lf, 0x1C + dst * 2u, 1u);
    pb_menu_put32(lf, 0x30, 0x02003183u);
    pb_menu_put32(lf, 0x34, 0x02003184u);
    pb_menu_put32(lf, 0x38, 0xFFFFFFFFu);
    pb_menu_put32(lf, 0x3C, 0xFFFFFFFFu);
    pb_menu_put64(lf, 0x40, bias + PB_MENU_COMMON_HELPER_RVA);
    pb_menu_put32(lf, 0x48, ordinal);
    pb_menu_put32(lf, 0x4C, 0x69Au);
    pb_menu_put32(lf, 0x50, 0x2944u);
    pb_menu_put64(lf, 0x80, inhibit_fn);
#if PB_NATIVE_MENU_V1
    /* Native init sets cached flag+1 from fn80, but lazy refresh calls fn88
     * when parent eligibility is false. Both are call0 predicates. PB owns
     * its inhibit policy independently of Sony's parent-row cutoff; provide
     * the same predicate on both paths rather than publishing a NULL fallback.
     * This does not initialize the cache or authorize GUI map publication. */
    pb_menu_put64(lf, 0x88, inhibit_fn);
#endif
    pb_menu_put32(lf, 0x90, 0x2944u);
}

static void pb_menu_init_descriptors(u64 bias) {
    /* Row 0: PB管理 */
    pb_init_one_row(g_pb_row_descs[0], bias, PB_ROW_MANAGE_TITLE_RES, PB_MANAGE_LEAF_COUNT,
                    (u64)g_pb_manage_leaves, pb_menu_cb_set_noop);
    u64 m_inh[PB_MANAGE_LEAF_COUNT] = {
        (u64)pb_menu_cb_inhibit_always_on,
        (u64)pb_menu_cb_inhibit_app_0, (u64)pb_menu_cb_inhibit_app_1,
        (u64)pb_menu_cb_inhibit_app_2, (u64)pb_menu_cb_inhibit_app_3,
        (u64)pb_menu_cb_inhibit_app_4, (u64)pb_menu_cb_inhibit_app_5,
        (u64)pb_menu_cb_inhibit_app_6, (u64)pb_menu_cb_inhibit_app_7,
    };
    for (u32 i = 0; i < PB_MANAGE_LEAF_COUNT; ++i) {
        pb_init_one_leaf(g_pb_manage_leaves[i], bias, PB_LEAF_MANAGE_STATUS + i, i, m_inh[i]);
    }

    /* Row 1: 连接信息 (IP / 端口 / PIN 分三行) */
    pb_init_one_row(g_pb_row_descs[1], bias, PB_ROW_CONN_TITLE_RES, PB_CONN_LEAF_COUNT,
                    (u64)g_pb_conn_leaves, pb_menu_cb_set_noop);
#ifdef PB_NATIVE_A6700_RESULT
    /* The retained stock radio picker reads the saved ordinal separately
     * from the current highlight. These three leaves map to PB policies. */
    pb_menu_put64(g_pb_row_descs[1], 0x68, (u64)pb_connection_policy);
#endif
    for (u32 i = 0; i < PB_CONN_LEAF_COUNT; ++i) {
        pb_init_one_leaf(g_pb_conn_leaves[i], bias, PB_MENU_LEAF_WIFI + i, i, (u64)pb_menu_cb_inhibit_always_on);
    }

    /* Row 2: 版本号 */
    pb_init_one_row(g_pb_row_descs[2], bias, PB_ROW_VER_TITLE_RES, PB_VER_LEAF_COUNT,
                    (u64)g_pb_ver_leaves, pb_menu_cb_set_noop);
    for (u32 i = 0; i < PB_VER_LEAF_COUNT; ++i) {
        pb_init_one_leaf(g_pb_ver_leaves[i], bias, PB_LEAF_VER_CUR + i, i, (u64)pb_menu_cb_inhibit_always_on);
    }

    /* Row 3: 高级设置 */
    pb_init_one_row(g_pb_row_descs[3], bias, PB_ROW_ADV_TITLE_RES, PB_ADV_LEAF_COUNT,
                    (u64)g_pb_adv_leaves, pb_menu_cb_set_adv);
    static const u32 adv_leaves[PB_ADV_LEAF_COUNT] = {
#if PB_NATIVE_MENU_V1
        PB_MENU_LEAF_DEV, PB_MENU_LEAF_SAFE, PB_MENU_LEAF_UNINSTALL,
#else
        PB_MENU_LEAF_DEV, PB_MENU_LEAF_UNINSTALL, PB_MENU_LEAF_WIFI_BOOT, PB_MENU_LEAF_SAFE,
#endif
    };
    for (u32 i = 0; i < PB_ADV_LEAF_COUNT; ++i) {
        pb_init_one_leaf(g_pb_adv_leaves[i], bias, adv_leaves[i], i, (u64)pb_menu_cb_inhibit_always_on);
    }

    g_menu_mount_flags |= PB_MENU_F_DESCS_READY;
}

static long pb_menu_register_one_row(u64 bias, u32 row_id, u64 row_desc_va,
                                     const u8 leaf_descs[][0xA0], u32 leaf_count) {
    u64 row_map = 0, leaf_map = 0, parent_map = 0;
    if (pb_mem_read_safe(bias + PB_ROW_MAP_HOLDER_RVA, &row_map, 8u) != 0 ||
        pb_mem_read_safe(bias + PB_LEAF_MAP_HOLDER_RVA, &leaf_map, 8u) != 0 ||
        pb_mem_read_safe(bias + PB_PARENT_MAP_HOLDER_RVA, &parent_map, 8u) != 0 ||
        !row_map || !leaf_map || !parent_map) {
        return -116;
    }
    typedef void (*insert16_fn)(u64, const struct pb_menu_pair16 *, const struct pb_menu_pair16 *);
    typedef void (*insert8_fn)(u64, const struct pb_menu_pair8 *, const struct pb_menu_pair8 *);
    insert16_fn insert16 = (insert16_fn)(bias + PB_MAP_INSERT_16_RVA);
    insert8_fn insert8 = (insert8_fn)(bias + PB_MAP_INSERT_8_RVA);

    struct pb_menu_pair16 row = { row_id, 0u, row_desc_va };
    struct pb_menu_pair16 leaves[PB_MENU_MAX_LEAVES];
    struct pb_menu_pair8 parents[PB_MENU_MAX_LEAVES];
    for (u32 i = 0; i < leaf_count; ++i) {
        memcpy(&leaves[i].id, leaf_descs[i], sizeof(leaves[i].id));
        leaves[i].zero = 0u;
        leaves[i].address = (u64)leaf_descs[i];
        parents[i].id = leaves[i].id;
        parents[i].parent = row_id;
    }
    insert16(row_map, &row, &row + 1);
    insert16(leaf_map, leaves, leaves + leaf_count);
    insert8(parent_map, parents, parents + leaf_count);
    return 0;
}

static long pb_menu_register_native(u64 bias, u64 row_desc_va, u64 leaf_descs_va, u64 leaf_stride, u32 leaf_count) {
    (void)row_desc_va; (void)leaf_descs_va; (void)leaf_stride; (void)leaf_count;
    if (!bias || (bias & 4095u)) return -22;
    if (!(g_menu_mount_flags & PB_MENU_F_DESCS_READY)) pb_menu_init_descriptors(bias);
    for (u32 i = 0; i < PB_MENU_ROW_COUNT; ++i) {
        long rc = pb_menu_register_one_row(bias, g_pb_groups[i].row, (u64)g_pb_row_descs[i],
                                           g_pb_groups[i].leaves, g_pb_groups[i].count);
        if (rc != 0) return rc;
    }
    g_menu_registered = 1u;
    g_menu_mount_flags |= PB_MENU_F_MAPS_INSERTED;
    return 0;
}

#if PB_NATIVE_MENU_V1
#include "pb_menu_cache.h"
#endif

static long pb_menu_install_text_hook(u64 bias, u64 call_rva, u64 orig_rva, u64 tramp_rva, u64 target_fn) {
    u8 zero16[16];
    memset(zero16, 0, sizeof(zero16));
    u8 tramp[16];
    u32 ins0 = 0x58000050u; /* ldr x16, .+8 */
    u32 ins1 = 0xd61f0200u; /* br x16 */
    memcpy(tramp, &ins0, 4u);
    memcpy(tramp + 4u, &ins1, 4u);
    memcpy(tramp + 8u, &target_fn, 8u);

    u32 orig_bl = pb_encode_bl(call_rva, orig_rva);
    u32 new_bl = pb_encode_bl(call_rva, tramp_rva);

    u8 cur_t[16];
    u32 cur_bl = 0;
    if (pb_mem_read_safe(bias + tramp_rva, cur_t, 16u) != 0 ||
        pb_mem_read_safe(bias + call_rva, &cur_bl, 4u) != 0) {
        return -14;
    }
    if (pb_memeq(cur_t, tramp, 16u) && cur_bl == new_bl) return 0;
    if (!pb_memeq(cur_t, zero16, 16u) || cur_bl != orig_bl) return -16;

    long rc = pb_code_write_guarded(bias + tramp_rva, zero16, tramp, 16u);
    if (rc != 0) return rc;
    return pb_code_write_guarded(bias + call_rva, &orig_bl, &new_bl, 4u);
}

/* Complete end-to-end 2nd-level PowerBox native menu mount on A6700 2.00.
 * v2.2.0 callers enter through the PB-only single-writer wrapper below. */
static long pb_menu_mount_native_body(void) {
    u64 bias = g_req.app_bias;
    if (!bias || (bias & 4095u)) { g_menu_mount_rc = -22; return -22; }
    const u32 all_mask = PB_MENU_F_MAPS_INSERTED | PB_MENU_F_PAGE_APPENDED |
                         PB_MENU_F_TEXT_HOOKED | PB_MENU_F_RADIO_HOOKED |
                         PB_MENU_F_MAIN_HOOKED | PB_MENU_F_LABELS_HOOKED;
    if ((g_menu_mount_flags & all_mask) == all_mask) {
        g_menu_mount_rc = 0;
        return 0;
    }

    /* 0. Publish shared Menu Hub service for future .pb Apps */
    g_menu_hub_svc.version = 2u;
    g_menu_hub_svc.register_text_client = pb_menu_hub_register;
    g_menu_hub_svc.unregister_text_client = pb_menu_hub_unregister;

    /* 1. Build 4 persistent row descriptors & 19 leaf descriptors */
    if (!(g_menu_mount_flags & PB_MENU_F_DESCS_READY)) {
        pb_menu_init_descriptors(bias);
    }

#if PB_NATIVE_MENU_V1
    if (!(g_menu_mount_flags & PB_MENU_F_CACHE_READY)) {
        long rc = pb_menu_prepare_native_cache(bias);
        if (rc != 0) { g_menu_mount_rc = rc; return rc; }
        g_menu_mount_flags |= PB_MENU_F_CACHE_READY;
    }
#endif

    /* 2. Register all 4 rows + 19 leaves into live Sony std::map trees */
    if (!(g_menu_mount_flags & PB_MENU_F_MAPS_INSERTED)) {
        long rc = pb_menu_register_native(bias, 0, 0, 0, 0);
        if (rc != 0) { g_menu_mount_rc = rc; return rc; }
    }

    /* 3. Install all 4 dynamic UTF-8 text hooks BEFORE exposing 2nd-level PowerBox page */
    if (!(g_menu_mount_flags & PB_MENU_F_TEXT_HOOKED)) {
        long rc = pb_menu_install_text_hook(bias, PB_TEXT_CALL_RVA, PB_TEXT_ORIG_RVA,
                                             PB_TEXT_TRAMP_RVA, (u64)pb_value_text_thunk);
        if (rc != 0) { g_menu_mount_rc = -1000 + rc; return g_menu_mount_rc; }
        g_menu_mount_flags |= PB_MENU_F_TEXT_HOOKED;
    }
    if (!(g_menu_mount_flags & PB_MENU_F_RADIO_HOOKED)) {
        long rc = pb_menu_install_text_hook(bias, PB_RADIO_COPY_CALL_RVA, PB_TEXT_COPY_ORIG_RVA,
                                             PB_RADIO_COPY_TRAMP_RVA, (u64)pb_radio_text_copy_thunk);
        if (rc != 0) { g_menu_mount_rc = -2000 + rc; return g_menu_mount_rc; }
        g_menu_mount_flags |= PB_MENU_F_RADIO_HOOKED;
    }
    if (!(g_menu_mount_flags & PB_MENU_F_MAIN_HOOKED)) {
        long rc = pb_menu_install_text_hook(bias, PB_MAIN_COPY_CALL_RVA, PB_TEXT_COPY_ORIG_RVA,
                                             PB_MAIN_COPY_TRAMP_RVA, (u64)pb_main_text_copy_thunk);
        if (rc != 0) { g_menu_mount_rc = -3000 + rc; return g_menu_mount_rc; }
        g_menu_mount_flags |= PB_MENU_F_MAIN_HOOKED;
    }
    if (!(g_menu_mount_flags & PB_MENU_F_LABELS_HOOKED)) {
        long rc = pb_menu_install_text_hook(bias, PB_LABEL_SET_CALL_RVA, PB_LABEL_SET_RESOURCE_RVA,
                                             PB_LABEL_SET_TRAMP_RVA, (u64)pb_menu_set_resource_label);
        if (rc != 0) { g_menu_mount_rc = -3500 + rc; return g_menu_mount_rc; }
        g_menu_mount_flags |= PB_MENU_F_LABELS_HOOKED;
    }

#ifdef PB_NATIVE_CONNECTION_PICKER
    if (!g_pb_connection_picker_ready) {
        long rc = pb_menu_install_text_hook(bias, PB_PICKER_OPEN_CALL_RVA, PB_PICKER_OPEN_ORIG_RVA,
                                             PB_PICKER_OPEN_TRAMP_RVA, (u64)pb_picker_open_hook);
        if (rc == 0)
            rc = pb_menu_install_text_hook(bias, PB_PICKER_KEY_CALL_RVA, PB_PICKER_KEY_ORIG_RVA,
                                            PB_PICKER_KEY_TRAMP_RVA, (u64)pb_picker_key_thunk);
#ifdef PB_NATIVE_FULLSCREEN_MENU
        if (rc == 0)
            rc = pb_menu_install_text_hook(bias, PB_PICKER_RETIRE_CALL_RVA, PB_PICKER_RETIRE_ORIG_RVA,
                                            PB_PICKER_RETIRE_TRAMP_RVA, (u64)pb_picker_retire_thunk);
#endif
        if (rc != 0) { g_menu_mount_rc = -3600 + rc; return g_menu_mount_rc; }
#ifdef PB_NATIVE_A6700_PANEL
        pb_lcd_bind();
#endif
        g_pb_connection_picker_ready = 1u;
    }
#endif

    /* 4. Relocate Menu Root Table (0x4EA8A68 -> 0x44B8AB0) & append 2nd-level PowerBox page #14 */
    if (!(g_menu_mount_flags & PB_MENU_F_PAGE_APPENDED)) {
        u64 cur_root = 0;
        u64 orig_root = bias + PB_MENU_ROOT_ORIG_RVA;
        u64 new_root = (u64)g_pb_menu_root;
        if (pb_mem_read_safe(bias + PB_MENU_ROOT_PTR_RVA, &cur_root, 8u) != 0) {
            g_menu_mount_rc = -4014;
            return g_menu_mount_rc;
        }
        if (cur_root != new_root) {
            if (cur_root != orig_root) {
                g_menu_mount_rc = -4022;
                return g_menu_mount_rc;
            }
            u32 root_hdr[2] = {0, 0};
            u32 tab7_hdr[4] = {0, 0, 0, 0};
            u64 tab7_off = 8u + PB_MENU_SETUP_TAB_IDX * PB_MENU_TAB_STRIDE;
            if (pb_mem_read_safe(orig_root, root_hdr, sizeof(root_hdr)) != 0 ||
                root_hdr[0] != PB_MENU_TAB_COUNT ||
                pb_mem_read_safe(orig_root + tab7_off, tab7_hdr, sizeof(tab7_hdr)) != 0 ||
                tab7_hdr[0] != PB_MENU_SETUP_TAB_IDX ||
                tab7_hdr[1] != PB_MENU_SETUP_TAB_TITLE ||
                tab7_hdr[2] != PB_MENU_SETUP_ORIG_PAGES) {
                g_menu_mount_rc = -4023;
                return g_menu_mount_rc;
            }
            memset(g_pb_menu_root, 0, sizeof(g_pb_menu_root));
            memcpy(g_pb_menu_root, (const void *)orig_root, PB_MENU_ROOT_ORIG_SIZE);
            long gate_rc = pb_menu_sync_ready_rows();
            if (gate_rc) { g_menu_mount_rc = gate_rc; return gate_rc; }

            /* Append 2nd-level page #14 (PowerBox, page_id=0x3E) right after Tab 7's 14th page */
            u8 *pb_page = g_pb_menu_root + PB_MENU_ROOT_ORIG_SIZE;
            pb_menu_put32(pb_page, 0x00, PB_POWERBOX_PAGE_ID);
            pb_menu_put32(pb_page, 0x04, PB_PAGE_TITLE_RES);
            pb_menu_put32(pb_page, 0x08, PB_MENU_ROW_COUNT);
            pb_menu_put32(pb_page, 0x0C, 0u);

            for (u32 i = 0; i < PB_MENU_ROW_COUNT; ++i) {
                u8 *ent = pb_page + 16u + i * 24u;
                pb_menu_put32(ent, 0x00, g_pb_groups[i].row);
                pb_menu_put32(ent, 0x04, 0u);
                pb_menu_put64(ent, 0x08, (u64)g_pb_row_descs[i]);
                pb_menu_put64(ent, 0x10, 0ULL);
            }

            /* Bump Setup tab page_count 14 -> 15 and barrier BEFORE publishing pointer */
            pb_menu_put32(g_pb_menu_root, tab7_off + 8u, PB_MENU_SETUP_ORIG_PAGES + 1u);
            __asm__ volatile("dmb ish" ::: "memory");

            long wrc = pb_rodata_write_guarded(bias + PB_MENU_ROOT_PTR_RVA, &orig_root, &new_root, 8u);
            if (wrc != 0) {
                g_menu_mount_rc = -4100 + wrc;
                return g_menu_mount_rc;
            }
        }
        g_menu_mount_flags |= PB_MENU_F_PAGE_APPENDED;
    }

    g_menu_mount_rc = 0;
    (void)pb_svc_register("pb.menu_hub", 2u, &g_menu_hub_svc);
    return 0;
}

#if PB_NATIVE_MENU_V1
static u32 g_pb_menu_mount_writer;
static u32 g_pb_menu_boot_ready;
static u32 g_pb_menu_trial_checked;

static void pb_menu_confirm_if_ready(void) {
    if (g_menu_mount_rc == 0 && __atomic_load_n(&g_pb_menu_boot_ready, __ATOMIC_ACQUIRE) &&
        !__atomic_exchange_n(&g_pb_menu_trial_checked, 1u, __ATOMIC_ACQ_REL)) {
        if (pb_trial_active() && pb_trial_clean() && !pb_persistent_pending()) {
            pb_core_confirm_boot();
        }
        pb_log_add("pb.menu", "model_published", 1, 0, g_menu_mount_flags, 0, PB_EVT_PHASE_OK, 4);
        pb_flush_log();
    }
}

static int pb_menu_try_writer(void) {
    return __atomic_exchange_n(&g_pb_menu_mount_writer, 1u, __ATOMIC_ACQUIRE) == 0u;
}

static void pb_menu_release_writer(void) {
    __atomic_store_n(&g_pb_menu_mount_writer, 0u, __ATOMIC_RELEASE);
}


#define PB_MYMENU_PERSIST_PATH        "/setting/pb/mymenu.bin"
#define PB_MYMENU_PERSIST_TMP         "/setting/pb/mymenu.tmp"
#define PB_MYMENU_MAX_SLOTS           42u

struct pb_mymenu_entry {
    u8  group;
    u8  slot;
    u16 row_id;
};

struct pb_mymenu_persist {
    u8  magic[8];
    u32 version;
    u32 count;
    struct pb_mymenu_entry entries[PB_MYMENU_MAX_SLOTS];
    u32 crc32;
    u32 reserved;
};

static struct pb_mymenu_persist g_pb_mymenu_cache;
static u32 g_pb_mymenu_cache_valid;
static u32 g_pb_mymenu_sync_armed;
static u32 g_pb_mymenu_restoring;
static u32 g_pb_mymenu_restore_done;
static u32 g_pb_safe_mode_active;

static int pb_mymenu_scan_live(u64 bias, struct pb_mymenu_persist *out) {
    memset(out, 0, sizeof(*out));
    memcpy(out->magic, "PBMM01\0", 8u);
    out->version = 1u;
    if (!bias) return -22;
    for (u32 g = 0; g < 6u; ++g) {
        u64 gbase = bias + PB_MYMENU_LIVE_BASE_RVA + (u64)g * PB_MYMENU_GROUP_STRIDE;
        for (u32 s = 0; s < 7u; ++s) {
            u32 id = PB_MYMENU_EMPTY_ID;
            if (pb_mem_read_safe(gbase + (u64)s * 4ULL, &id, 4u) != 0) return -14;
            if (pb_is_pb_row(id) && out->count < PB_MYMENU_MAX_SLOTS) {
                out->entries[out->count].group = (u8)g;
                out->entries[out->count].slot = (u8)s;
                out->entries[out->count].row_id = (u16)id;
                out->count++;
            }
        }
    }
    out->crc32 = pb_crc32((const u8 *)out, sizeof(*out) - 8u);
    return 0;
}

static int pb_mymenu_load_disk(struct pb_mymenu_persist *out) {
    u64 n = 0;
    if (pb_read_all(PB_MYMENU_PERSIST_PATH, (u8 *)out, sizeof(*out), &n) != 0 || n != sizeof(*out)) {
        return 0;
    }
    if (!pb_memeq(out->magic, (const u8 *)"PBMM01\0", 8u) || out->version != 1u ||
        out->count > PB_MYMENU_MAX_SLOTS) {
        return 0;
    }
    if (pb_crc32((const u8 *)out, sizeof(*out) - 8u) != out->crc32) return 0;
    for (u32 i = 0; i < out->count; ++i) {
        if (out->entries[i].group >= 6u || out->entries[i].slot >= 7u ||
            !pb_is_pb_row((u32)out->entries[i].row_id)) {
            return 0;
        }
    }
    return 1;
}

static void pb_mymenu_save_disk(const struct pb_mymenu_persist *in) {
    struct pb_mymenu_persist tmp = *in;
    memcpy(tmp.magic, "PBMM01\0", 8u);
    tmp.version = 1u;
    tmp.reserved = 0u;
    tmp.crc32 = pb_crc32((const u8 *)&tmp, sizeof(tmp) - 8u);
    pb_ensure_dirs();
    if (pb_write_sync(PB_MYMENU_PERSIST_TMP, (const u8 *)&tmp, sizeof(tmp)) == 0) {
        (void)pb_sc(SYS_RENAMEAT, AT_FDCWD, (long)PB_MYMENU_PERSIST_TMP,
                    AT_FDCWD, (long)PB_MYMENU_PERSIST_PATH, 0, 0);
    }
}

static int pb_mymenu_equal(const struct pb_mymenu_persist *a, const struct pb_mymenu_persist *b) {
    if (a->count != b->count) return 0;
    if (a->count == 0u) return 1;
    return pb_memeq((const u8 *)a->entries, (const u8 *)b->entries,
                    a->count * sizeof(struct pb_mymenu_entry));
}

static void pb_mymenu_sync_from_live(void) {
    if (!__atomic_load_n(&g_pb_mymenu_sync_armed, __ATOMIC_ACQUIRE)) return;
    if (__atomic_load_n(&g_pb_mymenu_restoring, __ATOMIC_ACQUIRE)) return;
    if (g_pb_safe_mode_active || (g_cfg.flags & PB_CFG_MENU_QUARANTINED)) return;
    u64 bias = g_req.app_bias;
    struct pb_mymenu_persist cur;
    if (pb_mymenu_scan_live(bias, &cur) != 0) return;
    if (g_pb_mymenu_cache_valid && pb_mymenu_equal(&cur, &g_pb_mymenu_cache)) return;
    g_pb_mymenu_cache = cur;
    g_pb_mymenu_cache_valid = 1u;
    g_pb_mymenu_saved_count = cur.count;
    pb_mymenu_save_disk(&cur);
}

static void pb_mymenu_set_hook(void *obj, u32 group, u32 slot, u32 item_id) {
    u64 bias = g_req.app_bias;
    typedef void (*orig_set_fn)(void *, u32, u32, u32);
    if (bias) ((orig_set_fn)(bias + PB_MYMENU_SET_ORIG_RVA))(obj, group, slot, item_id);
    pb_mymenu_sync_from_live();
}

static void pb_mymenu_clr_hook(void *obj, u32 group) {
    u64 bias = g_req.app_bias;
    typedef void (*orig_clr_fn)(void *, u32);
    if (bias) ((orig_clr_fn)(bias + PB_MYMENU_CLR_ORIG_RVA))(obj, group);
    pb_mymenu_sync_from_live();
}

static int pb_mymenu_live_contains(u64 bias, u32 row_id) {
    for (u32 g = 0; g < 6u; ++g) {
        u64 gbase = bias + PB_MYMENU_LIVE_BASE_RVA + (u64)g * PB_MYMENU_GROUP_STRIDE;
        for (u32 s = 0; s < 7u; ++s) {
            u32 id = PB_MYMENU_EMPTY_ID;
            if (pb_mem_read_safe(gbase + (u64)s * 4ULL, &id, 4u) == 0 && id == row_id) {
                return 1;
            }
        }
    }
    return 0;
}

static void pb_mymenu_native_set_slot(u64 bias, u32 group, u32 slot, u32 item_id) {
    typedef void (*ctx_fn)(void *);
    typedef void (*set_api_fn)(void *, u32, u32, u32);
    u64 ctx[4] = {0, 0, 0, 0};
    ((ctx_fn)(bias + PB_MYMENU_CTX_INIT_RVA))(ctx);
    ((set_api_fn)(bias + PB_MYMENU_SET_API_RVA))(ctx, group, slot, item_id);
    ((ctx_fn)(bias + PB_MYMENU_CTX_FINI_RVA))(ctx);
}

static void pb_mymenu_restore_and_arm(void) {
    if (g_pb_safe_mode_active || (g_cfg.flags & PB_CFG_MENU_QUARANTINED)) return;
    if (!(g_menu_mount_flags & PB_MENU_F_MYMENU_HOOKED)) return;
    if (__atomic_exchange_n(&g_pb_mymenu_restore_done, 1u, __ATOMIC_ACQ_REL)) return;

    u64 bias = g_req.app_bias;
    if (!bias) return;

    struct pb_mymenu_persist saved;
    int has_disk = pb_mymenu_load_disk(&saved);
    if (has_disk && saved.count > 0u) {
        __atomic_store_n(&g_pb_mymenu_restoring, 1u, __ATOMIC_RELEASE);
        for (u32 i = 0; i < saved.count; ++i) {
            u32 g = saved.entries[i].group;
            u32 target = saved.entries[i].slot;
            u32 row_id = saved.entries[i].row_id;
            if (pb_mymenu_live_contains(bias, row_id)) continue;

            u32 cur[7];
            u64 gbase = bias + PB_MYMENU_LIVE_BASE_RVA + (u64)g * PB_MYMENU_GROUP_STRIDE;
            int read_ok = 1;
            for (u32 s = 0; s < 7u; ++s) {
                cur[s] = PB_MYMENU_EMPTY_ID;
                if (pb_mem_read_safe(gbase + (u64)s * 4ULL, &cur[s], 4u) != 0) {
                    read_ok = 0;
                    break;
                }
            }
            if (!read_ok) continue;

            u32 used = 0u;
            while (used < 7u && cur[used] != PB_MYMENU_EMPTY_ID) ++used;
            if (used >= 7u) continue; /* group already full with stock items */

            u32 ins = target <= used ? target : used;
            u32 next[7];
            for (u32 s = 0; s < 7u; ++s) next[s] = cur[s];
            for (u32 s = 6u; s > ins; --s) next[s] = next[s - 1u];
            next[ins] = row_id;

            for (int s = 6; s >= (int)ins; --s) {
                if (next[s] != cur[s]) {
                    pb_mymenu_native_set_slot(bias, g, (u32)s, next[s]);
                }
            }
            g_pb_mymenu_restored_count++;
        }
        __atomic_store_n(&g_pb_mymenu_restoring, 0u, __ATOMIC_RELEASE);
        struct pb_mymenu_persist live;
        if (pb_mymenu_scan_live(bias, &live) == 0) {
            g_pb_mymenu_cache = live;
            g_pb_mymenu_cache_valid = 1u;
            g_pb_mymenu_saved_count = live.count;
        } else {
            g_pb_mymenu_cache = saved;
            g_pb_mymenu_cache_valid = 1u;
            g_pb_mymenu_saved_count = saved.count;
        }
    } else if (has_disk) {
        g_pb_mymenu_cache = saved;
        g_pb_mymenu_cache_valid = 1u;
        g_pb_mymenu_saved_count = saved.count;
    } else {
        struct pb_mymenu_persist live;
        if (pb_mymenu_scan_live(bias, &live) == 0) {
            g_pb_mymenu_cache = live;
            g_pb_mymenu_cache_valid = 1u;
            g_pb_mymenu_saved_count = live.count;
            if (live.count > 0u) pb_mymenu_save_disk(&live);
        }
    }
    __atomic_store_n(&g_pb_mymenu_sync_armed, 1u, __ATOMIC_RELEASE);
}

/* Runs from rep_boot_controller::open_screen() -> 0x22de254 during power-on boot,
 * BEFORE MenuModel (0x22e3410) constructs and BEFORE pb_menu_before_model_unlock()
 * inserts 0x600..0x603 into PB_ROW_MAP_HOLDER_RVA. Preserve PowerBox rows while
 * keeping exact stock Sony validation/pruning for every other My Menu item. */
static void pb_mymenu_prune_hook(void *accessor) {
    u64 bias = g_req.app_bias;
    typedef void (*orig_prune_fn)(void *);
    if (!accessor || !bias || (g_cfg.flags & PB_CFG_MENU_QUARANTINED)) {
        if (bias) ((orig_prune_fn)(bias + PB_MYMENU_PRUNE_ORIG_RVA))(accessor);
        return;
    }
    typedef u32 (*get_item_fn)(void *, u32, u32);
    typedef u32 (*remap_fn)(void *, u32);
    typedef u8 (*is_cont_fn)(void *, u32);
    typedef void *(*get_desc_fn)(void *, u32);
    typedef void (*del_item_fn)(void *, u32, u32);
    typedef u8 (*pred0_fn)(void);
    typedef u8 (*valid_fn)(void *);
    for (u32 group = 0; group < 6u; ++group) {
        for (int slot = 0; slot <= 6; ++slot) {
            const u8 *vt = *(const u8 * const *)accessor;
            get_item_fn get_item = 0;
            memcpy(&get_item, vt + 0x6F0u, sizeof(get_item));
            u32 id = get_item(accessor, group, (u32)slot);
            if (id == 0x820u || pb_is_pb_row(id)) continue;
            if (id == 0x167u || id == 0x168u) {
                vt = *(const u8 * const *)accessor;
                remap_fn remap = 0;
                memcpy(&remap, vt + 0x428u, sizeof(remap));
                id = remap(accessor, id);
            }
            vt = *(const u8 * const *)accessor;
            is_cont_fn is_cont = 0;
            memcpy(&is_cont, vt + 0x4C0u, sizeof(is_cont));
            u8 ok1 = 0, ok2 = 0;
            if (is_cont(accessor, id)) {
                vt = *(const u8 * const *)accessor;
                get_desc_fn get_cont = 0;
                memcpy(&get_cont, vt + 0x670u, sizeof(get_cont));
                void *c = get_cont(accessor, id);
                pred0_fn p0 = 0;
                memcpy(&p0, (const u8 *)c + 0x20u, sizeof(p0));
                ok1 = p0();
                vt = *(const u8 * const *)accessor;
                memcpy(&get_cont, vt + 0x670u, sizeof(get_cont));
                c = get_cont(accessor, id);
                ok2 = ((valid_fn)(bias + PB_MYMENU_IS_VALID_CONT_RVA))(c);
            } else {
                vt = *(const u8 * const *)accessor;
                get_desc_fn get_row = 0;
                memcpy(&get_row, vt + 0x10u, sizeof(get_row));
                void *r = get_row(accessor, id);
                pred0_fn p0 = 0;
                memcpy(&p0, (const u8 *)r + 0x60u, sizeof(p0));
                ok1 = p0();
                vt = *(const u8 * const *)accessor;
                memcpy(&get_row, vt + 0x10u, sizeof(get_row));
                r = get_row(accessor, id);
                ok2 = ((valid_fn)(bias + PB_MYMENU_IS_VALID_ROW_RVA))(r);
            }
            if (!(ok1 & ok2)) {
                vt = *(const u8 * const *)accessor;
                del_item_fn del_item = 0;
                memcpy(&del_item, vt + 0x6F8u, sizeof(del_item));
                del_item(accessor, group, (u32)slot);
                --slot;
            }
        }
    }
}

/* Runs from the native model constructor immediately before it releases its
 * model_lock and before the calling factory publishes the new model pointer. */
static void pb_menu_before_model_unlock(void *lock) {
    int mounted = 0;
    if (pb_menu_try_writer()) {
        if ((g_menu_mount_flags & PB_MENU_F_MODEL_HOOKED) && g_menu_mount_rc == -115 &&
            !(g_cfg.flags & PB_CFG_MENU_QUARANTINED)) {
            pb_ensure_dirs();
            long rc = pb_pnd_write(PB_MENU_PENDING_PATH, PB_PND_MENU_MOUNTING, 0, "pb.menu", "model_publish", 0);
            if (rc == 0) {
                rc = pb_menu_mount_native_body();
                long cleanup = pb_sc(SYS_UNLINKAT, AT_FDCWD, (long)PB_MENU_PENDING_PATH, 0, 0, 0, 0);
                if (rc == 0 && cleanup != 0 && cleanup != -2) rc = cleanup;
            }
            g_menu_mount_rc = rc == -116 ? -115 : rc;
            mounted = rc == 0;
        }
        pb_menu_release_writer();
    }
    typedef void (*unlock_fn)(void *);
    ((unlock_fn)(g_req.app_bias + PB_MODEL_UNLOCK_RVA))(lock);
    pb_mymenu_restore_and_arm();
    if (mounted) {
        if (g_cfg.flags & PB_CFG_MENU_RETRY) (void)pb_set_config_flag(PB_CFG_MENU_RETRY, 0);
        pb_menu_confirm_if_ready();
    }
}

static long pb_menu_mount_native(const char *phase, u32 streak, u32 next_state) {
    (void)phase;
    (void)streak;
    (void)next_state;
    if (!pb_menu_try_writer()) return -16;
    long rc = g_menu_mount_rc;
    if (g_cfg.flags & PB_CFG_MENU_QUARANTINED) {
        rc = -13;
    } else if (rc == -116 && !(g_menu_mount_flags & PB_MENU_F_MODEL_HOOKED)) {
        u64 bias = g_req.app_bias;
        rc = pb_menu_install_text_hook(bias, PB_MODEL_UNLOCK_CALL_RVA, PB_MODEL_UNLOCK_RVA,
                                       PB_MODEL_UNLOCK_TRAMP_RVA, (u64)pb_menu_before_model_unlock);
        if (rc == 0) {
            g_menu_mount_flags |= PB_MENU_F_MODEL_HOOKED;
            if (!(g_menu_mount_flags & PB_MENU_F_MYMENU_HOOKED)) {
                if (pb_menu_install_text_hook(bias, PB_MYMENU_PRUNE_CALL_RVA,
                                              PB_MYMENU_PRUNE_ORIG_RVA,
                                              PB_MYMENU_PRUNE_TRAMP_RVA,
                                              (u64)pb_mymenu_prune_hook) == 0) {
                    g_menu_mount_flags |= PB_MENU_F_MYMENU_HOOKED;
                }
            }
            if (!(g_menu_mount_flags & PB_MENU_F_MYMENU_WRITE_HOOKED)) {
                if (pb_menu_install_text_hook(bias, PB_MYMENU_SET_CALL_RVA,
                                              PB_MYMENU_SET_ORIG_RVA,
                                              PB_MYMENU_SET_TRAMP_RVA,
                                              (u64)pb_mymenu_set_hook) == 0 &&
                    pb_menu_install_text_hook(bias, PB_MYMENU_CLR_CALL_RVA,
                                              PB_MYMENU_CLR_ORIG_RVA,
                                              PB_MYMENU_CLR_TRAMP_RVA,
                                              (u64)pb_mymenu_clr_hook) == 0) {
                    g_menu_mount_flags |= PB_MENU_F_MYMENU_WRITE_HOOKED;
                }
            }
            rc = -115;  /* Publication is deferred to the native model lifecycle. */
        }
        g_menu_mount_rc = rc;
    }
    pb_menu_release_writer();
    return rc;
}
#else
static long pb_menu_mount_native(const char *phase, u32 streak, u32 next_state) {
    pb_pnd_save(PB_PND_MENU_MOUNTING, streak, "pb.menu", phase, 0);
    long rc = pb_menu_mount_native_body();
    pb_pnd_save(next_state, streak, 0, 0, 0);
    return rc;
}
#endif

#endif /* PB_MENU_BRIDGE_H */
