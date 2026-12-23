/* PowerBox Native PIC App: Custom 1..6 x 10-Slot Independent Creative Looks v3.2.22
 * (app_id: com.powerbox.c1_nc_trial).
 *
 * Target: ILCE-6700 FW 2.00 running frozen PowerBox Core 1.0.10 + FL23 + Looks 2.0.1.
 *
 * Step-1.1 6x10 Capabilities & Hard Invariants:
 *   1. ZERO firmware flash writes (flash_tx = none), PB_MODE_MANUAL, full two-phase
 *      race-free hot-stop (PB_OP_STOP reverts all 26 patched sites byte-exact and detaches
 *      all private dynamic ImageData bitmaps).
 *   2. Inside native menu "创意外观 -> 自订 1..6 -> 外观" (ALL 6 Custom slots):
 *      - Preserves all 10 stock base looks ST..SE (0..9) and seamlessly appends all
 *        currently installed & active PowerBox custom slots (up to 10 slots, empty slots
 *        skipped dynamically): ST..SE <-> [installed slot 1] <-> ... <-> [installed slot N] <-> ST.
 *      - Native Up/Down/Dial switching, synchronous presenter repaint (0x26541d8), and
 *        per-user preview requests. A converter observation is not a rendered frame.
 *      - Eight native controls share an atomic private record with their user binding.
 *      - Main vertical Creative Look list (0x2653934 -> 0x2a11e6c) natively displays each
 *        bound Custom 1..6 slot's "<short>(<name>)" label.
 *   3. Per-User Save Isolation + 6-Slot Private A/B CRC32 Persistence:
 *      - Unconditionally blocks any out-of-range (>= 10) write to Custom 1..6 base Backup
 *        keys (0x02cf0ccc..0x02cf0cd7), structurally preventing bootloops.
 *      - Blocks Backup writes for user u (0..5) while editing or bound to a custom slot;
 *        allows full native Sony saving when user u selects & confirms a stock look ST..SE.
 *      - Persists Custom 1..6 bindings (0=stock, 1..10=slot) in PowerBox-private A/B CRC32
 *        journal (bindings6.a / bindings6.b) with per-slot SHA-256 verification.
 *   4. Native 4-Stage CP LUT Imaging (cp_mode = 240..249):
 *      - Hooks AP->CP converter callsites 0x34fdeb0 (0x402f live) & 0x34f33d4 (bulk sync)
 *        (0 overlap with FL23 1.6.8).
 *      - For selector 10..15 (Custom 1..6), emits cp_mode = 240 + (slot - 1) ONLY when
 *        that slot is active in pb.clook.registry; stock ST..SE & FL2/FL3 untouched.
 */
#define PB_LOOK_CATALOG_READER 1
#include "pb_app.h"
#include "pb_freestanding.h"

#include "pb_json.h"
#include "pb_menu_hub.h"
#include "pb_look_format.h"
#include "pb_look_asset_caption.h"
#include "pb_clook_registry.h"
#include "pb_clook_row_icon.h"

#ifndef SYS_MKDIRAT
#define SYS_MKDIRAT  34
#endif
#ifndef SYS_UNLINKAT
#define SYS_UNLINKAT 35
#endif

/* ---- Verified ILCE-6700 FW 2.00 RVAs (appFw.original.so sha e65fd595...09b0ef3) ---- */
#define RVA_PTR_ON_OPEN          0x04d1a490ULL
#define RVA_PTR_ON_CLOSE         0x04d1a498ULL
#define RVA_PTR_ON_OK            0x04d1a4b0ULL
#define RVA_PTR_ON_CANCEL        0x04f134e8ULL
#define RVA_PTR_ON_UP            0x04ec4cb0ULL
#define RVA_PTR_ON_DOWN          0x04ef5208ULL
#define RVA_PTR_ON_DIAL_UP       0x04e6c648ULL
#define RVA_PTR_ON_DIAL_DOWN     0x04e75330ULL
#define RVA_PTR_ON_RIGHT         0x04eb56e8ULL
#define RVA_PTR_ON_LEFT          0x04e73830ULL
#define RVA_PTR_ON_DELETE        0x04efba48ULL
#define RVA_PTR_ROW_ICON_UTIL    0x04b4e350ULL /* menu::util vtable +0x770 */
#define RVA_PTR_ROW_ICON_CACHE   0x04b4ed40ULL /* menu::remote_util_cache vtable +0x770 */

#define RVA_FN_ON_OPEN           0x02a13e84ULL
#define RVA_FN_ON_CLOSE          0x02a13e0cULL
#define RVA_FN_ON_OK             0x02a122a8ULL
#define RVA_FN_ON_CANCEL         0x02a12300ULL
#define RVA_FN_ON_UP             0x02a143acULL
#define RVA_FN_ON_DOWN           0x02a1448cULL
#define RVA_FN_ON_DIAL_UP        0x02a1456cULL
#define RVA_FN_ON_DIAL_DOWN      0x02a145b0ULL
#define RVA_FN_ON_RIGHT          0x02a12370ULL
#define RVA_FN_ON_LEFT           0x02a1268cULL
#define RVA_FN_ON_DELETE         0x02a13d74ULL
#define RVA_FN_ROW_ICON_ORIG     0x022d300cULL /* get_custom_row_icon_id(util, vid, focused) */

/* Official Sony private dynamic image API in appFw.original.so .plt (non-persistent) */
#define RVA_PLT_IMG_SYS_GET      0x01769e60ULL /* libra::ImageData::sys_getImageData() */
#define RVA_PLT_IMG_CTOR         0x0176a330ULL /* libra::ImageData::ImageData() */
#define RVA_PLT_GFX_SYS_INT      0x0176a4a0ULL /* ux::core::GraphicsImage::sys_getInternalObject(void*) */
#define RVA_PLT_GRM_GET_SIZE     0x0176aaf0ULL /* GRM_bitmapGetSize(void*, u64*) */
#define RVA_PLT_RESMGR_CREATE    0x0176adb0ULL /* ux::resmgr::ResourceManager::createImage(param, img) */
#define RVA_PLT_IMG_GET_RES_ID   0x0176b5c0ULL /* libra::ImageData::getResID() */
#define RVA_PLT_BMP_UNLOCK       0x0176b990ULL /* BMP_WriteUnlockBits(void*) */
#define RVA_PLT_CREATE_PARAM     0x0176be70ULL /* libra::CreateImageParam::CreateImageParam(w, h, fmt) */
#define RVA_PLT_BMP_LOCK         0x0176c380ULL /* BMP_WriteLockBits(void*, int, void**) */
#define RVA_PLT_IMG_GET_H        0x0176c790ULL /* libra::ImageData::getHeight() */
#define RVA_PLT_IMG_DETACH       0x0176c940ULL /* libra::ImageData::detach() */
#define RVA_PLT_IMG_GET_W        0x0176ccb0ULL /* libra::ImageData::getWidth() */
#define C_UXC_BANK1_PATH         "/usr/share/app/image_01_32_IPSX.uxc"

#define RVA_FN_EXIT_EDITOR       0x02a12288ULL
#define RVA_FN_FOCUS_FIELD       0x02a12334ULL
#define RVA_FN_IS_INHIBITED      0x02a126e4ULL
#define RVA_FN_SELECTING_PTR     0x02a12110ULL
#define RVA_FN_VALUE_TO_SLOT     0x022deb34ULL
#define RVA_FN_LOOK_ARRAY        0x02f86848ULL
#define RVA_FN_SAT_STATUS        0x02f86974ULL /* sat_status[16] (stride 12, +8 = inhibited) */
#define RVA_BSS_C1_SAT_INH       0x08d62044ULL /* sat_status[10 + u].inhibited, stride 12 */
#define RVA_FN_SNAPSHOT_RESTORE  0x02d0d980ULL
#define RVA_RO_SNAPSHOT_LIST     0x0383d858ULL
#define RVA_FN_MODEL_LOCK        0x03137990ULL
#define RVA_FN_MODEL_UNLOCK      0x0313759cULL
#define RVA_FN_PARAM_DIRTY       0x02d0d52cULL
#define RVA_FN_UI_NOTIFY         0x02d0c930ULL
#define RVA_FN_PARAM_CALLBACK    0x0313573cULL /* request only, no display acknowledgement */

/* Live Custom 1..6 base look BSS RVAs: LOOK[10..15] */
#define RVA_BSS_C1_BASE          0x08d6172cULL /* LOOK[10 + u], stride 4 */
#define RVA_BSS_C1_OPT0          0x08d61bacULL /* opt[0..7][10], stride 0x100 */
#define RVA_BSS_C1_OPT_STRIDE    0x00000100ULL

/* Presenter callsites & widget accessors */
#define RVA_FN_PRESENTER_COMMIT  0x026541d8ULL /* scr7036_0030_presenter::update(this, flag) */
#define RVA_CALL_PRESENTER_UPD   0x0265424cULL /* bl 0x2a15c48 (editor presenter) */
#define RVA_FN_PRESENTER_UPD     0x02a15c48ULL
#define RVA_CALL_MAIN_LIST_UPD   0x02653934ULL /* bl 0x2a11e6c (main vertical list presenter) */
#define RVA_FN_MAIN_LIST_UPD     0x02a11e6cULL
#define RVA_FN_VIEW_STRING_ACC   0x0219f92cULL
#define RVA_FN_VIEW_ICON_ACC     0x02884ca0ULL

/* Backup worker callsites (disjoint from FL23 1.6.8) */
#define RVA_CALL_BACKUP_NORMAL   0x031ec78cULL /* bl 0x356eed0 */
#define RVA_FN_BACKUP_NORMAL     0x0356eed0ULL
#define RVA_CALL_BACKUP_MR       0x031ec6e0ULL /* bl 0x356eee8 */
#define RVA_FN_BACKUP_MR         0x0356eee8ULL

/* AP->CP Creative Look mode converter callsites (disjoint from FL23 1.6.8) */
#define RVA_CALL_CP_CONV_LIVE    0x034fdeb0ULL /* bl 0x34e55f0 in 0x34fde68 (0x402f live) */
#define RVA_CALL_CP_CONV_BULK    0x034f33d4ULL /* bl 0x34e55f0 in 0x34f33xx (bulk sync) */
#define RVA_FN_CP_CONVERT        0x034e55f0ULL

/* Shooting OSD Creative Look widget hook (view_creative_look::update_look_icon 0x1963bf4) */
#define RVA_CALL_SHOOT_ICON      0x01963d08ULL /* bl 0x1971c08 after stock rid lookup */
#define RVA_FN_VIEW_IMG_INIT     0x01971c08ULL

/* Unused RX trampoline cave slots (0x3783EC0..0x3783F1F) */
#define RVA_TRAMP_PRESENTER      0x03783ec0ULL
#define RVA_TRAMP_BACKUP_NORMAL  0x03783ed0ULL
#define RVA_TRAMP_BACKUP_MR      0x03783ee0ULL
#define RVA_TRAMP_CP_CONVERT     0x03783ef0ULL
#define RVA_TRAMP_MAIN_LIST      0x03783f00ULL
#define RVA_TRAMP_SHOOT_ICON     0x03783f10ULL

#define C_USER_FIRST_VID         0x06b5u /* Custom 1..6 selecting_value_id: 0x6b5..0x6ba */
#define C_USER_COUNT             6u
#define C_SLOT_FIRST_SEL         10u     /* Custom 1..6 selector index: 10..15 */
#define C_STOCK_COUNT            10u     /* ST(0)..SE(9) */
#define C_MAX_SLOTS              10u     /* PowerBox custom slots 1..10 */

#define C_LOOKS_DIR              "/setting/pb/assets/com.powerbox.looks"
#define C_BIND_DIR               "/setting/pb/assets/com.powerbox.c1_nc_trial"
#define C_BIND_FILE_A            "/setting/pb/assets/com.powerbox.c1_nc_trial/bindings6.a"
#define C_BIND_FILE_B            "/setting/pb/assets/com.powerbox.c1_nc_trial/bindings6.b"
#define C_BIND_LEGACY_A          "/setting/pb/assets/com.powerbox.c1_nc_trial/bind.a"
#define C_BIND_LEGACY_B          "/setting/pb/assets/com.powerbox.c1_nc_trial/bind.b"
#define C_BIND_MAGIC             0x36434e50u /* "PNC6" */

#define C_TRAMP_COUNT            6u
#define C_HOOK_COUNT             20u /* 7 RX BL + 13 PT_GNU_RELRO */

/* v1 has a 64-byte prefix + CRC. v2 keeps that prefix, uses the two
 * reserved bytes for version/mask, then six signed rows and one CRC. */
struct c6_row { signed char v[8]; };
static int row_valid(const struct c6_row *row) {
    static const signed char lo[8] = {-9,-9,-9,0,-9,0,1,0};
    static const signed char hi[8] = { 9, 9, 9,9, 9,9,5,9};
    for (u32 i=0; i<8; ++i)
        if (row->v[i]<lo[i] || row->v[i]>hi[i]) return 0;
    return 1;
}
struct c6_bind_rec {
    u32 magic;
    u32 seq;
    u8  user_slot[C_USER_COUNT];        /* 0=stock, 1..10=PowerBox slot */
    u8  version, tuned;
    u8  slot_sha8[C_USER_COUNT][8];     /* first 8B of SHA-256 of bound .pblook */
    struct c6_row rows[C_USER_COUNT];
    u32 crc32;
};
_Static_assert(sizeof(struct c6_bind_rec) == 116u, "6-user bind record layout");

struct c6_slot_info {
    u8   valid;
    u8   slot_num;        /* 1..10 */
    u8   cp_mode;         /* 240..249 */
    u8   catalog_icon;
    u8   legacy_glyph; /* index + 1, zero = unknown or v2 */
    u8   sha8[8];
    struct pb_look_caption caption;
    char field_label[32]; /* "外观 · <short>" */
};

struct c6_row_sprite {
    u8  allocated;
    u8  valid;
    u8  slot;
    u8  kind;
    u32 stock_id;
    u32 res_id;
    u32 icon_crc;
    u64 img_data[2]; /* 16-byte libra::ImageData handle */
};

struct c6_state {
    u64 bias;
    u64 boot_generation;
    const struct pb_host_api *host;
    u32 hooks_installed;
    u32 slot_mask;                      /* bit s = slot (s+1) valid on disk */
    u32 slot_count;
    struct c6_slot_info slots[C_MAX_SLOTS];

    /* Editor session state (UI thread) */
    u32 editor_open;
    u32 editor_user;                    /* 0..5 (Custom 1..6) */
    u32 draft_slot;                     /* 0=stock, 1..10=currently hovered custom slot */
    u32 pre_open_slot;                  /* snapshot of committed_slot[editor_user] at onOpen */
    u32 committed_slot[C_USER_COUNT];   /* 0=stock, 1..10=bound custom slot for Custom 1..6 */

    /* Persistence telemetry */
    struct c6_bind_rec saved;  /* retain non-target rows even for missing assets */
    struct c6_row stock[C_USER_COUNT];
    u32 applied;
    u32 model_errors;
    u32 outer_registered, short_registered, outer_calls, outer_hits, reconciled;
#if PB_C6_KEEP_PARENT
    u32 last_parent_resource;
#endif
    u32 initial_list_user, initial_list_requests, initial_view_requests; /* user+1, zero when consumed */
    u32 opened_base, preview_base, discarded, base_restores, sat_steps;
    struct c6_row opened_row;
    int opened_valid;
    u32 persist_seq;
    u32 persist_writes;
    u32 persist_errors;

    /* Live UI & CP counters */
    void *last_presenter;
    u32 last_pres_vid;
    u32 direct_repaint_count;
    u32 live_cp_sync_count;
    u32 preview_requests;
    u32 preview_conversions;
    u32 adjustment_field;
    u32 adjustment_inputs, inputs_at_open;
    u32 audition_dirty;
    u32 enter_custom_count;
    u32 step_custom_count;
    u32 exit_custom_count;
    u32 commit_custom_count;
    u32 commit_stock_count;
    u32 cancel_count;
    u32 paint_custom_count;
    u32 paint_stock_count;
    u32 paint_main_custom_count;
    u32 cp_custom_emitted_count;
    u32 cp_stock_forwarded_count;
    u32 blocked_backup_normal;
    u32 blocked_backup_mr;
    u32 out_of_range_blocked;
    u32 other_backup_forwarded;
    u8  restore_base[C_USER_COUNT];
    u32 restore_base_normal_mask;
    u32 restore_base_mr_mask;
    u32 restore_base_forwarded;
    u32 init_c1_base;

    /* Per-row private dynamic icon cache (UI-thread lazy creation, zero global UXD edits) */
    u32 icon_lock;
    u32 row_icon_queries;
    u32 row_icon_hits;
    u32 row_icon_created;
    u32 row_icon_skips;
    u32 row_icon_errors;
    int row_icon_last_err;
    u32 row_icon_bmp_bytes;
    u32 shoot_icon_queries;
    u32 shoot_icon_hits;
    u32 shoot_icon_created;
    u32 shoot_icon_errors;
    int shoot_icon_last_err;
    u32 shoot_icon_bmp_bytes;
    struct c6_row_sprite row_sprites[C_USER_COUNT][2];
    struct c6_row_sprite shoot_sprites[C_USER_COUNT][2];
    struct c6_row_sprite draft_sprite;
    u32 sat_unblocked_mask;             /* bit u = sat_status[10+u].inhibited cleared for custom slot */

    struct pb_patch_record tramps[C_TRAMP_COUNT];
    struct pb_patch_record hooks[C_HOOK_COUNT];
};

static struct c6_state g_c6;
static u8 g_slot_buf[16384];
static u8 g_icon_enc[4096];
static u8 g_icon_orig[PB_ROW_SPRITE_BYTES];
static u8 g_icon_out[PB_ROW_SPRITE_BYTES];
static u8 g_icon_table[PB_ROW_TABLE_BYTES];

static u32 encode_bl(u64 from_rva, u64 to_rva) {
    i64 delta = (i64)to_rva - (i64)from_rva;
    return 0x94000000u | ((u32)(delta >> 2) & 0x03ffffffu);
}

static void build_tramp16(u8 out[16], u64 target_va) {
    u32 ins0 = 0x58000050u; /* ldr x16, .+8 */
    u32 ins1 = 0xd61f0200u; /* br x16 */
    memcpy(out + 0u, &ins0, 4u);
    memcpy(out + 4u, &ins1, 4u);
    memcpy(out + 8u, &target_va, 8u);
}

static void sleep_ms(u32 ms) {
    long ts[2];
    ts[0] = (long)(ms / 1000u);
    ts[1] = (long)(ms % 1000u) * 1000000L;
    (void)pb_sc(101 /* nanosleep */, (long)ts, 0, 0, 0, 0, 0);
}

static int vid_to_custom_user(u32 vid) {
    if (vid >= C_USER_FIRST_VID && vid < C_USER_FIRST_VID + C_USER_COUNT) {
        return (int)(vid - C_USER_FIRST_VID);
    }
    return -1;
}

static void format_slot_path(char out[128], u32 slot_1_to_10) {
    struct pb_buf b;
    jb_init(&b, out, 128u);
    jb_str(&b, C_LOOKS_DIR "/slot");
    if (slot_1_to_10 < 10u) jb_str(&b, "0");
    jb_u64(&b, slot_1_to_10);
    jb_str(&b, ".pblook");
}

static int is_our_label_ptr(const char *p) {
    if (!p) return 0;
    const u8 *lo = (const u8 *)&g_c6.slots[0];
    const u8 *hi = (const u8 *)&g_c6.slots[C_MAX_SLOTS];
    const u8 *cp = (const u8 *)p;
    return (cp >= lo && cp < hi) ? 1 : 0;
}

/* ---- Dynamic 10-Slot Discovery & Live Registry Readiness ---- */
static int c6_looks_slot_cp_ready(u32 slot_1_to_10) {
    if (slot_1_to_10 < 1u || slot_1_to_10 > C_MAX_SLOTS) return 0;
    u32 idx = slot_1_to_10 - 1u;
    if (!g_c6.slots[idx].valid) return 0;
    const struct pb_host_api *host = g_c6.host;
    if (!host || !host->service_query) return 0;
    const struct pb_clook_registry *reg = (const struct pb_clook_registry *)
        host->service_query(PB_CLOOK_REG_SERVICE_NAME, PB_CLOOK_REG_SERVICE_VER);
    if (!reg || reg->version != PB_CLOOK_REG_SERVICE_VER) return 0;
    const struct pb_clook_reg_entry *e = pb_clook_reg_lookup(reg, (u8)(PB_CLOOK_CUSTOM_FIRST + idx));
    if (!e || e->owner_kind != PB_CLOOK_OWNER_CUSTOM ||
        e->cp_mode != (u8)(PB_CLOOK_CP_MODE_BASE + idx)) {
        return 0;
    }
    return (e->flags & PB_CLOOK_SLOT_F_ACTIVE) ? 1 : 0;
}

/* 26 x 19 grayscale, no user number, focus color or modification star.
 * The stock list owns all three. Legacy bindings use PB even if an old
 * file contains a placeholder bitmap. Only v2 files opt into custom art. */
#include "pb_photo_asset.h"

static void c6_pb_mask(u8 *out) {
    static const u8 letters[2][7]={{30,17,17,30,16,16,16},{30,17,17,30,17,17,30}};
    memset(out,0,PB_LOOK_ICON_BYTES);
    for (u32 x=1;x<25;++x) out[x]=out[18*26+x]=180;
    for (u32 y=1;y<18;++y) out[26*y]=out[26*y+25]=180;
    for (u32 k=0;k<2;++k) for (u32 y=0;y<14;++y) for (u32 x=0;x<10;++x)
        if (letters[k][y/2] & (16u>>(x/2))) out[(2+y)*26+2+k*12+x]=255;
}

/* The owner receives copies only, never pointers into a module or a recycled
 * widget. Zero = leave stock unchanged. No writes to the global image bank. */
static u32 c6_slot_icon(u32 slot,u8 *out) {
    if (!c6_looks_slot_cp_ready(slot)) return 0;
    if (g_c6.slots[slot-1].catalog_icon) {
        const struct pb_clook_registry *reg=g_c6.host->service_query(
            PB_CLOOK_REG_SERVICE_NAME,PB_CLOOK_REG_SERVICE_VER);
        if (!reg || reg->version!=PB_CLOOK_REG_SERVICE_VER) return 0;
        const struct pb_clook_reg_entry *e=pb_clook_reg_lookup(reg,(u8)(PB_CLOOK_CUSTOM_FIRST+slot-1));
        if (!e || !(e->flags & PB_CLOOK_SLOT_F_CUSTOM_ICON) ||
            e->owner_kind!=PB_CLOOK_OWNER_CUSTOM || e->cp_mode!=PB_CLOOK_CP_MODE_BASE+slot-1 ||
            !(e->flags & PB_CLOOK_SLOT_F_ACTIVE) ||
            !pb_streq(e->short_label,g_c6.slots[slot-1].caption.short_label,8)) return 0;
        memcpy(out,e->icon_mask,PB_LOOK_ICON_BYTES);
        return 2;
    }
    const u32 idx=g_c6.slots[slot-1].legacy_glyph;
    if (idx && idx<=sizeof(c6_legacy)/sizeof(c6_legacy[0])) {
        const u8 *ink=c6_legacy[idx-1].ink;
        for (u32 i=0; i<PB_LOOK_ICON_BYTES; ++i)
            out[i]=((ink[i>>3]>>(i&7))&1u) ? 255 : 0;
        return 2;
    }
    c6_pb_mask(out);
    return 1;
}

static u32 c6_row_icon(u32 user,u8 *out) {
    if (user>=C_USER_COUNT || !g_c6.hooks_installed) return 0;
    return c6_slot_icon(__atomic_load_n(&g_c6.committed_slot[user],__ATOMIC_ACQUIRE),out);
}

static u32 c6_active_slot_mask(void) {
    u32 m = 0u;
    for (u32 s = 1u; s <= C_MAX_SLOTS; ++s) {
        if (c6_looks_slot_cp_ready(s)) m |= (1u << (s - 1u));
    }
    return m;
}

static u32 c6_first_active_slot(void) {
    for (u32 s = 1u; s <= C_MAX_SLOTS; ++s) {
        if (c6_looks_slot_cp_ready(s)) return s;
    }
    return 0u;
}

static u32 c6_last_active_slot(void) {
    for (u32 s = C_MAX_SLOTS; s >= 1u; --s) {
        if (c6_looks_slot_cp_ready(s)) return s;
    }
    return 0u;
}

static u32 c6_next_active_slot(u32 cur_slot) {
    for (u32 s = cur_slot + 1u; s <= C_MAX_SLOTS; ++s) {
        if (c6_looks_slot_cp_ready(s)) return s;
    }
    return 0u; /* wrapped past last custom slot -> return to ST(0) */
}

static u32 c6_prev_active_slot(u32 cur_slot) {
    if (cur_slot <= 1u) return 0u;
    for (u32 s = cur_slot - 1u; s >= 1u; --s) {
        if (c6_looks_slot_cp_ready(s)) return s;
    }
    return 0u; /* wrapped before first custom slot -> return to SE(9) */
}

static void c6_photo_on_slot_loaded(u32 slot_1_to_10, const u8 *file_bytes, u32 n, const u8 sha32[32]);
static void c6_scan_disk_slots(void) {
    u32 mask = 0u;
    u32 count = 0u;
    for (u32 idx = 0u; idx < C_MAX_SLOTS; ++idx) {
        u32 slot = idx + 1u;
        struct c6_slot_info *si = &g_c6.slots[idx];
        memset(si, 0, sizeof(*si));
        char path[128];
        format_slot_path(path, slot);
        u64 got = 0u;
        if (pb_read_all(path, g_slot_buf, sizeof(g_slot_buf), &got) != 0 || got < 64u) continue;
        const struct pb_look_file_hdr *hdr = 0;
        const struct pb_look_meta *meta = 0;
        if (pb_look_validate(g_slot_buf, (size_t)got, &hdr, &meta, 0, 0) != 0 || !meta) continue;

        u8 full_sha[32];
        SHA256 ctx;
        sha_init(&ctx);
        sha_add(&ctx, g_slot_buf, (u32)got);
        sha_end(&ctx, full_sha);

        si->valid = 1u;
        si->catalog_icon = hdr->version == PB_LOOK_CATALOG_VER;
        if (!si->catalog_icon) {
            for (u32 k=0; k<sizeof(c6_legacy)/sizeof(c6_legacy[0]); ++k) {
                if (pb_memeq(full_sha,c6_legacy[k].digest,32u)) {
                    si->legacy_glyph=(u8)(k+1);
                    break;
                }
            }
        }
        si->slot_num = (u8)slot;
        si->cp_mode = (u8)(PB_CLOOK_CP_MODE_BASE + idx);
        memcpy(si->sha8, full_sha, 8u);

        pb_look_caption_init(&si->caption,meta,full_sha,slot);
        c6_photo_on_slot_loaded(slot, g_slot_buf, (u32)got, full_sha);

        /* Field label: "外观 · #<slot> <short>" */
        {
            struct pb_buf fb;
            jb_init(&fb, si->field_label, sizeof(si->field_label));
            jb_str(&fb, "外观 · #");
            jb_u64(&fb, slot);
            jb_str(&fb, " ");
            jb_str(&fb, si->caption.short_label);
        }

        mask |= (1u << idx);
        ++count;
    }
    g_c6.slot_mask = mask;
    g_c6.slot_count = count;
}

/* ---- 6-User Private A/B CRC32 Persistence ---- */
static int bind6_read(const char *path, struct c6_bind_rec *r, u32 odd) {
    u64 n=0;
    memset(r,0,sizeof(*r));
    if (pb_read_all(path,(u8 *)r,sizeof(*r),&n) || (n!=68 && n!=sizeof(*r)) ||
        r->magic!=C_BIND_MAGIC || !r->seq || (r->seq&1u)!=odd) return 0;
    u32 crc;
    memcpy(&crc, (u8 *)r+n-4,4);
    if (crc!=pb_look_crc32((const u8 *)r,n-4)) return 0;
    if (n==68) {
        if (r->version || r->tuned) return 0;
        memset(r->rows,0,sizeof(r->rows));
    } else if (r->version!=2 || (r->tuned & ~63u)) return 0;
    for (u32 u=0; u<C_USER_COUNT; ++u) {
        if (r->user_slot[u]>C_MAX_SLOTS) return 0;
        if ((r->tuned&(1u<<u)) && (!r->user_slot[u] || !row_valid(&r->rows[u]))) return 0;
    }
    return 1;
}

static void bind6_load_ab(void) {
    struct c6_bind_rec ra, rb;
    int a_ok=bind6_read(C_BIND_FILE_A,&ra,1), b_ok=bind6_read(C_BIND_FILE_B,&rb,0);
    const struct c6_bind_rec *pick = 0;
    if (a_ok && b_ok) pick = (ra.seq > rb.seq) ? &ra : &rb;
    else if (a_ok)    pick = &ra;
    else if (b_ok)    pick = &rb;
    if (!pick) return;

    memcpy(&g_c6.saved,pick,sizeof(*pick));
    g_c6.persist_seq = pick->seq;
    for (u32 u = 0u; u < C_USER_COUNT; ++u) {
        u32 sl = pick->user_slot[u];
        if (sl >= 1u && sl <= C_MAX_SLOTS) {
            const struct c6_slot_info *si = &g_c6.slots[sl - 1u];
            if (si->valid && pb_memeq(si->sha8, pick->slot_sha8[u], 8u)) {
                g_c6.committed_slot[u] = sl;
            }
        }
    }
}

static int bind6_save_ab(u32 user_u, u32 new_slot, const struct c6_row *values) {
    static const char *const dirs[3] = {
        "/setting/pb",
        "/setting/pb/assets",
        C_BIND_DIR,
    };
    for (u32 i = 0u; i < 3u; ++i) {
        (void)pb_sc(SYS_MKDIRAT, AT_FDCWD, (long)dirs[i], 0755, 0, 0, 0);
    }
    struct c6_bind_rec rec;
    memcpy(&rec,&g_c6.saved,sizeof(rec));
    u32 next_seq=g_c6.persist_seq+1u;
    if (!next_seq || user_u>=C_USER_COUNT || new_slot>C_MAX_SLOTS ||
        (new_slot && (!g_c6.slots[new_slot-1].valid || !values || !row_valid(values)))) {
        ++g_c6.persist_errors;
        return -22;
    }
    rec.magic=C_BIND_MAGIC;
    rec.version=2;
    rec.seq=next_seq;
    rec.user_slot[user_u]=(u8)new_slot;
    rec.tuned &= ~(1u<<user_u);
    memset(rec.slot_sha8[user_u],0,8);
    memset(&rec.rows[user_u],0,sizeof(struct c6_row));
    if (new_slot) {
        memcpy(rec.slot_sha8[user_u],g_c6.slots[new_slot-1].sha8,8);
        memcpy(&rec.rows[user_u],values,sizeof(*values));
        rec.tuned |= 1u<<user_u;
    }
    rec.crc32 = pb_look_crc32((const u8 *)&rec,sizeof(rec)-4);
    const char *path = (next_seq & 1u) ? C_BIND_FILE_A : C_BIND_FILE_B;
    if (pb_write_sync(path, (const u8 *)&rec, sizeof(rec)) != 0) {
        __atomic_fetch_add(&g_c6.persist_errors, 1u, __ATOMIC_RELAXED);
        return -5;
    }
    struct c6_bind_rec rb;
    memset(&rb, 0, sizeof(rb));
    u64 got = 0u;
    if (pb_read_all(path, (u8 *)&rb, sizeof(rb), &got) != 0 || got != sizeof(rb) ||
        !pb_memeq((const u8 *)&rb, (const u8 *)&rec, sizeof(rec))) {
        __atomic_fetch_add(&g_c6.persist_errors, 1u, __ATOMIC_RELAXED);
        return -5;
    }
    memcpy(&g_c6.saved,&rec,sizeof(rec));
    g_c6.persist_seq = next_seq;
    __atomic_fetch_add(&g_c6.persist_writes, 1u, __ATOMIC_RELAXED);
    return 0;
}

static void bind6_cleanup_files(void) {
    (void)pb_sc(SYS_UNLINKAT, AT_FDCWD, (long)C_BIND_FILE_A, 0, 0, 0, 0);
    (void)pb_sc(SYS_UNLINKAT, AT_FDCWD, (long)C_BIND_FILE_B, 0, 0, 0, 0);
    (void)pb_sc(SYS_UNLINKAT, AT_FDCWD, (long)C_BIND_LEGACY_A, 0, 0, 0, 0);
    (void)pb_sc(SYS_UNLINKAT, AT_FDCWD, (long)C_BIND_LEGACY_B, 0, 0, 0, 0);
}

/* ---- Sony Native Helper Wrappers ---- */
static u32 c6_read_selecting_value_id(void) {
    typedef u32 *(*sel_ptr_fn)(void);
    u32 *p = ((sel_ptr_fn)(g_c6.bias + RVA_FN_SELECTING_PTR))();
    return p ? *p : 0u;
}

static u32 c6_read_selecting_slot(void) {
    typedef u32 (*v2s_fn)(u32);
    return ((v2s_fn)(g_c6.bias + RVA_FN_VALUE_TO_SLOT))(c6_read_selecting_value_id());
}

static u32 c6_read_base_locked(u32 user_u) {
    u8 lk[32];
    memset(lk, 0, sizeof(lk));
    typedef void (*lock_fn)(void *);
    typedef u32 *(*look_arr_fn)(void);
    ((lock_fn)(g_c6.bias + RVA_FN_MODEL_LOCK))(lk);
    u32 *arr = ((look_arr_fn)(g_c6.bias + RVA_FN_LOOK_ARRAY))();
    u32 base = arr ? arr[C_SLOT_FIRST_SEL + user_u] : 0xffffffffu;
    ((lock_fn)(g_c6.bias + RVA_FN_MODEL_UNLOCK))(lk);
    return base;
}

/* Eight existing Creative Look option arrays, indexed by Custom 1..6.
 * All live values are signed words. Never narrow before validating. No
 * Backup setters. A temporary row is removed before Sony snapshots it. */
static int c6_row_exchange(u32 u, struct c6_row *read, const struct c6_row *write,
                           const struct c6_row *expected) {
    if (u>=C_USER_COUNT || !read || (write && !row_valid(write))) return 0;
    typedef void (*lock_fn)(void *);
    u8 lk[32]={0};
    ((lock_fn)(g_c6.bias + RVA_FN_MODEL_LOCK))(lk);
    int ok=1;
    for (u32 i=0;i<8;++i) {
        int value=*(const int *)(g_c6.bias+RVA_BSS_C1_OPT0+i*RVA_BSS_C1_OPT_STRIDE+u*4u);
        if (value < -9 || value>9) {ok=0; break;}
        read->v[i]=(signed char)value;
    }
    ok=ok && row_valid(read) && (!expected || pb_memeq((const u8 *)read,(const u8 *)expected,sizeof(*expected)));
    if (ok && write) {
        for (u32 i=0;i<8;++i)
            *(int *)(g_c6.bias+RVA_BSS_C1_OPT0+i*RVA_BSS_C1_OPT_STRIDE+u*4u)=write->v[i];
    }
    ((lock_fn)(g_c6.bias + RVA_FN_MODEL_UNLOCK))(lk);
    if (!ok) ++g_c6.model_errors;
    return ok;
}

static void c6_release_row(u32 u) {
    if (u>=C_USER_COUNT || !(g_c6.applied&(1u<<u))) return;
    struct c6_row tmp;
    /* Do not overwrite a subsequently changed stock or recalled preset. */
    c6_row_exchange(u,&tmp,&g_c6.stock[u],&g_c6.saved.rows[u]);
    g_c6.applied &= ~(1u<<u);
}

static void c6_apply_saved(u32 u, u32 slot, int draft, const struct c6_row *opening) {
    if (u>=C_USER_COUNT || !slot || slot!=g_c6.committed_slot[u] ||
        !(g_c6.saved.tuned&(1u<<u)) || !c6_looks_slot_cp_ready(slot) ||
        (g_c6.applied&(1u<<u))) return;
    struct c6_row tmp;
    if (!c6_row_exchange(u,&tmp,&g_c6.saved.rows[u],0)) return;
    if (draft) g_c6.audition_dirty=1;
    else {
        /* Native cancel may defer restoring its snapshot. The live row
         * can still be our audition, even if the base already matches. */
        memcpy(&g_c6.stock[u],opening ? opening : &tmp,sizeof(tmp));
        g_c6.applied |= 1u<<u;
    }
}

static void c6_resume_binding(u32 u, u32 slot) {
    if (u>=C_USER_COUNT || !slot) return;
    if (!g_c6.opened_valid || g_c6.editor_user!=u ||
        g_c6.opened_base>=C_STOCK_COUNT || c6_read_base_locked(u)!=g_c6.opened_base ||
        c6_read_selecting_value_id()!=C_USER_FIRST_VID+u) return;
    c6_apply_saved(u,slot,0,&g_c6.opened_row);
}

/* Never replace a row recalled by another mode. Reconcile only an exact
 * return to the pre-edit snapshot, after the original controller returns. */
static void c6_reconcile(u32 u) {
    if (u>=C_USER_COUNT || g_c6.editor_open || !(g_c6.applied&(1u<<u))) return;
    const struct c6_row *saved=&g_c6.saved.rows[u];
    struct c6_row row;
    if (!c6_row_exchange(u,&row,0,0) ||
        pb_memeq((const u8 *)&row,(const u8 *)saved,8) ||
        !pb_memeq((const u8 *)&row,(const u8 *)&g_c6.stock[u],8) ||
        !c6_looks_slot_cp_ready(g_c6.committed_slot[u])) return;
    if (c6_row_exchange(u,&row,saved,&g_c6.stock[u])) ++g_c6.reconciled;
}

/* Parent text via the existing menu hub. Match the localized Creative Look
 * row and the exact localized caption of the current underlying Sony look.
 * Do not replace the other app's generic 0x530 entry or its radio client. */
/* The v2 hub matches exact title/value before dispatching. Use a separate
 * private registration key for the same parent's abbreviated resource. */
#define C6_ROW_ID 0x197u
#define C6_SHORT_KEY 0xC6000197u
static const u32 c6_short[10]={0x21c658e,0x21c6654,0x21c6434,0x21c687b,0x21c689a,
                                0x21c6cc9,0x21c6857,0x21c6961,0x21c65f8,0x21c658a};
#define C6_TITLE 0x021c62dcu
static const u32 c6_names[10]={0x21c71eb,0x21c718e,0x21c7172,0x21c71bc,0x21c70dd,
                               0x21c725d,0x21c7129,0x21c70fb,0x21c71a2,0x21c7273};
#include "pb_c6_parent_caption.h"
/* Runtime main selection, distinct from the editor's transient field ID.
 * Same read-only model as audit_creative_look_app_extension.SELECTOR.
 * Never infer the selected user from SH or a previously visited list row. */
static int c6_main_user(void) {
    u32 active=0;
    const struct pb_host_api *h=g_c6.host;
    if (!h || !h->mem_read_safe ||
        h->mem_read_safe(h->app_bias+0x08d37d30ULL,&active,sizeof(active)) ||
        active<C_SLOT_FIRST_SEL || active>=C_SLOT_FIRST_SEL+C_USER_COUNT) return -1;
    return (int)(active-C_SLOT_FIRST_SEL);
}
static const char *c6_outer_text(u32 title,u32 value,void *ctx) {
    if (title!=C6_TITLE || ctx!=&g_c6 || !g_c6.hooks_installed) return 0;
    ++g_c6.outer_calls;
    int u=c6_main_user();
    if (u<0) return 0;
    u32 base=*(const u32 *)(g_c6.bias+RVA_BSS_C1_BASE+4u*u);
    u32 slot=__atomic_load_n(&g_c6.committed_slot[u],__ATOMIC_ACQUIRE);
    if (base>=C_STOCK_COUNT || (value!=c6_names[base] && value!=c6_short[base]) || !c6_looks_slot_cp_ready(slot)) return 0;
    ++g_c6.outer_hits;
    c6_remember_parent(value);
    return pb_look_caption_text(g_c6.host,&g_c6.slots[slot-1].caption);
}
static void c6_outer_register(int u) {
    if (u<0 || u>=6 || !g_c6.committed_slot[u] || !g_c6.host->service_query) return;
    u32 base=*(const u32 *)(g_c6.bias+RVA_BSS_C1_BASE+4u*u);
    if (base>=C_STOCK_COUNT) return;
    const struct pb_menu_hub_service *hub=g_c6.host->service_query("pb.menu_hub",PB_MENU_HUB_VERSION);
    if (!hub || hub->version!=PB_MENU_HUB_VERSION || !hub->register_text_client ||
        !hub->unregister_text_client) return;
#if PB_C6_KEEP_PARENT
    u32 primary, alternate;
    c6_parent_pair(base,&primary,&alternate);
    if (!hub->register_text_client(C6_SHORT_KEY,C6_TITLE,alternate,0,c6_outer_text,&g_c6))
        g_c6.short_registered=1;
    if (!hub->register_text_client(C6_ROW_ID,C6_TITLE,primary,0,c6_outer_text,&g_c6))
        g_c6.outer_registered=1;
#else
    if (!hub->register_text_client(C6_SHORT_KEY,C6_TITLE,c6_short[base],0,c6_outer_text,&g_c6))
        g_c6.short_registered=1;
    if (!hub->register_text_client(C6_ROW_ID,C6_TITLE,c6_names[base],0,c6_outer_text,&g_c6))
        g_c6.outer_registered=1;
#endif
}
static int c6_outer_release(void) {
    if (!g_c6.outer_registered && !g_c6.short_registered) return 1;
    const struct pb_menu_hub_service *hub=g_c6.host->service_query("pb.menu_hub",PB_MENU_HUB_VERSION);
    if (!hub || hub->version!=PB_MENU_HUB_VERSION || !hub->unregister_text_client) return 0;
    if (g_c6.short_registered && hub->unregister_text_client(C6_SHORT_KEY)) return 0;
    g_c6.short_registered=0;
    if (g_c6.outer_registered && hub->unregister_text_client(C6_ROW_ID)) return 0;
    g_c6.outer_registered=0;
    return 1;
}

/* Sony disables saturation for BW(8)/SE(9) via sat_status[10+u].inhibited
 * (RVA_FN_SAT_STATUS + (10+u)*12 + 8), NOT by re-reading LOOK[10+u] at paint
 * time. Clear that model byte ONLY while Custom u is on an active PowerBox
 * slot and its underlying stock base is monochrome (8/9), preserving stock
 * BW/SE limits and non-monochrome inhibitions (e.g. Picture Profile). */
static void c6_sat_inhibit_sync(u32 u, int want_color, int ui_notify) {
    if (u >= C_USER_COUNT || !g_c6.hooks_installed) return;
    u8 lk[32] = {0};
    typedef void (*lock_fn)(void *);
    typedef u32 *(*look_arr_fn)(void);
    typedef u8  *(*sat_st_fn)(void);
    typedef void (*dirty_fn)(u32);
    typedef void (*notify_fn)(u32);
    int changed = 0;

    ((lock_fn)(g_c6.bias + RVA_FN_MODEL_LOCK))(lk);
    u32 *arr = ((look_arr_fn)(g_c6.bias + RVA_FN_LOOK_ARRAY))();
    u8  *st  = ((sat_st_fn)(g_c6.bias + RVA_FN_SAT_STATUS))();
    if (arr && st) {
        u32 base = arr[C_SLOT_FIRST_SEL + u];
        u8 *inh = st + (C_SLOT_FIRST_SEL + u) * 12u + 8u;
        /* Own only the stock 1 -> 0 transition. A pre-existing zero is
         * not ours to re-disable, even after repeated presenter updates. */
        if (want_color && (base == 8u || base == 9u)) {
            if (*inh == 1u) {
                *inh = 0u;
                g_c6.sat_unblocked_mask |= (1u << u);
                if (ui_notify) ((dirty_fn)(g_c6.bias + RVA_FN_PARAM_DIRTY))(0x0f21u + u);
                changed = 1;
            }
        } else if (g_c6.sat_unblocked_mask & (1u << u)) {
            g_c6.sat_unblocked_mask &= ~(1u << u);
            if ((base == 8u || base == 9u) && *inh == 0u) {
                *inh = 1u;
                if (ui_notify) ((dirty_fn)(g_c6.bias + RVA_FN_PARAM_DIRTY))(0x0f21u + u);
                changed = 1;
            }
        }
    }
    ((lock_fn)(g_c6.bias + RVA_FN_MODEL_UNLOCK))(lk);
    if (changed && ui_notify) {
        ((notify_fn)(g_c6.bias + RVA_FN_UI_NOTIFY))(0x0f17u);
    }
}

static void c6_trigger_native_repaint(void) {
    void *pres = __atomic_load_n(&g_c6.last_presenter, __ATOMIC_ACQUIRE);
    if (pres) {
        typedef void (*commit_fn)(void *, u32);
        __atomic_fetch_add(&g_c6.direct_repaint_count, 1u, __ATOMIC_RELAXED);
        ((commit_fn)(g_c6.bias + RVA_FN_PRESENTER_COMMIT))(pres, 0u);
        return;
    }
    u8 lk[32];
    memset(lk, 0, sizeof(lk));
    typedef void (*lock_fn)(void *);
    typedef void (*dirty_fn)(u32);
    ((lock_fn)(g_c6.bias + RVA_FN_MODEL_LOCK))(lk);
    ((dirty_fn)(g_c6.bias + RVA_FN_PARAM_DIRTY))(0x0f57u);
    ((lock_fn)(g_c6.bias + RVA_FN_MODEL_UNLOCK))(lk);
    /* The per-user notification follows in c6_trigger_live_cp_sync. */
}

/* Notify the active Custom look even when direct title repaint succeeded.
 * Never dirty the stored base or change the file-backed global preview.
 * Do not call listeners under the model lock. */
static void c6_notify_user(u32 u, int from_list) {
    u8 lk[32];
    memset(lk, 0, sizeof(lk));
    typedef void (*lock_fn)(void *);
    typedef void (*cb_fn)(u32);
    ((lock_fn)(g_c6.bias + RVA_FN_MODEL_LOCK))(lk);
    ((cb_fn)(g_c6.bias + RVA_FN_PARAM_CALLBACK))(0x1fa9u);
    ((lock_fn)(g_c6.bias + RVA_FN_MODEL_UNLOCK))(lk);
    __atomic_fetch_add(&g_c6.live_cp_sync_count, 1u, __ATOMIC_RELAXED);
    if (u >= C_USER_COUNT) return;
    if (from_list) {
        if (g_c6.editor_open || c6_main_user()!=(int)u) return;
    } else if (c6_read_selecting_value_id()!=C_USER_FIRST_VID+u) return;
    typedef void (*notify_fn)(u32);
    if (__atomic_load_n(&g_c6.editor_open, __ATOMIC_ACQUIRE))
        __atomic_fetch_add(&g_c6.preview_requests, 1u, __ATOMIC_RELAXED);
    ((notify_fn)(g_c6.bias + RVA_FN_UI_NOTIFY))(0x0eb1u + u);
}

static void c6_sync_user(u32 u, int from_list) {
    c6_notify_user(u, from_list);
}

#include "pb_c6_first_frame.h"
static void c6_trigger_live_cp_sync(void) {
    u32 u=__atomic_load_n(&g_c6.editor_user, __ATOMIC_ACQUIRE);
    if (u<C_USER_COUNT) (void)c6_claim_initial(u);
    c6_sync_user(u,0);
}

static void c6_restore_native_snapshot(void) {
    typedef void (*restore_fn)(const void *);
    ((restore_fn)(g_c6.bias + RVA_FN_SNAPSHOT_RESTORE))((const void *)(g_c6.bias + RVA_RO_SNAPSHOT_LIST));
}

static void c6_exit_editor(void *ctrl) {
    typedef void (*exit_fn)(void *);
    ((exit_fn)(g_c6.bias + RVA_FN_EXIT_EDITOR))(ctrl);
}

static u32 c6_focus_field(void *ctrl) {
    typedef u32 (*focus_fn)(void *);
    return ((focus_fn)(g_c6.bias + RVA_FN_FOCUS_FIELD))(ctrl);
}

static u32 c6_is_inhibited(void *ctrl) {
    typedef u32 (*inh_fn)(void *);
    return (((inh_fn)(g_c6.bias + RVA_FN_IS_INHIBITED))(ctrl) & 0xffu) != 0u;
}

/* ---- AP->CP Creative Look Mode Hook (0x34fdeb0 & 0x34f33d4 -> 0x34e55f0) ---- */
__attribute__((used, noinline))
static void c6_ap_cp_mode_hook(u32 selector, u32 base, u8 *out_cp_mode) {
    typedef void (*orig_conv_fn)(u32, u32, u8 *);
    ((orig_conv_fn)(g_c6.bias + RVA_FN_CP_CONVERT))(selector, base, out_cp_mode);

    if (out_cp_mode &&
        selector >= C_SLOT_FIRST_SEL && selector < C_SLOT_FIRST_SEL + C_USER_COUNT &&
        __atomic_load_n(&g_c6.hooks_installed, __ATOMIC_ACQUIRE)) {
        u32 u = selector - C_SLOT_FIRST_SEL;
        u32 editing = __atomic_load_n(&g_c6.editor_open, __ATOMIC_ACQUIRE) &&
                      __atomic_load_n(&g_c6.editor_user, __ATOMIC_ACQUIRE) == u;
        u32 slot = editing
            ? __atomic_load_n(&g_c6.draft_slot, __ATOMIC_ACQUIRE)
            : __atomic_load_n(&g_c6.committed_slot[u], __ATOMIC_ACQUIRE);
        if (slot >= 1u && slot <= C_MAX_SLOTS && c6_looks_slot_cp_ready(slot)) {
            *out_cp_mode = (u8)(PB_CLOOK_CP_MODE_BASE + (slot - 1u)); /* 240..249 */
            if (editing) __atomic_fetch_add(&g_c6.preview_conversions, 1u, __ATOMIC_RELAXED);
            else if (__atomic_load_n(&g_looks_wake.resync_armed, __ATOMIC_ACQUIRE) && c6_main_user() == (int)u)
                __atomic_store_n(&g_looks_wake.resync_armed, 0u, __ATOMIC_RELEASE);
            __atomic_fetch_add(&g_c6.cp_custom_emitted_count, 1u, __ATOMIC_RELAXED);
            return;
        }
    }
    __atomic_fetch_add(&g_c6.cp_stock_forwarded_count, 1u, __ATOMIC_RELAXED);
}

/* ---- Per-User Backup Save Isolation Guards (0x31ec78c & 0x31ec6e0) ---- */
/* Custom 1..6 (u=0..5):
 *   Base normal: 0x02cf0ccc + u*2 (MR: +1)
 *   8 fine-tunes normal: 0x02cf0cec + i*0x20 + u*2 (i=0..7, MR: +1) */
static int custom_user_from_normal_key(u32 key, int *out_is_base) {
    if (out_is_base) *out_is_base = 0;
    if (key >= 0x02cf0cccu && key <= 0x02cf0cd6u && ((key - 0x02cf0cccu) & 1u) == 0u) {
        if (out_is_base) *out_is_base = 1;
        return (int)((key - 0x02cf0cccu) >> 1);
    }
    if (key >= 0x02cf0cecu && key <= 0x02cf0dd6u) {
        u32 rel = (key - 0x02cf0cecu) & 0x1fu;
        if (rel <= 10u && (rel & 1u) == 0u) {
            return (int)(rel >> 1);
        }
    }
    return -1;
}

static int should_block_user_backup(u32 u) {
    if (u >= C_USER_COUNT) return 0;
    if (!__atomic_load_n(&g_c6.hooks_installed, __ATOMIC_ACQUIRE)) return 0;
    if (__atomic_load_n(&g_c6.editor_open, __ATOMIC_ACQUIRE) &&
        __atomic_load_n(&g_c6.editor_user, __ATOMIC_ACQUIRE) == u) {
        /* While scrolling inside user u's editor, isolate Backup if currently on or coming from custom slot */
        if (__atomic_load_n(&g_c6.draft_slot, __ATOMIC_ACQUIRE) != 0u ||
            __atomic_load_n(&g_c6.pre_open_slot, __ATOMIC_ACQUIRE) != 0u) {
            return 1;
        }
    }
    if (__atomic_load_n(&g_c6.committed_slot[u], __ATOMIC_ACQUIRE) != 0u) {
        return 1;
    }
    return 0;
}

static int c6_allow_restore_base_write(int u, int is_base, const void *ptr, u32 len, u32 *mask_ptr) {
    if (!is_base || u < 0 || (u32)u >= C_USER_COUNT || !ptr || len < 1u) return 0;
    if (__atomic_load_n(&g_c6.editor_open, __ATOMIC_ACQUIRE)) return 0;
    u32 bit = 1u << (u32)u;
    if ((__atomic_load_n(mask_ptr, __ATOMIC_ACQUIRE) & bit) == 0u) return 0;
    u8 expected = __atomic_load_n(&g_c6.restore_base[u], __ATOMIC_ACQUIRE);
    if (expected >= C_STOCK_COUNT || *(const u8 *)ptr != expected) return 0;
    if ((__atomic_fetch_and(mask_ptr, ~bit, __ATOMIC_ACQ_REL) & bit) == 0u) return 0;
    __atomic_fetch_add(&g_c6.restore_base_forwarded, 1u, __ATOMIC_RELAXED);
    return 1;
}

__attribute__((used, noinline))
static int c6_backup_normal_guard(u32 key, const void *ptr, u32 len) {
    int is_base = 0;
    int u = custom_user_from_normal_key(key, &is_base);
    if (is_base && ptr && len >= 1u && *(const u8 *)ptr >= C_STOCK_COUNT) {
        __atomic_fetch_add(&g_c6.out_of_range_blocked, 1u, __ATOMIC_RELAXED);
        return 0;
    }
    if (u >= 0 && should_block_user_backup((u32)u) &&
        !c6_allow_restore_base_write(u, is_base, ptr, len, &g_c6.restore_base_normal_mask)) {
        __atomic_fetch_add(&g_c6.blocked_backup_normal, 1u, __ATOMIC_RELAXED);
        return 0;
    }
    __atomic_fetch_add(&g_c6.other_backup_forwarded, 1u, __ATOMIC_RELAXED);
    typedef int (*orig_fn)(u32, const void *, u32);
    return ((orig_fn)(g_c6.bias + RVA_FN_BACKUP_NORMAL))(key, ptr, len);
}

__attribute__((used, noinline))
static int c6_backup_mr_guard(u32 attr, u32 key, const void *ptr, u32 len) {
    int is_base = 0;
    int u = (key > 0u) ? custom_user_from_normal_key(key - 1u, &is_base) : -1;
    if (is_base && ptr && len >= 1u && *(const u8 *)ptr >= C_STOCK_COUNT) {
        __atomic_fetch_add(&g_c6.out_of_range_blocked, 1u, __ATOMIC_RELAXED);
        return 0;
    }
    if (u >= 0 && should_block_user_backup((u32)u) &&
        !c6_allow_restore_base_write(u, is_base, ptr, len, &g_c6.restore_base_mr_mask)) {
        __atomic_fetch_add(&g_c6.blocked_backup_mr, 1u, __ATOMIC_RELAXED);
        return 0;
    }
    __atomic_fetch_add(&g_c6.other_backup_forwarded, 1u, __ATOMIC_RELAXED);
    typedef int (*orig_fn)(u32, u32, const void *, u32);
    return ((orig_fn)(g_c6.bias + RVA_FN_BACKUP_MR))(attr, key, ptr, len);
}

static u32 c6_ensure_row_sprite(u32 u, u32 focused, u32 slot, int inner);

/* ---- Native Editor Presenter Hook (0x265424c -> 0x2a15c48) ---- */
__attribute__((used, noinline))
static void c6_editor_presenter_hook(void *presenter) {
    typedef void (*orig_upd_fn)(void *);
    typedef void *(*acc_fn)(void *);
    if (presenter) {
        int pu = vid_to_custom_user(*(const u32 *)((const u8 *)presenter + 7512u));
        if (pu >= 0 && __atomic_load_n(&g_c6.editor_open, __ATOMIC_ACQUIRE) &&
            __atomic_load_n(&g_c6.editor_user, __ATOMIC_ACQUIRE) == (u32)pu) {
            u32 draft = __atomic_load_n(&g_c6.draft_slot, __ATOMIC_ACQUIRE);
            c6_sat_inhibit_sync((u32)pu, c6_looks_slot_cp_ready(draft), 1);
        }
    }
    ((orig_upd_fn)(g_c6.bias + RVA_FN_PRESENTER_UPD))(presenter);

    if (!presenter) return;
    u8 *view = *(u8 **)((u8 *)presenter + 16u);
    if (!view) return;
    u32 selecting_vid = *(const u32 *)((const u8 *)presenter + 7512u);
    __atomic_store_n(&g_c6.last_presenter, presenter, __ATOMIC_RELEASE);
    __atomic_store_n(&g_c6.last_pres_vid, selecting_vid, __ATOMIC_RELEASE);

    acc_fn str_acc = (acc_fn)(g_c6.bias + RVA_FN_VIEW_STRING_ACC);
    acc_fn ico_acc = (acc_fn)(g_c6.bias + RVA_FN_VIEW_ICON_ACC);

    u8 *p_f0  = view + 0x0f0u; /* No2_Settingvaluename */
    u8 *p_108 = view + 0x108u; /* No4_Settingparametername */
    u8 *p_3c0 = view + 0x3c0u; /* No18_ImageStyleIcon */

    u8 *w_f0  = (u8 *)str_acc(&p_f0);
    u8 *w_108 = (u8 *)str_acc(&p_108);
    u8 *w_3c0 = (u8 *)ico_acc(&p_3c0);

    int u = vid_to_custom_user(selecting_vid);
    u32 sl = __atomic_load_n(&g_c6.draft_slot, __ATOMIC_ACQUIRE);
    /* Preserve the draft title while native controls own the slider name and value. */
    u32 slider = __atomic_load_n(&g_c6.adjustment_field, __ATOMIC_ACQUIRE);
    if (u >= 0 &&
        __atomic_load_n(&g_c6.editor_open, __ATOMIC_ACQUIRE) &&
        __atomic_load_n(&g_c6.editor_user, __ATOMIC_ACQUIRE) == (u32)u &&
        c6_looks_slot_cp_ready(sl)) {
        const struct c6_slot_info *si = &g_c6.slots[sl - 1u];
        if (w_f0) {
            const char *lbl = pb_look_caption_text(g_c6.host,&si->caption);
            memcpy(w_f0 + 0x38u, &lbl, sizeof(lbl));
        }
        if (w_108 && slider) {
            const char *cur = 0;
            memcpy(&cur, w_108 + 0x38u, sizeof(cur));
            if (is_our_label_ptr(cur)) {
                cur = 0;
                memcpy(w_108 + 0x38u, &cur, sizeof(cur));
            }
        } else if (w_108) {
            const char *flbl = si->field_label;
            memcpy(w_108 + 0x38u, &flbl, sizeof(flbl));
        }
        if (w_3c0) {
            u32 icon=c6_ensure_row_sprite((u32)u,0u,sl,1);
            if (icon) memcpy(w_3c0 + 0x3cu, &icon, sizeof(icon));
        }
        __atomic_fetch_add(&g_c6.paint_custom_count, 1u, __ATOMIC_RELAXED);
    } else {
        if (w_f0) {
            const char *cur = 0;
            memcpy(&cur, w_f0 + 0x38u, sizeof(cur));
            if (is_our_label_ptr(cur)) {
                cur = 0;
                memcpy(w_f0 + 0x38u, &cur, sizeof(cur));
            }
        }
        if (w_108) {
            const char *cur = 0;
            memcpy(&cur, w_108 + 0x38u, sizeof(cur));
            if (is_our_label_ptr(cur)) {
                cur = 0;
                memcpy(w_108 + 0x38u, &cur, sizeof(cur));
            }
        }
        __atomic_fetch_add(&g_c6.paint_stock_count, 1u, __ATOMIC_RELAXED);
    }
}

/* ---- Native Main Creative Look List Presenter Hook (0x2653934 -> 0x2a11e6c) ---- */
__attribute__((used, noinline))
static void c6_main_list_presenter_hook(void *presenter) {
    typedef void (*orig_upd_fn)(void *);
    typedef void *(*acc_fn)(void *);
    int selected=c6_main_user();
    if (selected>=0 && g_c6.committed_slot[selected]) {
        if (g_c6.applied&(1u<<selected)) c6_reconcile((u32)selected);
        /* A background list repaint must not override a stock draft. */
        if (!g_c6.editor_open || g_c6.editor_user != (u32)selected)
            c6_sat_inhibit_sync((u32)selected,
                c6_looks_slot_cp_ready(g_c6.committed_slot[selected]), 1);
        c6_outer_register(selected);
    }
    ((orig_upd_fn)(g_c6.bias + RVA_FN_MAIN_LIST_UPD))(presenter);

    if (!presenter) return;
    u8 *view = *(u8 **)((u8 *)presenter + 16u);
    if (!view) return;
    u32 selecting_vid = *(const u32 *)((const u8 *)presenter + 7472u);

    acc_fn str_acc = (acc_fn)(g_c6.bias + RVA_FN_VIEW_STRING_ACC);
    u8 *p_108 = view + 0x108u; /* No2_Settingvaluename on main list */
    u8 *w_108 = (u8 *)str_acc(&p_108);
    if (!w_108) return;

    int u = vid_to_custom_user(selecting_vid);
    if (u >= 0) {
        u32 sl = __atomic_load_n(&g_c6.committed_slot[u], __ATOMIC_ACQUIRE);
        if (sl >= 1u && sl <= C_MAX_SLOTS && c6_looks_slot_cp_ready(sl)) {
            const char *lbl = pb_look_caption_text(g_c6.host,&g_c6.slots[sl - 1u].caption);
            memcpy(w_108 + 0x38u, &lbl, sizeof(lbl));
            __atomic_fetch_add(&g_c6.paint_main_custom_count, 1u, __ATOMIC_RELAXED);
            /* A manual launch can restore the values after the Sony preview
             * was already rendered. Only request the selected, reloaded
             * user's preview on the UI thread. Consume before any reentry. */
            if (u==selected && __atomic_load_n(&g_c6.initial_list_user,__ATOMIC_ACQUIRE)==(u32)u+1u &&
                !g_c6.editor_open && c6_main_user()==u &&
                (!(g_c6.saved.tuned&(1u<<u)) || (g_c6.applied&(1u<<u)))) {
                if (!c6_claim_initial((u32)u)) return;
                ++g_c6.initial_list_requests;
                c6_sync_user((u32)u,1);
            }
            return;
        }
    }
    const char *cur = 0;
    memcpy(&cur, w_108 + 0x38u, sizeof(cur));
    if (is_our_label_ptr(cur)) {
        cur = 0;
        memcpy(w_108 + 0x38u, &cur, sizeof(cur));
    }
}

/* ---- Read-Only UXD Bank 1 Reader & Private Dynamic Row Sprite Renderer ---- */
static u16 c6_u16_le(const u8 *p) {
    return (u16)((u16)p[0] | ((u16)p[1] << 8));
}

static u32 c6_u32_le(const u8 *p) {
    return (u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24);
}

static int c6_pread_exact(long fd, u8 *buf, u32 len, u64 off) {
    u32 done = 0u;
    while (done < len) {
        long r = pb_sc(SYS_PREAD64, fd, (long)(buf + done), (long)(len - done), (long)(off + done), 0, 0);
        if (r == -4) continue;
        if (r <= 0) return -1;
        done += (u32)r;
    }
    return 0;
}

static int c6_inflate_sony_lz77(const u8 *enc, u32 enc_len, u8 *out, u32 out_len) {
    static const u8 k_len[16] = {3,4,5,6,7,8,9,10,11,12,13,14,15,16,32,64};
    u32 pos = 0u;
    u32 total = 0u;
    while (pos < enc_len && total < out_len) {
        u32 chunk_start = total;
        u8 kind = enc[pos++];
        if (kind == 0x0fu) {
            if (pos + 3u > enc_len) return -21;
            u32 n = (u32)enc[pos + 1u] | ((u32)enc[pos + 2u] << 8);
            pos += 3u;
            if (!n || n > 4096u || pos + n > enc_len || total + n > out_len) return -22;
            memcpy(out + total, enc + pos, n);
            pos += n;
            total += n;
        } else if (kind == 0xf0u) {
            int done = 0;
            while (!done) {
                if (pos >= enc_len) return -23;
                u8 flags = enc[pos++];
                if (flags == 0u) {
                    if (pos + 8u > enc_len || total + 8u > out_len || (total - chunk_start) + 8u > 4096u) return -24;
                    memcpy(out + total, enc + pos, 8u);
                    pos += 8u;
                    total += 8u;
                } else {
                    for (u32 bit = 0u; bit < 8u; ++bit) {
                        if ((flags >> bit) & 1u) {
                            if (pos + 2u > enc_len) return -25;
                            u8 b0 = enc[pos++];
                            u8 b1 = enc[pos++];
                            u32 bd = (((u32)(b0 & 0x0fu)) << 8) | (u32)b1;
                            if (bd == 0u) {
                                done = 1;
                                break;
                            }
                            u32 l = k_len[b0 >> 4];
                            u32 clen = total - chunk_start;
                            if (bd > clen || clen + l > 4096u || total + l > out_len) return -26;
                            for (u32 k = 0u; k < l; ++k) {
                                out[total] = out[total - bd];
                                ++total;
                            }
                        } else {
                            if (pos >= enc_len || total >= out_len || (total - chunk_start) >= 4096u) return -27;
                            out[total++] = enc[pos++];
                        }
                    }
                }
            }
            if (total == chunk_start) return -28;
        } else {
            return -29;
        }
    }
    return (pos == enc_len && total == out_len) ? 0 : -30;
}

/* The unnumbered editor tile (64x40), numbered list rows (70x35) and shooting
 * OSD tiles (58x30) have different origins, extents and strides. Keep their
 * stock resources and dimensions paired. */
#define C6_ST_EDITOR_ID 0x020025edu
#define C6_ST_EDITOR_SIZE (128u * 40u)
_Static_assert(C6_ST_EDITOR_SIZE <= PB_ROW_SPRITE_BYTES, "editor buffer");
_Static_assert(PB_SHOOT_SPRITE_BYTES <= PB_ROW_SPRITE_BYTES, "shoot buffer");

static int c6_is_shoot_tpl(u32 rid) {
    if (rid >= 0x02003b95u && rid <= 0x02003ba9u && ((rid - 0x02003b95u) & 3u) == 0u) return 1;
    if (rid >= 0x02003bb4u && rid <= 0x02003bc8u && ((rid - 0x02003bb4u) & 3u) == 0u) return 1;
    return 0;
}

static int c6_read_stock_sprite(u32 rid, u8 out[PB_ROW_SPRITE_BYTES]) {
    if ((rid >> 24) != 2u || ((rid & 0x00ffffffu) >> 13) != 1u) return -10;
    long fd = pb_sc(SYS_OPENAT, AT_FDCWD, (long)C_UXC_BANK1_PATH, O_RDONLY | O_CLOEXEC, 0, 0, 0);
    if (fd < 0) return -11;

    u8 hdr[16];
    if (c6_pread_exact(fd, hdr, 16u, 0u) != 0) {
        pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
        return -12;
    }
    if (!pb_memeq(hdr, (const u8 *)"uxd\x07\0\0\0\0", 8u)) {
        pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
        return -13;
    }
    u32 header = c6_u32_le(hdr + 8u);
    u32 desc   = c6_u32_le(hdr + 12u);
    if ((header & 3u) != 0u || (header & 0x7cu) != 8u) {
        pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
        return -14;
    }
    u32 count = desc & 0x1fffu;
    u32 idx   = rid & 0x1fffu;
    u32 base  = 16u + ((desc >> 11) & 0x7ffcu);
    if (idx >= count || 16u + count * 2u > base) {
        pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
        return -15;
    }
    u8 rel_b[2];
    if (c6_pread_exact(fd, rel_b, 2u, 16u + (u64)idx * 2u) != 0) {
        pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
        return -16;
    }
    u16 rel = c6_u16_le(rel_b);
    if (rel == 0xffffu) {
        pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
        return -17;
    }
    u64 at = (u64)base + (u64)rel * 4u;
    u8 rec[20];
    if (c6_pread_exact(fd, rec, 20u, at) != 0) {
        pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
        return -18;
    }
    u32 tag     = c6_u32_le(rec + 0u);
    u32 fmt     = c6_u32_le(rec + 4u);
    u32 size    = c6_u32_le(rec + 8u);
    u32 enc_len = c6_u32_le(rec + 12u);
    u32 offset  = c6_u32_le(rec + 16u);
    u32 w = size & 0xffffu;
    u32 h = size >> 16;
    const int editor = rid == C6_ST_EDITOR_ID;
    const int shoot  = c6_is_shoot_tpl(rid);
    const u32 exp_w  = editor ? 64u : (shoot ? 58u : 70u);
    const u32 exp_h  = editor ? 40u : (shoot ? 30u : 35u);
    const u32 out_sz = editor ? C6_ST_EDITOR_SIZE : (shoot ? PB_SHOOT_SPRITE_BYTES : PB_ROW_SPRITE_BYTES);
    if (tag != (0x18000000u | rid) || fmt != 0xc0000000u ||
        w != exp_w || h != exp_h ||
        !enc_len || enc_len > sizeof(g_icon_enc)) {
        pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
        return -19;
    }
    u64 payload = at + 4u + (u64)offset;
    if (c6_pread_exact(fd, g_icon_enc, enc_len, payload) != 0) {
        pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
        return -20;
    }
    pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
    return c6_inflate_sony_lz77(g_icon_enc, enc_len, out, out_sz);
}

static void c6_detach_image_data(u64 img_data[2]) {
    typedef void (*detach_fn)(void *);
    ((detach_fn)(g_c6.bias + RVA_PLT_IMG_DETACH))(img_data);
    img_data[0] = 0u;
    img_data[1] = 0u;
}

static void c6_release_row_sprites(void) {
    for (u32 tries = 0u; tries < 20u; ++tries) {
        if (__atomic_exchange_n(&g_c6.icon_lock, 1u, __ATOMIC_ACQUIRE) == 0u) {
            if (g_c6.draft_sprite.allocated) c6_detach_image_data(g_c6.draft_sprite.img_data);
            memset(&g_c6.draft_sprite,0,sizeof(g_c6.draft_sprite));
            for (u32 u = 0u; u < C_USER_COUNT; ++u) {
                for (u32 f = 0u; f < 2u; ++f) {
                    struct c6_row_sprite *sp = &g_c6.row_sprites[u][f];
                    if (sp->allocated) {
                        c6_detach_image_data(sp->img_data);
                    }
                    memset(sp, 0, sizeof(*sp));
                    struct c6_row_sprite *sh = &g_c6.shoot_sprites[u][f];
                    if (sh->allocated) {
                        c6_detach_image_data(sh->img_data);
                    }
                    memset(sh, 0, sizeof(*sh));
                }
            }
            __atomic_store_n(&g_c6.icon_lock, 0u, __ATOMIC_RELEASE);
            return;
        }
        sleep_ms(1u);
    }
}

/* mode: 0 = 70x35 list/large-OSD, 1 = 64x40 editor inner, 2 = 58x30 shooting OSD */
static u32 c6_ensure_row_sprite(u32 u, u32 focused, u32 slot, int mode) {
    if (u >= C_USER_COUNT || focused > 1u || !slot || slot > C_MAX_SLOTS) return 0u;
    const int inner = (mode == 1);
    const int shoot = (mode == 2);
    if (__atomic_exchange_n(&g_c6.icon_lock, 1u, __ATOMIC_ACQUIRE) != 0u) {
        __atomic_fetch_add(&g_c6.row_icon_skips, 1u, __ATOMIC_RELAXED);
        return 0u;
    }
    if (!__atomic_load_n(&g_c6.hooks_installed, __ATOMIC_ACQUIRE)) {
        __atomic_store_n(&g_c6.icon_lock, 0u, __ATOMIC_RELEASE);
        return 0u;
    }

    u32 tpl_id = shoot
        ? ((focused ? 0x02003bb4u : 0x02003b95u) + 4u * u)
        : ((focused ? 0x020023b8u : 0x02002393u) + 4u * u);
    memset(g_icon_table, 0, sizeof(g_icon_table));
    memcpy(g_icon_table, "PBROW001", 8u);
    u8 *row = g_icon_table + 8u + u * (1u + PB_LOOK_ICON_BYTES);
    u32 kind = inner ? c6_slot_icon(slot, row + 1u) : c6_row_icon(u, row + 1u);
    if (!kind) {
        __atomic_store_n(&g_c6.icon_lock, 0u, __ATOMIC_RELEASE);
        __atomic_fetch_add(&g_c6.row_icon_skips, 1u, __ATOMIC_RELAXED);
        return 0u;
    }
    row[0] = (u8)kind;
    u32 mask_crc = pb_crc32(row + 1u, PB_LOOK_ICON_BYTES);

    struct c6_row_sprite *sp = inner
        ? &g_c6.draft_sprite
        : (shoot ? &g_c6.shoot_sprites[u][focused] : &g_c6.row_sprites[u][focused]);
    if (sp->valid && sp->slot == (u8)slot && sp->kind == (u8)kind &&
        sp->stock_id == tpl_id && sp->icon_crc == mask_crc &&
        sp->res_id != 0u && sp->res_id != 0xffffffffu) {
        u32 cached = sp->res_id;
        __atomic_store_n(&g_c6.icon_lock, 0u, __ATOMIC_RELEASE);
        return cached;
    }

    int err = c6_read_stock_sprite(tpl_id, g_icon_orig);
    if (err != 0) {
        if (shoot) { g_c6.shoot_icon_last_err = err; __atomic_fetch_add(&g_c6.shoot_icon_errors, 1u, __ATOMIC_RELAXED); }
        else { g_c6.row_icon_last_err = err; __atomic_fetch_add(&g_c6.row_icon_errors, 1u, __ATOMIC_RELAXED); }
        __atomic_store_n(&g_c6.icon_lock, 0u, __ATOMIC_RELEASE);
        return 0u;
    }
    int drawn = shoot
        ? pb_clook_draw_shoot_row(u + 1u, focused, tpl_id,
                                  g_icon_table, sizeof(g_icon_table),
                                  g_icon_orig, PB_SHOOT_SPRITE_BYTES,
                                  g_icon_out, PB_SHOOT_SPRITE_BYTES)
        : pb_clook_draw_row(u + 1u, focused, tpl_id,
                            g_icon_table, sizeof(g_icon_table),
                            g_icon_orig, sizeof(g_icon_orig),
                            g_icon_out, sizeof(g_icon_out));
    if (drawn != 1) {
        if (shoot) { g_c6.shoot_icon_last_err = -101; __atomic_fetch_add(&g_c6.shoot_icon_errors, 1u, __ATOMIC_RELAXED); }
        else { g_c6.row_icon_last_err = -101; __atomic_fetch_add(&g_c6.row_icon_errors, 1u, __ATOMIC_RELAXED); }
        __atomic_store_n(&g_c6.icon_lock, 0u, __ATOMIC_RELEASE);
        return 0u;
    }

    if (inner) {
        /* Keep the unnumbered Sony frame and star. Copy only the new
         * 24 x 19 glyph into the private image, leaving list rows alone. */
        err = c6_read_stock_sprite(C6_ST_EDITOR_ID, g_icon_orig);
        if (err || pb_look_crc32(g_icon_orig, C6_ST_EDITOR_SIZE) != 0x6fa43ca4u) {
            g_c6.row_icon_last_err = err ? err : -111;
            __atomic_fetch_add(&g_c6.row_icon_errors, 1u, __ATOMIC_RELAXED);
            __atomic_store_n(&g_c6.icon_lock, 0u, __ATOMIC_RELEASE);
            return 0u;
        }
        for (u32 y=0; y<19; ++y)
            memcpy(g_icon_orig+(y+12)*128+40, g_icon_out+(y+10)*160+52, 48);
    }

    typedef void  (*img_ctor_fn)(void *);
    typedef void  (*param_ctor_fn)(void *, u16, u16, int);
    typedef u8    (*resmgr_create_fn)(const void *, void *);
    typedef u16   (*img_dim_fn)(const void *);
    typedef u32   (*img_resid_fn)(const void *);
    typedef void *(*img_sys_fn)(void *);
    typedef void *(*gfx_int_fn)(void *);
    typedef int   (*grm_size_fn)(void *, u64 *);
    typedef int   (*bmp_lock_fn)(void *, int, void **);
    typedef int   (*bmp_unlock_fn)(void *);

    u64 new_img[2] = {0u, 0u};
    u8 param[64];
    memset(param, 0, sizeof(param));
    ((img_ctor_fn)(g_c6.bias + RVA_PLT_IMG_CTOR))(new_img);
    const u16 width = inner ? 64u : (shoot ? 58u : 70u);
    const u16 height = inner ? 40u : (shoot ? 30u : 35u);
    ((param_ctor_fn)(g_c6.bias + RVA_PLT_CREATE_PARAM))(param, width, height, 7);
    if (!((resmgr_create_fn)(g_c6.bias + RVA_PLT_RESMGR_CREATE))(param, new_img)) {
        c6_detach_image_data(new_img);
        if (shoot) { g_c6.shoot_icon_last_err = -102; __atomic_fetch_add(&g_c6.shoot_icon_errors, 1u, __ATOMIC_RELAXED); }
        else { g_c6.row_icon_last_err = -102; __atomic_fetch_add(&g_c6.row_icon_errors, 1u, __ATOMIC_RELAXED); }
        __atomic_store_n(&g_c6.icon_lock, 0u, __ATOMIC_RELEASE);
        return 0u;
    }
    u16 w = ((img_dim_fn)(g_c6.bias + RVA_PLT_IMG_GET_W))(new_img);
    u16 h = ((img_dim_fn)(g_c6.bias + RVA_PLT_IMG_GET_H))(new_img);
    if (w != width || h != height) {
        c6_detach_image_data(new_img);
        if (shoot) { g_c6.shoot_icon_last_err = -103; __atomic_fetch_add(&g_c6.shoot_icon_errors, 1u, __ATOMIC_RELAXED); }
        else { g_c6.row_icon_last_err = -103; __atomic_fetch_add(&g_c6.row_icon_errors, 1u, __ATOMIC_RELAXED); }
        __atomic_store_n(&g_c6.icon_lock, 0u, __ATOMIC_RELEASE);
        return 0u;
    }
    void *gfx = ((img_sys_fn)(g_c6.bias + RVA_PLT_IMG_SYS_GET))(new_img);
    if (!gfx) {
        c6_detach_image_data(new_img);
        if (shoot) { g_c6.shoot_icon_last_err = -104; __atomic_fetch_add(&g_c6.shoot_icon_errors, 1u, __ATOMIC_RELAXED); }
        else { g_c6.row_icon_last_err = -104; __atomic_fetch_add(&g_c6.row_icon_errors, 1u, __ATOMIC_RELAXED); }
        __atomic_store_n(&g_c6.icon_lock, 0u, __ATOMIC_RELEASE);
        return 0u;
    }
    void *bmp = ((gfx_int_fn)(g_c6.bias + RVA_PLT_GFX_SYS_INT))(gfx);
    if (!bmp) {
        c6_detach_image_data(new_img);
        if (shoot) { g_c6.shoot_icon_last_err = -105; __atomic_fetch_add(&g_c6.shoot_icon_errors, 1u, __ATOMIC_RELAXED); }
        else { g_c6.row_icon_last_err = -105; __atomic_fetch_add(&g_c6.row_icon_errors, 1u, __ATOMIC_RELAXED); }
        __atomic_store_n(&g_c6.icon_lock, 0u, __ATOMIC_RELEASE);
        return 0u;
    }
    u64 bmp_sz = 0u;
    if (((grm_size_fn)(g_c6.bias + RVA_PLT_GRM_GET_SIZE))(bmp, &bmp_sz) != 0) {
        c6_detach_image_data(new_img);
        if (shoot) { g_c6.shoot_icon_last_err = -106; __atomic_fetch_add(&g_c6.shoot_icon_errors, 1u, __ATOMIC_RELAXED); }
        else { g_c6.row_icon_last_err = -106; __atomic_fetch_add(&g_c6.row_icon_errors, 1u, __ATOMIC_RELAXED); }
        __atomic_store_n(&g_c6.icon_lock, 0u, __ATOMIC_RELEASE);
        return 0u;
    }
    u64 stride = 0u;
    if (inner && bmp_sz == C6_ST_EDITOR_SIZE) {
        stride = 128u;
    } else if (shoot && (bmp_sz == 3840u || bmp_sz == 4096u)) {
        stride = 128u; /* GRM align_up(58,16)*2 = 128B/row, h=30 or align_up(30,4)=32 */
    } else if (shoot && bmp_sz == 3480u) {
        stride = 116u;
    } else if (!inner && !shoot && (bmp_sz == 5760u || bmp_sz == 5600u)) {
        stride = 160u; /* GRM align_up(70,16)*2 = 160B/row, h=35 or align_up(35,2)=36 */
    } else if (!inner && !shoot && bmp_sz == 4900u) {
        stride = 140u;
    } else {
        c6_detach_image_data(new_img);
        if (shoot) {
            g_c6.shoot_icon_last_err = -107;
            g_c6.shoot_icon_bmp_bytes = (u32)bmp_sz;
            __atomic_fetch_add(&g_c6.shoot_icon_errors, 1u, __ATOMIC_RELAXED);
        } else {
            g_c6.row_icon_last_err = -107;
            g_c6.row_icon_bmp_bytes = (u32)bmp_sz;
            __atomic_fetch_add(&g_c6.row_icon_errors, 1u, __ATOMIC_RELAXED);
        }
        __atomic_store_n(&g_c6.icon_lock, 0u, __ATOMIC_RELEASE);
        return 0u;
    }
    void *bits = 0;
    if (((bmp_lock_fn)(g_c6.bias + RVA_PLT_BMP_LOCK))(bmp, -1, &bits) != 0 || !bits) {
        c6_detach_image_data(new_img);
        if (shoot) { g_c6.shoot_icon_last_err = -109; __atomic_fetch_add(&g_c6.shoot_icon_errors, 1u, __ATOMIC_RELAXED); }
        else { g_c6.row_icon_last_err = -109; __atomic_fetch_add(&g_c6.row_icon_errors, 1u, __ATOMIC_RELAXED); }
        __atomic_store_n(&g_c6.icon_lock, 0u, __ATOMIC_RELEASE);
        return 0u;
    }
    memset(bits, 0, (unsigned long)bmp_sz);
    const u8 *src = inner ? g_icon_orig : g_icon_out;
    const u32 src_stride = (inner || shoot) ? 128u : 160u;
    for (u32 y = 0u; y < height; ++y)
        memcpy((u8 *)bits + (u64)y * stride, src + y * src_stride, width * 2u);
    (void)((bmp_unlock_fn)(g_c6.bias + RVA_PLT_BMP_UNLOCK))(bmp);

    u32 dyn_id = ((img_resid_fn)(g_c6.bias + RVA_PLT_IMG_GET_RES_ID))(new_img);
    if (dyn_id == 0u || dyn_id == 0xffffffffu) {
        c6_detach_image_data(new_img);
        if (shoot) { g_c6.shoot_icon_last_err = -110; __atomic_fetch_add(&g_c6.shoot_icon_errors, 1u, __ATOMIC_RELAXED); }
        else { g_c6.row_icon_last_err = -110; __atomic_fetch_add(&g_c6.row_icon_errors, 1u, __ATOMIC_RELAXED); }
        __atomic_store_n(&g_c6.icon_lock, 0u, __ATOMIC_RELEASE);
        return 0u;
    }

    if (sp->allocated) {
        c6_detach_image_data(sp->img_data);
    }
    sp->img_data[0] = new_img[0];
    sp->img_data[1] = new_img[1];
    sp->allocated = 1u;
    sp->valid = 1u;
    sp->slot = (u8)slot;
    sp->kind = (u8)kind;
    sp->stock_id = tpl_id;
    sp->res_id = dyn_id;
    sp->icon_crc = mask_crc;
    if (shoot) {
        g_c6.shoot_icon_bmp_bytes = (u32)bmp_sz;
        g_c6.shoot_icon_last_err = 0;
        __atomic_fetch_add(&g_c6.shoot_icon_created, 1u, __ATOMIC_RELAXED);
    } else {
        g_c6.row_icon_bmp_bytes = (u32)bmp_sz;
        g_c6.row_icon_last_err = 0;
        if (!inner) __atomic_fetch_add(&g_c6.row_icon_created, 1u, __ATOMIC_RELAXED);
    }
    __atomic_store_n(&g_c6.icon_lock, 0u, __ATOMIC_RELEASE);
    return dyn_id;
}

__attribute__((used, noinline))
static u32 c6_row_icon_id_hook(void *util, u32 vid, u32 focused) {
    typedef u32 (*orig_fn)(void *, u32, u32);
    u32 stock_id = ((orig_fn)(g_c6.bias + RVA_FN_ROW_ICON_ORIG))(util, vid, focused);
    __atomic_fetch_add(&g_c6.row_icon_queries, 1u, __ATOMIC_RELAXED);
    if (!__atomic_load_n(&g_c6.hooks_installed, __ATOMIC_ACQUIRE)) return stock_id;
    int u = vid_to_custom_user(vid);
    if (u < 0 || focused > 1u) return stock_id;
    u32 slot = __atomic_load_n(&g_c6.committed_slot[u], __ATOMIC_ACQUIRE);
    if (!slot || !c6_looks_slot_cp_ready(slot)) return stock_id;
    u32 dyn_id = c6_ensure_row_sprite((u32)u, focused, slot, 0);
    if (dyn_id != 0u && dyn_id != 0xffffffffu) {
        __atomic_fetch_add(&g_c6.row_icon_hits, 1u, __ATOMIC_RELAXED);
        return dyn_id;
    }
    return stock_id;
}

__attribute__((used, noinline))
static void c6_shoot_icon_hook(void *img_wgt) {
    u32 painted=C_USER_COUNT, rendered_slot=0;
    typedef void (*orig_fn)(void *);
    __atomic_fetch_add(&g_c6.shoot_icon_queries, 1u, __ATOMIC_RELAXED);
    if (__atomic_load_n(&g_c6.hooks_installed, __ATOMIC_ACQUIRE) && img_wgt) {
        const u8 *self = (const u8 *)img_wgt - 0x210u;
        int custom = *(const int *)(self + 0x204u);
        if (custom >= 1 && custom <= (int)C_USER_COUNT) {
            u32 u = (u32)(custom - 1);
            u32 slot = __atomic_load_n(&g_c6.committed_slot[u], __ATOMIC_ACQUIRE);
            if (slot && c6_looks_slot_cp_ready(slot)) {
                int size_mode = *(const int *)(self + 0x208u);
                u32 focused = *(const u8 *)(self + 0x20cu) ? 1u : 0u;
                u32 dyn_id = c6_ensure_row_sprite(u, focused, slot, (size_mode == 1) ? 2 : 0);
                if (dyn_id != 0u && dyn_id != 0xffffffffu) {
                    *(u32 *)((u8 *)img_wgt + 0x20cu) = dyn_id;
                    if (!focused) { painted=u; rendered_slot=slot; }
                    __atomic_fetch_add(&g_c6.shoot_icon_hits, 1u, __ATOMIC_RELAXED);
                }
            }
        }
    }
    ((orig_fn)(g_c6.bias + RVA_FN_VIEW_IMG_INIT))(img_wgt);
    c6_first_view(painted, rendered_slot);
}

/* ---- Commit Helper (Confirm via LEFT / OK only) ---- */
static void c6_commit_editor_choice(void) {
    u32 u = __atomic_load_n(&g_c6.editor_user, __ATOMIC_ACQUIRE);
    if (u >= C_USER_COUNT) return;
    u32 new_slot = __atomic_load_n(&g_c6.draft_slot, __ATOMIC_ACQUIRE);
    u32 old_slot = __atomic_load_n(&g_c6.committed_slot[u], __ATOMIC_ACQUIRE);

    struct c6_row values;
    int ok = !(old_slot && !g_c6.pre_open_slot) &&
             (!(new_slot || old_slot) || c6_read_selecting_value_id()==C_USER_FIRST_VID+u) &&
             (!new_slot || (c6_looks_slot_cp_ready(new_slot) && c6_row_exchange(u,&values,0,0)));
    /* The stock editor can save intermediate ST/SE values while scrolling.
     * On first bind, let the native snapshot restore finish BEFORE the new
     * binding owns this user's backup. Verify the base and all eight fields
     * before creating a PB record. Never restore a second time on failure. */
    int restored=0;
    int base_changed=0;
    if (ok && new_slot && !old_slot) {
        ok=g_c6.opened_valid && g_c6.opened_base<C_STOCK_COUNT &&
           g_c6.preview_base==c6_read_base_locked(u);
        if (ok) {
            struct c6_row check;
            base_changed=(g_c6.preview_base!=g_c6.opened_base);
            c6_restore_native_snapshot();
            restored=1;
            ok=c6_read_base_locked(u)==g_c6.opened_base &&
               c6_row_exchange(u,&check,0,&g_c6.opened_row);
        }
        if (!ok) ++g_c6.model_errors;
    }
    if (ok && (new_slot!=old_slot || (new_slot && g_c6.adjustment_inputs!=g_c6.inputs_at_open &&
            (!(g_c6.saved.tuned&(1u<<u)) || !pb_memeq((const u8 *)&values,(const u8 *)&g_c6.saved.rows[u],sizeof(values)))))) {
        ok = bind6_save_ab(u,new_slot,new_slot ? &values : 0)==0;
        if (ok) {
            /* Arm one-shot exact-value pass-through BEFORE committed_slot[u] owns Backup so
             * Sony's async backup daemon can still flush the restored stock base to NVRAM. */
            if (new_slot && !old_slot && restored && base_changed) {
                __atomic_store_n(&g_c6.restore_base[u], (u8)g_c6.opened_base, __ATOMIC_RELEASE);
                __atomic_fetch_or(&g_c6.restore_base_normal_mask, 1u << u, __ATOMIC_RELEASE);
                __atomic_fetch_or(&g_c6.restore_base_mr_mask, 1u << u, __ATOMIC_RELEASE);
            } else if (!new_slot) {
                __atomic_fetch_and(&g_c6.restore_base_normal_mask, ~(1u << u), __ATOMIC_RELEASE);
                __atomic_fetch_and(&g_c6.restore_base_mr_mask, ~(1u << u), __ATOMIC_RELEASE);
            }
            __atomic_store_n(&g_c6.committed_slot[u],new_slot,__ATOMIC_RELEASE);
        }
    }
    if (!ok) {
        __atomic_store_n(&g_c6.draft_slot,0u,__ATOMIC_RELEASE);
        if (!restored) c6_restore_native_snapshot();
        c6_resume_binding(u,old_slot);
        c6_sat_inhibit_sync(u, old_slot && c6_looks_slot_cp_ready(old_slot), 1);
        c6_trigger_live_cp_sync();
        return;
    }
    __atomic_store_n(&g_c6.draft_slot, 0u, __ATOMIC_RELEASE);

    if (new_slot > 0u) {
        /* Custom slot committed:
         * 1) Restore Sony native snapshot so Sony LOOK[10+u] & Backup remain untouched at legal stock look
         * 2) Request a refresh of the committed choice, separately from UI paint. */
        __atomic_fetch_add(&g_c6.commit_custom_count, 1u, __ATOMIC_RELAXED);
        if (!restored && g_c6.opened_valid && (g_c6.saved.tuned&(1u<<u)) &&
            g_c6.opened_base==c6_read_base_locked(u)) {
            /* The user only changed the sliders. Do not schedule a restore
             * of the old eight values behind our own commit. */
            memcpy(&g_c6.stock[u],&g_c6.opened_row,sizeof(struct c6_row));
            g_c6.applied |= 1u<<u;
        } else {
            if (!restored) c6_restore_native_snapshot();
            c6_apply_saved(u,new_slot,0,0);
        }
        c6_sat_inhibit_sync(u, 1, 1);
        c6_outer_register((int)u);
        c6_trigger_live_cp_sync();
    } else {
        /* Stock look ST..SE confirmed: let Sony keep the user's chosen stock look & fine-tunes! */
        __atomic_fetch_and(&g_c6.restore_base_normal_mask, ~(1u << u), __ATOMIC_RELEASE);
        __atomic_fetch_and(&g_c6.restore_base_mr_mask, ~(1u << u), __ATOMIC_RELEASE);
        __atomic_fetch_add(&g_c6.commit_stock_count, 1u, __ATOMIC_RELAXED);
        c6_sat_inhibit_sync(u, 0, 1);
        if (old_slot > 0u) {
            /* Was previously custom -> refresh CP so it switches cleanly back to stock mode */
            c6_trigger_live_cp_sync();
        }
    }
}

/* ---- Native Controller Lifecycle & Input Hooks (scr7036_0029_controller) ---- */
__attribute__((used, noinline))
static void c6_on_open(void *ctrl, const void *a1, const void *a2, const void *a3) {
    __atomic_store_n(&g_c6.adjustment_field, 0u, __ATOMIC_RELEASE);
    g_c6.audition_dirty = 0u;
    g_c6.inputs_at_open=g_c6.adjustment_inputs;
    int opening=vid_to_custom_user(c6_read_selecting_value_id());
    g_c6.opened_valid=0;
    if (opening>=0) {
        c6_reconcile((u32)opening);
        c6_release_row((u32)opening);
        g_c6.preview_base=g_c6.opened_base=c6_read_base_locked((u32)opening);
        g_c6.opened_valid=c6_row_exchange((u32)opening,&g_c6.opened_row,0,0);
    }
    __atomic_store_n(&g_c6.draft_slot, 0u, __ATOMIC_RELEASE);
    __atomic_store_n(&g_c6.last_presenter, (void *)0, __ATOMIC_RELEASE);
    typedef void (*orig_fn)(void *, const void *, const void *, const void *);
    ((orig_fn)(g_c6.bias + RVA_FN_ON_OPEN))(ctrl, a1, a2, a3);

    int u = vid_to_custom_user(c6_read_selecting_value_id());
    if (u >= 0) {
        u32 cur_c = __atomic_load_n(&g_c6.committed_slot[u], __ATOMIC_ACQUIRE);
        if (cur_c > 0u && !c6_looks_slot_cp_ready(cur_c)) cur_c = 0u;
        __atomic_store_n(&g_c6.editor_user, (u32)u, __ATOMIC_RELEASE);
        __atomic_store_n(&g_c6.pre_open_slot, cur_c, __ATOMIC_RELEASE);
        __atomic_store_n(&g_c6.draft_slot, cur_c, __ATOMIC_RELEASE);
        __atomic_store_n(&g_c6.editor_open, 1u, __ATOMIC_RELEASE);
        /* A manual launch can restore a binding after the camera has already
         * drawn the base look. Reconcile on editor entry, not on every paint. */
        if (cur_c) {
            c6_apply_saved((u32)u,cur_c,1,0);
            c6_sat_inhibit_sync((u32)u, 1, 1);
            c6_trigger_live_cp_sync();
        } else {
            if (!__atomic_load_n(&g_c6.committed_slot[u], __ATOMIC_ACQUIRE)) {
                __atomic_fetch_and(&g_c6.restore_base_normal_mask, ~(1u << (u32)u), __ATOMIC_RELEASE);
                __atomic_fetch_and(&g_c6.restore_base_mr_mask, ~(1u << (u32)u), __ATOMIC_RELEASE);
            }
            c6_sat_inhibit_sync((u32)u, 0, 1);
        }
    } else {
        __atomic_store_n(&g_c6.editor_open, 0u, __ATOMIC_RELEASE);
    }
}

/* Only discard the preview we traversed in this same editor. */
static void c6_discard_preview(u32 u, int interrupted) {
    if (u>=C_USER_COUNT || !g_c6.opened_valid ||
        g_c6.opened_base>=C_STOCK_COUNT || g_c6.preview_base>=C_STOCK_COUNT ||
        c6_read_selecting_value_id()!=C_USER_FIRST_VID+u ||
        c6_read_base_locked(u)!=g_c6.preview_base) return;
    if (g_c6.preview_base!=g_c6.opened_base || (interrupted && g_c6.audition_dirty)) {
        c6_restore_native_snapshot();
        if (c6_read_base_locked(u)!=g_c6.opened_base) ++g_c6.model_errors;
        else ++g_c6.base_restores;
    }
}

__attribute__((used, noinline))
static void c6_on_close(void *ctrl, const u32 *next_screen_id) {
    if (next_screen_id && *next_screen_id != 0x221u) {
        u32 was_open = __atomic_exchange_n(&g_c6.editor_open, 0u, __ATOMIC_ACQ_REL);
        __atomic_store_n(&g_c6.last_presenter, (void *)0, __ATOMIC_RELEASE);
        /* Reconnect can close a draft. OK and LEFT already consumed editor_open. */
        if (was_open && (g_c6.draft_slot || g_c6.pre_open_slot || g_c6.audition_dirty)) {
            u32 u=g_c6.editor_user;
            __atomic_store_n(&g_c6.draft_slot,0u,__ATOMIC_RELEASE);
            ++g_c6.discarded;
            c6_discard_preview(u,1);
            c6_resume_binding(u,g_c6.pre_open_slot);
            c6_sat_inhibit_sync(u,c6_looks_slot_cp_ready(g_c6.pre_open_slot),1);
            c6_trigger_live_cp_sync();
        }
    }
    typedef void (*orig_fn)(void *, const u32 *);
    ((orig_fn)(g_c6.bias + RVA_FN_ON_CLOSE))(ctrl, next_screen_id);
    /* A native page restore may recall other stock rows too. Reconcile
     * only exact stock matches for still-bound users, after native close. */
    for (u32 i=0;i<C_USER_COUNT;++i) c6_reconcile(i);
}

__attribute__((used, noinline))
static u32 c6_on_ok(void *ctrl, const void *evt) {
    if (__atomic_load_n(&g_c6.editor_open, __ATOMIC_ACQUIRE) && evt &&
        *(const u32 *)((const u8 *)evt + 12u) == 0x10u) {
        __atomic_store_n(&g_c6.editor_open, 0u, __ATOMIC_RELEASE);
        c6_commit_editor_choice();
        c6_exit_editor(ctrl);
        return 1u;
    }
    typedef u32 (*orig_fn)(void *, const void *);
    return ((orig_fn)(g_c6.bias + RVA_FN_ON_OK))(ctrl, evt);
}

__attribute__((used, noinline))
static u32 c6_on_cancel(void *ctrl, const void *evt) {
    u32 was_open = 0u;
    u32 had_draft = g_c6.draft_slot;
    if (__atomic_load_n(&g_c6.editor_open, __ATOMIC_ACQUIRE)) {
        was_open = 1u;
        /* Draft changes never touch the committed binding. A missing asset
         * makes the draft fall back to stock, not an instruction to unbind. */
        __atomic_store_n(&g_c6.draft_slot, 0u, __ATOMIC_RELEASE);
        __atomic_store_n(&g_c6.editor_open, 0u, __ATOMIC_RELEASE);
        if (g_c6.pre_open_slot || had_draft || g_c6.audition_dirty)
            c6_discard_preview(g_c6.editor_user,0);
        __atomic_fetch_add(&g_c6.cancel_count, 1u, __ATOMIC_RELAXED);
    }
    typedef u32 (*orig_fn)(void *, const void *);
    u32 ret = ((orig_fn)(g_c6.bias + RVA_FN_ON_CANCEL))(ctrl, evt);
    if (was_open && (g_c6.pre_open_slot || g_c6.audition_dirty || had_draft)) {
        c6_resume_binding(g_c6.editor_user,g_c6.pre_open_slot);
        c6_sat_inhibit_sync(g_c6.editor_user,
            g_c6.pre_open_slot && c6_looks_slot_cp_ready(g_c6.pre_open_slot), 1);
        c6_trigger_live_cp_sync();
    }
    return ret;
}

/* Use native bounds/inhibition and native numeric labels. A draft can only
 * change the editor's snapshot. Never reuse adjusted values on a stock look. */
static int c6_adjustment_ready(void) {
    u32 u = __atomic_load_n(&g_c6.editor_user, __ATOMIC_ACQUIRE);
    u32 sl = __atomic_load_n(&g_c6.draft_slot, __ATOMIC_ACQUIRE);
    return u < C_USER_COUNT && c6_read_selecting_value_id() == C_USER_FIRST_VID + u &&
           c6_looks_slot_cp_ready(sl);
}

static u32 c6_adjust_step(void *ctrl, const void *evt, u64 action) {
    typedef u32 (*orig_fn)(void *, const void *);
    u32 field = c6_focus_field(ctrl);
    if (!field || field > 8u || !c6_adjustment_ready()) return 1u;
    if (field == 5u) c6_sat_inhibit_sync(g_c6.editor_user, 1, 1);
    if (c6_is_inhibited(ctrl)) return 1u;
    __atomic_store_n(&g_c6.adjustment_field, field, __ATOMIC_RELEASE);
    g_c6.audition_dirty = 1u;
    __atomic_fetch_add(&g_c6.adjustment_inputs, 1u, __ATOMIC_RELAXED);
    /* Only a bound PB draft over a monochrome base with PB-owned
     * saturation takes this path. No native step or delayed key retry. */
    u32 u=g_c6.editor_user;
    if (field==5u && (g_c6.sat_unblocked_mask&(1u<<u)) &&
        g_c6.pre_open_slot==g_c6.draft_slot && (g_c6.saved.tuned&(1u<<u)) &&
        g_c6.opened_valid && (g_c6.opened_base==8u || g_c6.opened_base==9u) &&
        c6_read_base_locked(u)==g_c6.opened_base) {
        struct c6_row before, after, actual;
        if (!c6_row_exchange(u,&before,0,0)) return 1u;
        after=before;
        int up=action==RVA_FN_ON_UP || action==RVA_FN_ON_DIAL_UP;
        after.v[4]+=up ? 1 : -1;
        if (!row_valid(&after) || !c6_row_exchange(u,&actual,&after,&before)) return 1u;
        ++g_c6.sat_steps;
        /* Keep the stock saturation property clean. Rebind the existing
         * slider synchronously, with no second adjustment or confirmation. */
        u32 slot=g_c6.pre_open_slot;
        if (!g_c6.editor_open || g_c6.editor_user!=u || g_c6.draft_slot!=slot ||
            !c6_adjustment_ready() || c6_focus_field(ctrl)!=5u) return 1u;
        ((orig_fn)(g_c6.bias+RVA_FN_ON_RIGHT))(ctrl,evt);
        if (!g_c6.editor_open || g_c6.editor_user!=u || g_c6.draft_slot!=slot ||
            c6_read_selecting_value_id()!=C_USER_FIRST_VID+u) return 1u;
        if (c6_focus_field(ctrl)==6u)
            ((orig_fn)(g_c6.bias+RVA_FN_ON_LEFT))(ctrl,evt);
        if (!g_c6.editor_open || g_c6.editor_user!=u || g_c6.draft_slot!=slot) return 1u;
        g_c6.adjustment_field=c6_focus_field(ctrl);
        if (g_c6.adjustment_field!=5u) ++g_c6.model_errors;
        c6_trigger_native_repaint();
        c6_trigger_live_cp_sync();
        return 1u;
    }
    return ((orig_fn)(g_c6.bias + action))(ctrl, evt);
}

/* The title presenter does not rebind the numeric strip. Traverse
 * exactly one focus step and return using the native handlers. Never
 * dispatch LEFT on the look field (that would accept the selection). */
static int c6_stock_focus_ok(void *ctrl,u32 u,u32 base,u32 field) {
    return g_c6.editor_open && g_c6.editor_user==u && !g_c6.draft_slot &&
           c6_read_selecting_value_id()==C_USER_FIRST_VID+u &&
           c6_read_base_locked(u)==base && c6_focus_field(ctrl)==field;
}

static int c6_refresh_stock(void *ctrl,const void *evt,u32 u,u32 base) {
    typedef u32 (*move_fn)(void *,const void *);
    if (!c6_stock_focus_ok(ctrl,u,base,0)) return 0;
    ((move_fn)(g_c6.bias+RVA_FN_ON_RIGHT))(ctrl,evt);
    if (!c6_stock_focus_ok(ctrl,u,base,1)) return 0;
    ((move_fn)(g_c6.bias+RVA_FN_ON_LEFT))(ctrl,evt);
    if (!c6_stock_focus_ok(ctrl,u,base,0)) return 0;
    g_c6.adjustment_field=0;
    return 1;
}

static u32 c6_handle_base_step(void *ctrl, const void *evt, u32 dir /* 0=UP, 1=DOWN */) {
    typedef u32 (*orig_fn)(void *, const void *);
    orig_fn orig = (orig_fn)(g_c6.bias + (dir ? RVA_FN_ON_DOWN : RVA_FN_ON_UP));

    if (!__atomic_load_n(&g_c6.editor_open, __ATOMIC_ACQUIRE)) return orig(ctrl, evt);
    if (c6_focus_field(ctrl) != 0u) {
        if (g_c6.draft_slot) return c6_adjust_step(ctrl, evt, dir ? RVA_FN_ON_DOWN : RVA_FN_ON_UP);
        return orig(ctrl, evt);
    }
    if (c6_is_inhibited(ctrl)) return g_c6.draft_slot ? 1u : orig(ctrl, evt);

    u32 u = __atomic_load_n(&g_c6.editor_user, __ATOMIC_ACQUIRE);
    if (u >= C_USER_COUNT || c6_read_selecting_slot() != C_SLOT_FIRST_SEL + u)
        return g_c6.draft_slot ? 1u : orig(ctrl, evt);

    u32 base = c6_read_base_locked(u);
    if (base >= C_STOCK_COUNT) return g_c6.draft_slot ? 1u : orig(ctrl, evt);

    u32 cur_sl = __atomic_load_n(&g_c6.draft_slot, __ATOMIC_ACQUIRE);
    if (cur_sl == 0u) {
        /* Currently on stock ST(0)..SE(9): enter custom slots at boundaries */
        u32 target = 0u;
        if (dir == 1u && base == 9u) target = c6_first_active_slot();
        else if (dir == 0u && base == 0u) target = c6_last_active_slot();
        if (target != 0u) {
            __atomic_store_n(&g_c6.draft_slot, target, __ATOMIC_RELEASE);
            c6_apply_saved(u,target,1,0);
            c6_sat_inhibit_sync(u, 1, 1);
            __atomic_fetch_add(&g_c6.enter_custom_count, 1u, __ATOMIC_RELAXED);
            c6_trigger_native_repaint();
            c6_trigger_live_cp_sync();
            return 1u;
        }
        u32 rc=orig(ctrl,evt);
        if (g_c6.editor_open && g_c6.editor_user==u)
            g_c6.preview_base=c6_read_base_locked(u);
        return rc;
    }

    if (g_c6.audition_dirty) {
        /* The native snapshot belongs to the entire editor session. Leaving
         * a bound LUT must not consume the only rollback for later ST -> MENU. */
        if (g_c6.pre_open_slot && g_c6.opened_valid && base==g_c6.opened_base) {
            struct c6_row current, previous;
            if (!c6_row_exchange(u,&current,0,0) ||
                !c6_row_exchange(u,&previous,&g_c6.opened_row,&current)) return 1u;
        } else {
            c6_restore_native_snapshot();
        }
        g_c6.audition_dirty = 0u;
        g_c6.preview_base=base=c6_read_base_locked(u);
        if (base >= C_STOCK_COUNT) return 1u;
    }
    /* Currently on custom slot cur_sl (1..10): step to next/prev custom slot or exit back to stock */
    u32 nxt_sl = (dir == 1u) ? c6_next_active_slot(cur_sl) : c6_prev_active_slot(cur_sl);
    if (nxt_sl != 0u) {
        __atomic_store_n(&g_c6.draft_slot, nxt_sl, __ATOMIC_RELEASE);
        c6_apply_saved(u,nxt_sl,1,0);
        c6_sat_inhibit_sync(u, 1, 1);
        __atomic_fetch_add(&g_c6.step_custom_count, 1u, __ATOMIC_RELAXED);
        c6_trigger_native_repaint();
        c6_trigger_live_cp_sync();
        return 1u;
    }

    /* Leave custom slot block back into stock ST..SE */
    __atomic_store_n(&g_c6.draft_slot, 0u, __ATOMIC_RELEASE);
    __atomic_fetch_add(&g_c6.exit_custom_count, 1u, __ATOMIC_RELAXED);
    c6_sat_inhibit_sync(u, 0, 1);
    if ((dir==1u && base==9u) || (dir==0u && base==0u)) {
        u32 rc=orig(ctrl,evt);
        if (g_c6.editor_open && g_c6.editor_user==u)
            g_c6.preview_base=c6_read_base_locked(u);
        return rc;
    }
    if (g_c6.pre_open_slot && g_c6.opened_valid && base==g_c6.opened_base &&
        !c6_refresh_stock(ctrl,evt,u,base)) return 1u;
    c6_trigger_native_repaint();
    c6_trigger_live_cp_sync();
    return 1u;
}

__attribute__((used, noinline))
static u32 c6_on_up(void *ctrl, const void *evt) {
    return c6_handle_base_step(ctrl, evt, 0u);
}

__attribute__((used, noinline))
static u32 c6_on_down(void *ctrl, const void *evt) {
    return c6_handle_base_step(ctrl, evt, 1u);
}

__attribute__((used, noinline))
static u32 c6_on_dial_up(void *ctrl, const void *evt) {
    if (__atomic_load_n(&g_c6.editor_open, __ATOMIC_ACQUIRE) && c6_focus_field(ctrl) == 0u) {
        return c6_handle_base_step(ctrl, evt, 1u);
    }
    typedef u32 (*orig_fn)(void *, const void *);
    if (g_c6.editor_open && g_c6.draft_slot)
        return c6_adjust_step(ctrl, evt, RVA_FN_ON_DIAL_UP);
    return ((orig_fn)(g_c6.bias + RVA_FN_ON_DIAL_UP))(ctrl, evt);
}

__attribute__((used, noinline))
static u32 c6_on_dial_down(void *ctrl, const void *evt) {
    if (__atomic_load_n(&g_c6.editor_open, __ATOMIC_ACQUIRE) && c6_focus_field(ctrl) == 0u) {
        return c6_handle_base_step(ctrl, evt, 0u);
    }
    typedef u32 (*orig_fn)(void *, const void *);
    if (g_c6.editor_open && g_c6.draft_slot)
        return c6_adjust_step(ctrl, evt, RVA_FN_ON_DIAL_DOWN);
    return ((orig_fn)(g_c6.bias + RVA_FN_ON_DIAL_DOWN))(ctrl, evt);
}

static u32 c6_move_focus(void *ctrl, const void *evt, u64 action) {
    typedef u32 (*orig_fn)(void *, const void *);
    orig_fn move = (orig_fn)(g_c6.bias + action);
    if (!g_c6.editor_open || !g_c6.draft_slot) return move(ctrl, evt);
    if (action == RVA_FN_ON_RIGHT && !c6_adjustment_ready()) return 1u;
    /* A synchronous native paint may happen inside move(). */
    __atomic_store_n(&g_c6.adjustment_field, 1u, __ATOMIC_RELEASE);
    u32 rc = move(ctrl, evt);
    if (g_c6.editor_open && g_c6.draft_slot) {
        u32 field = c6_focus_field(ctrl);
        __atomic_store_n(&g_c6.adjustment_field, field, __ATOMIC_RELEASE);
        if (field == 0u) c6_trigger_native_repaint();
    }
    return rc;
}

__attribute__((used, noinline))
static u32 c6_on_right(void *ctrl, const void *evt) {
    if (__atomic_load_n(&g_c6.editor_open, __ATOMIC_ACQUIRE) && c6_focus_field(ctrl) == 8u) {
        __atomic_store_n(&g_c6.editor_open, 0u, __ATOMIC_RELEASE);
        c6_commit_editor_choice();
        c6_exit_editor(ctrl);
        return 1u;
    }
    return c6_move_focus(ctrl, evt, RVA_FN_ON_RIGHT);
}

__attribute__((used, noinline))
static u32 c6_on_left(void *ctrl, const void *evt) {
    if (__atomic_load_n(&g_c6.editor_open, __ATOMIC_ACQUIRE) && c6_focus_field(ctrl) == 0u) {
        __atomic_store_n(&g_c6.editor_open, 0u, __ATOMIC_RELEASE);
        c6_commit_editor_choice();
        c6_exit_editor(ctrl);
        return 1u;
    }
    return c6_move_focus(ctrl, evt, RVA_FN_ON_LEFT);
}

__attribute__((used, noinline))
static u32 c6_on_delete_reset(void *ctrl, const void *evt) {
    if (__atomic_load_n(&g_c6.editor_open, __ATOMIC_ACQUIRE) &&
        __atomic_load_n(&g_c6.draft_slot, __ATOMIC_ACQUIRE) != 0u) {
        return 1u;
    }
    typedef u32 (*orig_fn)(void *, const void *);
    return ((orig_fn)(g_c6.bias + RVA_FN_ON_DELETE))(ctrl, evt);
}

/* ---- Patch Table Construction (5 Tramps + 19 Hooks = 24 Sites) ---- */
static void set_tramp_rec(struct pb_patch_record *r, u64 tramp_rva, u64 target_va) {
    memset(r, 0, sizeof(*r));
    r->rva = tramp_rva;
    r->len = 16u;
    r->flags = 1u;
    build_tramp16(r->after, target_va);
}

static void set_bl_rec(struct pb_patch_record *r, u64 call_rva, u64 orig_target, u64 tramp_rva) {
    memset(r, 0, sizeof(*r));
    r->rva = call_rva;
    r->len = 4u;
    r->flags = 1u;
    u32 before_bl = encode_bl(call_rva, orig_target);
    u32 after_bl  = encode_bl(call_rva, tramp_rva);
    memcpy(r->before, &before_bl, 4u);
    memcpy(r->after,  &after_bl,  4u);
}

static void set_relro_ptr_rec(struct pb_patch_record *r, u64 ptr_rva, u64 orig_fn_rva, u64 hook_va) {
    memset(r, 0, sizeof(*r));
    r->rva = ptr_rva;
    r->len = 8u;
    r->flags = 2u;
    u64 before_va = g_c6.bias + orig_fn_rva;
    memcpy(r->before, &before_va, 8u);
    memcpy(r->after,  &hook_va,   8u);
}

static void build_patch_tables(void) {
    set_tramp_rec(&g_c6.tramps[0], RVA_TRAMP_PRESENTER,     (u64)c6_editor_presenter_hook);
    set_tramp_rec(&g_c6.tramps[1], RVA_TRAMP_BACKUP_NORMAL, (u64)c6_backup_normal_guard);
    set_tramp_rec(&g_c6.tramps[2], RVA_TRAMP_BACKUP_MR,     (u64)c6_backup_mr_guard);
    set_tramp_rec(&g_c6.tramps[3], RVA_TRAMP_CP_CONVERT,    (u64)c6_ap_cp_mode_hook);
    set_tramp_rec(&g_c6.tramps[4], RVA_TRAMP_MAIN_LIST,     (u64)c6_main_list_presenter_hook);
    set_tramp_rec(&g_c6.tramps[5], RVA_TRAMP_SHOOT_ICON,    (u64)c6_shoot_icon_hook);

    set_bl_rec(&g_c6.hooks[0], RVA_CALL_PRESENTER_UPD, RVA_FN_PRESENTER_UPD, RVA_TRAMP_PRESENTER);
    set_bl_rec(&g_c6.hooks[1], RVA_CALL_BACKUP_NORMAL, RVA_FN_BACKUP_NORMAL, RVA_TRAMP_BACKUP_NORMAL);
    set_bl_rec(&g_c6.hooks[2], RVA_CALL_BACKUP_MR,     RVA_FN_BACKUP_MR,     RVA_TRAMP_BACKUP_MR);
    set_bl_rec(&g_c6.hooks[3], RVA_CALL_CP_CONV_LIVE,  RVA_FN_CP_CONVERT,    RVA_TRAMP_CP_CONVERT);
    set_bl_rec(&g_c6.hooks[4], RVA_CALL_CP_CONV_BULK,  RVA_FN_CP_CONVERT,    RVA_TRAMP_CP_CONVERT);
    set_bl_rec(&g_c6.hooks[5], RVA_CALL_MAIN_LIST_UPD, RVA_FN_MAIN_LIST_UPD, RVA_TRAMP_MAIN_LIST);
    set_bl_rec(&g_c6.hooks[6], RVA_CALL_SHOOT_ICON,    RVA_FN_VIEW_IMG_INIT, RVA_TRAMP_SHOOT_ICON);

    set_relro_ptr_rec(&g_c6.hooks[7],  RVA_PTR_ON_OPEN,      RVA_FN_ON_OPEN,      (u64)c6_on_open);
    set_relro_ptr_rec(&g_c6.hooks[8],  RVA_PTR_ON_CLOSE,     RVA_FN_ON_CLOSE,     (u64)c6_on_close);
    set_relro_ptr_rec(&g_c6.hooks[9],  RVA_PTR_ON_OK,        RVA_FN_ON_OK,        (u64)c6_on_ok);
    set_relro_ptr_rec(&g_c6.hooks[10], RVA_PTR_ON_CANCEL,    RVA_FN_ON_CANCEL,    (u64)c6_on_cancel);
    set_relro_ptr_rec(&g_c6.hooks[11], RVA_PTR_ON_UP,        RVA_FN_ON_UP,        (u64)c6_on_up);
    set_relro_ptr_rec(&g_c6.hooks[12], RVA_PTR_ON_DOWN,      RVA_FN_ON_DOWN,      (u64)c6_on_down);
    set_relro_ptr_rec(&g_c6.hooks[13], RVA_PTR_ON_DIAL_UP,   RVA_FN_ON_DIAL_UP,   (u64)c6_on_dial_up);
    set_relro_ptr_rec(&g_c6.hooks[14], RVA_PTR_ON_DIAL_DOWN, RVA_FN_ON_DIAL_DOWN, (u64)c6_on_dial_down);
    set_relro_ptr_rec(&g_c6.hooks[15], RVA_PTR_ON_RIGHT,     RVA_FN_ON_RIGHT,     (u64)c6_on_right);
    set_relro_ptr_rec(&g_c6.hooks[16], RVA_PTR_ON_LEFT,      RVA_FN_ON_LEFT,      (u64)c6_on_left);
    set_relro_ptr_rec(&g_c6.hooks[17], RVA_PTR_ON_DELETE,    RVA_FN_ON_DELETE,    (u64)c6_on_delete_reset);
    set_relro_ptr_rec(&g_c6.hooks[18], RVA_PTR_ROW_ICON_UTIL,  RVA_FN_ROW_ICON_ORIG, (u64)c6_row_icon_id_hook);
    set_relro_ptr_rec(&g_c6.hooks[19], RVA_PTR_ROW_ICON_CACHE, RVA_FN_ROW_ICON_ORIG, (u64)c6_row_icon_id_hook);
}

static int read_c16_bases_safe(const struct pb_host_api *host, u32 out_bases[C_USER_COUNT]) {
    if (!host || !host->app_bias || !host->mem_read_safe) return -22;
    for (u32 u = 0u; u < C_USER_COUNT; ++u) {
        u32 v = 0xffffffffu;
        if (host->mem_read_safe(host->app_bias + RVA_BSS_C1_BASE + (u64)u * 4u, &v, 4u) != 0) return -14;
        out_bases[u] = v;
    }
    return 0;
}

#include "pb_c6_photo_hook.h"

static long c6_handle_resource(const struct pb_host_api *host, struct pb_resource_request *r) {
    if (!r || r->version != PB_RESOURCE_ABI) return -95;
    r->output_bytes = 0;

    if (r->action == PB_RESOURCE_DESCRIBE) {
        if (!r->output || r->output_cap < 256u) return -27;
        struct pb_buf j;
        jb_init(&j, (char *)r->output, r->output_cap);
        jb_str(&j, "{\"app_id\":\"com.powerbox.c1_nc_trial\",\"slot_count\":0,\"named\":[\"c1_nc_status\",\"row_icons\"]}");
        r->output_bytes = j.len;
        pb_strcopy(r->content_type, "application/json", sizeof(r->content_type));
        return 0;
    }

    if (r->action == PB_RESOURCE_LIST) {
        if (!r->output || r->output_cap < 16u) return -27;
        struct pb_buf j;
        jb_init(&j, (char *)r->output, r->output_cap);
        jb_str(&j, "[]");
        r->output_bytes = j.len;
        pb_strcopy(r->content_type, "application/json", sizeof(r->content_type));
        return 0;
    }

    if (r->action == PB_RESOURCE_CLEANUP) {
        bind6_cleanup_files();
        return 0;
    }

    if (r->action == PB_RESOURCE_READ && !r->slot && r->name && pb_streq(r->name,"row_icons",32u)) {
        const u32 bytes=8u+C_USER_COUNT*(1u+PB_LOOK_ICON_BYTES);
        if (!r->output || r->output_cap<bytes) return -27;
        u8 *dst=r->output;
        memset(dst,0,bytes);
        memcpy(dst,"PBROW001",8);
        for (u32 i=0;i<C_USER_COUNT;i++) {
            u8 *row=dst+8u+i*(1u+PB_LOOK_ICON_BYTES);
            row[0]=(u8)c6_row_icon(i,row+1);
        }
        r->output_bytes=bytes;
        pb_strcopy(r->content_type,"application/octet-stream",sizeof(r->content_type));
        return 0;
    }

    if (r->action == PB_RESOURCE_READ && !r->slot && r->name && pb_streq(r->name, "c1_nc_status", 32u)) {
        if (!r->output || r->output_cap < 1536u) return -27;
        u32 live_bases[C_USER_COUNT] = {99,99,99,99,99,99};
        int rrc = read_c16_bases_safe(host, live_bases);
        u32 act_mask = c6_active_slot_mask();
        struct pb_buf j;
        jb_init(&j, (char *)r->output, r->output_cap);
        jb_str(&j, "{\"version\":\"" "3.2.26" "\",\"hooks_installed\":"); jb_u64(&j, g_c6.hooks_installed);
        jb_str(&j, ",\"disk_slot_mask\":"); jb_u64(&j, g_c6.slot_mask);
        jb_str(&j, ",\"disk_slot_count\":"); jb_u64(&j, g_c6.slot_count);
        jb_str(&j, ",\"active_cp_slot_mask\":"); jb_u64(&j, act_mask);
        jb_str(&j, ",\"live_read_rc\":"); jb_i64(&j, (i64)rrc);
        jb_str(&j, ",\"editor_open\":"); jb_u64(&j, __atomic_load_n(&g_c6.editor_open, __ATOMIC_ACQUIRE));
        jb_str(&j, ",\"editor_user\":"); jb_u64(&j, __atomic_load_n(&g_c6.editor_user, __ATOMIC_ACQUIRE));
        jb_str(&j, ",\"draft_slot\":"); jb_u64(&j, __atomic_load_n(&g_c6.draft_slot, __ATOMIC_ACQUIRE));
        jb_str(&j, ",\"committed_slots\":[");
        for (u32 u = 0u; u < C_USER_COUNT; ++u) {
            if (u) jb_str(&j, ",");
            jb_u64(&j, __atomic_load_n(&g_c6.committed_slot[u], __ATOMIC_ACQUIRE));
        }
        jb_str(&j, "],\"live_bases\":[");
        for (u32 u = 0u; u < C_USER_COUNT; ++u) {
            if (u) jb_str(&j, ",");
            jb_u64(&j, live_bases[u]);
        }
        jb_str(&j, "],\"persist_seq\":"); jb_u64(&j, g_c6.persist_seq);
        jb_str(&j, ",\"persist_writes\":"); jb_u64(&j, g_c6.persist_writes);
        jb_str(&j, ",\"persist_errors\":"); jb_u64(&j, g_c6.persist_errors);
        jb_str(&j, ",\"enter_custom\":"); jb_u64(&j, g_c6.enter_custom_count);
        jb_str(&j, ",\"step_custom\":"); jb_u64(&j, g_c6.step_custom_count);
        jb_str(&j, ",\"exit_custom\":"); jb_u64(&j, g_c6.exit_custom_count);
        jb_str(&j, ",\"commit_custom\":"); jb_u64(&j, g_c6.commit_custom_count);
        jb_str(&j, ",\"commit_stock\":"); jb_u64(&j, g_c6.commit_stock_count);
        jb_str(&j, ",\"cancel\":"); jb_u64(&j, g_c6.cancel_count);
        jb_str(&j, ",\"paint_custom\":"); jb_u64(&j, g_c6.paint_custom_count);
        jb_str(&j, ",\"paint_stock\":"); jb_u64(&j, g_c6.paint_stock_count);
        jb_str(&j, ",\"paint_main_custom\":"); jb_u64(&j, g_c6.paint_main_custom_count);
        jb_str(&j, ",\"direct_repaints\":"); jb_u64(&j, g_c6.direct_repaint_count);
        jb_str(&j, ",\"live_cp_syncs\":"); jb_u64(&j, g_c6.live_cp_sync_count);
        jb_str(&j, ",\"preview_requests\":"); jb_u64(&j, g_c6.preview_requests);
        jb_str(&j, ",\"preview_conversions\":"); jb_u64(&j, g_c6.preview_conversions);
        jb_str(&j, ",\"adjustment_field\":"); jb_u64(&j, g_c6.editor_open ? g_c6.adjustment_field : 0u);
        jb_str(&j, ",\"adjustment_inputs\":"); jb_u64(&j, g_c6.adjustment_inputs);
        jb_str(&j, ",\"sat_steps\":"); jb_u64(&j, g_c6.sat_steps);
        jb_str(&j, ",\"base_restores\":"); jb_u64(&j, g_c6.base_restores);
        jb_str(&j, ",\"discarded\":"); jb_u64(&j, g_c6.discarded);
        jb_str(&j, ",\"adjustment_scope\":\"user_binding\"");
        jb_str(&j, ",\"short_registered\":"); jb_u64(&j,g_c6.short_registered);
        jb_str(&j, ",\"outer_registered\":"); jb_u64(&j,g_c6.outer_registered);
        jb_str(&j, ",\"main_user\":"); jb_u64(&j,(u32)(c6_main_user()+1));
        jb_str(&j, ",\"outer_calls\":"); jb_u64(&j,g_c6.outer_calls);
        jb_str(&j, ",\"initial_list_requests\":"); jb_u64(&j,g_c6.initial_list_requests);
        jb_str(&j, ",\"initial_view_requests\":"); jb_u64(&j,g_c6.initial_view_requests);
        jb_str(&j, ",\"outer_hits\":"); jb_u64(&j,g_c6.outer_hits);
        jb_str(&j, ",\"reconciled\":"); jb_u64(&j,g_c6.reconciled);
        jb_str(&j, ",\"matched_mask\":");
        u32 matched=0;
        if (g_c6.hooks_installed && !g_c6.editor_open) {
            for (u32 u=0;u<C_USER_COUNT;++u) {
                if (!(g_c6.applied&(1u<<u))) continue;
                u32 i=0;
                for (;i<8;++i) {
                    int x=0;
                    if (host->mem_read_safe(host->app_bias+RVA_BSS_C1_OPT0+i*RVA_BSS_C1_OPT_STRIDE+4*u,&x,4) ||
                        x!=g_c6.saved.rows[u].v[i]) break;
                }
                if (i==8) matched|=1u<<u;
            }
        }
        jb_u64(&j,matched);
        jb_str(&j, ",\"model_errors\":"); jb_u64(&j,g_c6.model_errors);
        jb_str(&j, ",\"applied_mask\":"); jb_u64(&j,g_c6.applied);
        jb_str(&j, ",\"saved_tunes\":[");
        for (u32 i=0;i<C_USER_COUNT;++i) {
            if (i) jb_str(&j,",");
            if (!(g_c6.saved.tuned&(1u<<i))) { jb_str(&j,"null"); continue; }
            jb_str(&j,"[");
            for (u32 k=0;k<8;++k) {
                if (k) jb_str(&j,",");
                jb_i64(&j,g_c6.saved.rows[i].v[k]);
            }
            jb_str(&j,"]");
        }
        jb_str(&j,"]");
        jb_str(&j, ",\"cp_custom_emitted\":"); jb_u64(&j, g_c6.cp_custom_emitted_count);
        jb_str(&j, ",\"cp_stock_forwarded\":"); jb_u64(&j, g_c6.cp_stock_forwarded_count);
        jb_str(&j, ",\"blocked_backup_normal\":"); jb_u64(&j, g_c6.blocked_backup_normal);
        jb_str(&j, ",\"blocked_backup_mr\":"); jb_u64(&j, g_c6.blocked_backup_mr);
        jb_str(&j, ",\"out_of_range_blocked\":"); jb_u64(&j, g_c6.out_of_range_blocked);
        jb_str(&j, ",\"other_backup_forwarded\":"); jb_u64(&j, g_c6.other_backup_forwarded);
        jb_str(&j, ",\"restore_base_forwarded\":"); jb_u64(&j, g_c6.restore_base_forwarded);
        jb_str(&j, ",\"row_icon_queries\":"); jb_u64(&j, g_c6.row_icon_queries);
        jb_str(&j, ",\"row_icon_hits\":"); jb_u64(&j, g_c6.row_icon_hits);
        jb_str(&j, ",\"row_icon_created\":"); jb_u64(&j, g_c6.row_icon_created);
        jb_str(&j, ",\"row_icon_skips\":"); jb_u64(&j, g_c6.row_icon_skips);
        jb_str(&j, ",\"row_icon_errors\":"); jb_u64(&j, g_c6.row_icon_errors);
        jb_str(&j, ",\"row_icon_last_err\":"); jb_i64(&j, (i64)g_c6.row_icon_last_err);
        jb_str(&j, ",\"row_icon_bmp_bytes\":"); jb_u64(&j, g_c6.row_icon_bmp_bytes);
        jb_str(&j, ",\"row_icon_ids\":[");
        for (u32 u = 0u; u < C_USER_COUNT; ++u) {
            if (u) jb_str(&j, ",");
            jb_str(&j, "[");
            jb_u64(&j, g_c6.row_sprites[u][0].valid ? g_c6.row_sprites[u][0].res_id : 0u);
            jb_str(&j, ",");
            jb_u64(&j, g_c6.row_sprites[u][1].valid ? g_c6.row_sprites[u][1].res_id : 0u);
            jb_str(&j, "]");
        }
        jb_str(&j, "],\"shoot_icon_queries\":"); jb_u64(&j, g_c6.shoot_icon_queries);
        jb_str(&j, ",\"shoot_icon_hits\":"); jb_u64(&j, g_c6.shoot_icon_hits);
        jb_str(&j, ",\"shoot_icon_created\":"); jb_u64(&j, g_c6.shoot_icon_created);
        jb_str(&j, ",\"shoot_icon_errors\":"); jb_u64(&j, g_c6.shoot_icon_errors);
        jb_str(&j, ",\"shoot_icon_last_err\":"); jb_i64(&j, (i64)g_c6.shoot_icon_last_err);
        jb_str(&j, ",\"shoot_icon_bmp_bytes\":"); jb_u64(&j, g_c6.shoot_icon_bmp_bytes);
        jb_str(&j, ",\"shoot_icon_ids\":[");
        for (u32 u = 0u; u < C_USER_COUNT; ++u) {
            if (u) jb_str(&j, ",");
            jb_str(&j, "[");
            jb_u64(&j, g_c6.shoot_sprites[u][0].valid ? g_c6.shoot_sprites[u][0].res_id : 0u);
            jb_str(&j, ",");
            jb_u64(&j, g_c6.shoot_sprites[u][1].valid ? g_c6.shoot_sprites[u][1].res_id : 0u);
            jb_str(&j, "]");
        }
        jb_str(&j, "],\"sat_inhibited\":[");
        for (u32 u = 0u; u < C_USER_COUNT; ++u) {
            u8 inh = 255u;
            if (host && host->app_bias && host->mem_read_safe) {
                (void)host->mem_read_safe(host->app_bias + RVA_BSS_C1_SAT_INH + (u64)u * 12u, &inh, 1u);
            }
            if (u) jb_str(&j, ",");
            jb_u64(&j, inh);
        }
        jb_str(&j, "],\"sat_unblocked_mask\":"); jb_u64(&j, g_c6.sat_unblocked_mask);
        c6_photo_append_status_json(&j);
        jb_str(&j, ",\"boot_gen\":"); jb_u64(&j, host ? host->boot_generation : 0u);
        jb_str(&j, "}");
        r->output_bytes = j.len;
        pb_strcopy(r->content_type, "application/json", sizeof(r->content_type));
        return 0;
    }

    return -95;
}

__attribute__((visibility("default")))
long lut_editor_entry(const struct pb_host_api *host, u32 op, u32 phase_idx, void *arg) {
    (void)phase_idx;
    if (!host || host->abi_version != PB_ABI_VER) return PB_ERR_FATAL;

    if (op == PB_OP_RESOURCE) {
        return c6_handle_resource(host, (struct pb_resource_request *)arg);
    }

    struct pb_phase_result *res = (struct pb_phase_result *)arg;

    if (op == PB_OP_PROBE) {
        if (!host->app_bias || (host->app_bias & 4095u) ||
            !host->mem_read_safe || !host->patch_apply || !host->patch_revert) {
            if (res) res->detail = 0x43363031ULL;
            return PB_ERR_FATAL;
        }
        return PB_OK;
    }

    if (op == PB_OP_STATUS) {
        struct pb_app_status *st = (struct pb_app_status *)arg;
        if (!st) return PB_ERR_FATAL;
        st->running = g_c6.hooks_installed;
        st->hot_stop_ready = (g_c6.hooks_installed && !__atomic_load_n(&g_c6.editor_open, __ATOMIC_ACQUIRE) && !__atomic_load_n(&g_photo.in_flight, __ATOMIC_ACQUIRE)) ? 1u : 0u;
        st->generation = g_c6.boot_generation;
        st->detail = ((u64)g_c6.cp_custom_emitted_count << 32) |
                     ((u64)g_c6.slot_mask << 16) |
                     (u64)g_c6.hooks_installed;
        return PB_OK;
    }

    if (op == PB_OP_STOP) {
        if (!g_c6.hooks_installed) return PB_OK_ALREADY;
        if (__atomic_load_n(&g_c6.editor_open, __ATOMIC_ACQUIRE)) {
            if (res) res->detail = 0x43363136ULL;
            return PB_ERR_FATAL;
        }
        __atomic_store_n(&g_c6.draft_slot, 0u, __ATOMIC_RELEASE);
        __atomic_store_n(&g_c6.restore_base_normal_mask, 0u, __ATOMIC_RELEASE);
        __atomic_store_n(&g_c6.restore_base_mr_mask, 0u, __ATOMIC_RELEASE);
        u64 det = 0;
        for (u32 i=0;i<C_USER_COUNT;++i) c6_sat_inhibit_sync(i, 0, 0);
        if (!c6_outer_release()) return PB_ERR_FATAL;
        for (u32 i=0;i<C_USER_COUNT;++i) c6_release_row(i);
        long rcp = c6_photo_revert_hooks(host, &det);
        if (rcp != PB_OK) {
            if (res) res->detail = 0x52300000ULL | (det & 0xffffu);
            return PB_ERR_UNCERTAIN;
        }
        long rc1 = host->patch_revert(g_c6.hooks, C_HOOK_COUNT, &det);
        if (rc1 != PB_OK) {
            if (res) res->detail = 0x52310000ULL | (det & 0xffffu);
            return PB_ERR_UNCERTAIN;
        }
        __atomic_store_n(&g_c6.hooks_installed, 0u, __ATOMIC_RELEASE);
        sleep_ms(20u);
        long rc2 = host->patch_revert(g_c6.tramps, C_TRAMP_COUNT, &det);
        if (rc2 != PB_OK) {
            if (res) res->detail = 0x52320000ULL | (det & 0xffffu);
            return PB_ERR_UNCERTAIN;
        }
        c6_release_row_sprites();
        if (res) res->detail = C_TRAMP_COUNT + C_HOOK_COUNT;
        return PB_OK;
    }

    if (op == PB_OP_PHASE_RUN) {
        if (g_c6.hooks_installed) {
            if (res) res->detail = C_TRAMP_COUNT + C_HOOK_COUNT;
            return PB_OK_ALREADY;
        }
        if (!host->app_bias || (host->app_bias & 4095u) ||
            !host->mem_read_safe || !host->patch_apply || !host->patch_revert) {
            if (res) res->detail = 0x43363032ULL;
            return PB_ERR_FATAL;
        }

        memset(&g_c6, 0, sizeof(g_c6));
        memset(&g_photo, 0, sizeof(g_photo));
        g_c6.bias = host->app_bias;
        g_c6.boot_generation = host->boot_generation;
        g_c6.host = host;

        c6_scan_disk_slots();
        if (g_c6.slot_count == 0u) {
            if (res) res->detail = 0x43363033ULL; /* No valid .pblook slots on disk */
            return PB_ERR_FATAL;
        }
        bind6_load_ab();
        build_patch_tables();

        u64 det = 0;
        long rc1 = host->patch_apply(g_c6.tramps, C_TRAMP_COUNT, &det);
        if (rc1 != PB_OK && rc1 != PB_OK_ALREADY) {
            if (res) res->detail = 0x41310000ULL | (det & 0xffffu);
            return rc1;
        }
        __atomic_store_n(&g_c6.hooks_installed, 1u, __ATOMIC_RELEASE);
        long rc2 = host->patch_apply(g_c6.hooks, C_HOOK_COUNT, &det);
        if (rc2 != PB_OK && rc2 != PB_OK_ALREADY) {
            __atomic_store_n(&g_c6.hooks_installed, 0u, __ATOMIC_RELEASE);
            (void)host->patch_revert(g_c6.tramps, C_TRAMP_COUNT, &det);
            if (res) res->detail = 0x41320000ULL | (det & 0xffffu);
            return rc2;
        }

        for (u32 i=0;i<C_USER_COUNT;++i) {
            c6_apply_saved(i,g_c6.committed_slot[i],0,0);
            if (g_c6.committed_slot[i] && c6_looks_slot_cp_ready(g_c6.committed_slot[i])) {
                c6_sat_inhibit_sync(i, 1, 0);
            }
        }
        /* Both captions must point to the same active base. The first saved row may
         * differ from the active one after a restart. */
        int active=c6_main_user();
        if (active>=0 && g_c6.committed_slot[active]) {
            c6_outer_register(active);
            __atomic_store_n(&g_c6.initial_list_user,(u32)active+1u,__ATOMIC_RELEASE);
        } else {
            for (u32 i=0;i<C_USER_COUNT;++i) {
                if (g_c6.committed_slot[i]) { c6_outer_register((int)i); break; }
            }
        }
        c6_photo_install_hooks(host);
        g_c6.init_c1_base = c6_read_base_locked(0u);
        if (res) res->detail = ((u64)g_c6.slot_mask << 16) | (C_TRAMP_COUNT + C_HOOK_COUNT);
        return PB_OK;
    }

    return PB_ERR_NOTSUP;
}
