#ifndef PB_MENU_DATA_H
#define PB_MENU_DATA_H

#define PB_MENU_TITLE_COUNT 4u
#define PB_MENU_TITLE_BYTES 24u
#define PB_MENU_UPDATES_PER_BOOT 32u

struct pb_menu_data {
    u8 magic[8];
    u32 min_core;
    u32 max_core;
    char titles[PB_MENU_TITLE_COUNT][PB_MENU_TITLE_BYTES];
};
_Static_assert(sizeof(struct pb_menu_data) == 112u, "pb_menu_data size");

struct pb_menu_revision {
    u64 version;
    struct pb_menu_data data;
};

#define PB_MENU_PACKAGE_BYTES (sizeof(struct pb_pkg_header) + sizeof(struct pb_manifest_hdr) + sizeof(struct pb_menu_data))

static const char *const g_pb_menu_slots[2] = {"/setting/pb/core/menu.a", "/setting/pb/core/menu.b"};
/* Sony can retain title pointers until paint. A published revision stays immutable until reboot. */
static struct pb_menu_revision g_pb_menu_revisions[1u + PB_MENU_UPDATES_PER_BOOT];
static const struct pb_menu_revision *g_pb_menu_saved;
static const struct pb_menu_revision *g_pb_menu_active;
static u32 g_pb_menu_revision_count = 1u; /* Entry zero is reserved for the boot revision. */
static u32 g_pb_menu_next_slot;
static u32 g_pb_menu_installing;

static int pb_menu_valid_title(const char title[PB_MENU_TITLE_BYTES]) {
    u32 len = pb_strlen(title, PB_MENU_TITLE_BYTES);
    if (!len || len == PB_MENU_TITLE_BYTES) return 0;
    for (u32 i = len; i < PB_MENU_TITLE_BYTES; ++i) {
        if (title[i]) return 0;
    }
    for (u32 i = 0; i < len;) {
        u32 cp = (u8)title[i++];
        if (cp >= 0x20u && cp <= 0x7eu) continue;
        if (cp < 0xc2u || cp > 0xf4u) return 0;
        u32 extra = cp < 0xe0u ? 1u : (cp < 0xf0u ? 2u : 3u);
        u32 min = extra == 1u ? 0x80u : (extra == 2u ? 0x800u : 0x10000u);
        cp &= (1u << (6u - extra)) - 1u;
        if (extra > len - i) return 0;
        for (u32 j = 0; j < extra; ++j) {
            u32 byte = (u8)title[i++];
            if ((byte & 0xc0u) != 0x80u) return 0;
            cp = (cp << 6u) | (byte & 0x3fu);
        }
        if (cp < min || cp < 0xa0u || cp > 0x10ffffu || (cp >= 0xd800u && cp <= 0xdfffu)) return 0;
    }
    return 1;
}

static long pb_menu_decode_data(const u8 *buf, const struct pb_loaded_app *pkg,
                                struct pb_menu_revision *out) {
    if (pkg->hdr.kind != PB_KIND_MENU_UPDATE || !pkg->hdr.version_code ||
        !pb_streq(pkg->man.app_id, "com.powerbox.menu", 32) ||
        pkg->hdr.total_bytes != PB_MENU_PACKAGE_BYTES ||
        pkg->hdr.manifest_bytes != sizeof(pkg->man) ||
        pkg->hdr.payload_off != sizeof(pkg->hdr) + sizeof(pkg->man) ||
        pkg->hdr.payload_bytes != sizeof(out->data) ||
        pkg->hdr.aux_off != PB_MENU_PACKAGE_BYTES || pkg->hdr.aux_bytes ||
        pkg->man.phase_count || pkg->man.dep_count || pkg->man.claim_count ||
        pkg->man.requires_base_mask || pkg->man.capabilities_mask) return -22;
    memcpy(&out->data, buf + pkg->hdr.payload_off, sizeof(out->data));
    if (!pb_memeq(out->data.magic, (const u8 *)"PBMENU01", 8u)) return -22;
    if (out->data.min_core > PB_CORE_VERSION_CODE || out->data.max_core < PB_CORE_VERSION_CODE) return -95;
    for (u32 i = 0; i < PB_MENU_TITLE_COUNT; ++i) {
        if (!pb_menu_valid_title(out->data.titles[i])) return -22;
    }
    out->version = pkg->hdr.version_code;
    return 0;
}

static void pb_menu_load_data(void) {
    for (u32 slot = 0; slot < 2u; ++slot) {
        struct pb_loaded_app pkg;
        struct pb_menu_revision candidate;
        u8 raw[PB_MENU_PACKAGE_BYTES], digest[32];
        u64 bytes = 0;
        if (pb_read_all(g_pb_menu_slots[slot], raw, sizeof(raw), &bytes) != 0 ||
            bytes != sizeof(raw) || pb_validate_pkg_buffer(raw, bytes, &pkg, digest) != 0 ||
            pb_menu_decode_data(raw, &pkg, &candidate) != 0) continue;
        if (candidate.version > g_pb_menu_revisions[0].version) {
            g_pb_menu_revisions[0] = candidate;
            g_pb_menu_next_slot = slot ^ 1u;
        }
    }
    if (g_pb_menu_revisions[0].version) {
        __atomic_store_n(&g_pb_menu_saved, &g_pb_menu_revisions[0], __ATOMIC_RELEASE);
        __atomic_store_n(&g_pb_menu_active, &g_pb_menu_revisions[0], __ATOMIC_RELEASE);
    }
}

static u64 pb_menu_active_version(void) {
    const struct pb_menu_revision *active = __atomic_load_n(&g_pb_menu_active, __ATOMIC_ACQUIRE);
    return active ? active->version : 0u;
}

static u64 pb_menu_saved_version(void) {
    const struct pb_menu_revision *saved = __atomic_load_n(&g_pb_menu_saved, __ATOMIC_ACQUIRE);
    return saved ? saved->version : 0u;
}

static void pb_menu_activate_data(void) {
    const struct pb_menu_revision *saved = __atomic_load_n(&g_pb_menu_saved, __ATOMIC_ACQUIRE);
    __atomic_store_n(&g_pb_menu_active, saved, __ATOMIC_RELEASE);
}

static long pb_menu_install_data(const u8 *buf, u64 sz, const struct pb_loaded_app *pkg) {
    struct pb_menu_revision candidate;
    if (g_log.safe_mode || (g_cfg.flags & PB_CFG_MENU_QUARANTINED)) return -13;
    if (g_menu_mount_rc != 0) return -19;
    long rc = pb_menu_decode_data(buf, pkg, &candidate);
    if (rc != 0) return rc;
    if (__atomic_exchange_n(&g_pb_menu_installing, 1u, __ATOMIC_ACQUIRE)) return -16;
    u64 saved = pb_menu_saved_version();
    if (saved != pb_menu_active_version()) {
        rc = -16;
    } else if (candidate.version <= saved) {
        rc = -114;
    } else if (g_pb_menu_revision_count > PB_MENU_UPDATES_PER_BOOT) {
        rc = -28;
    } else {
        const char *tmp = "/setting/pb/staging/menu.tmp";
        u8 check[PB_MENU_PACKAGE_BYTES];
        u64 read_bytes = 0;
        pb_ensure_dirs();
        rc = pb_write_sync(tmp, buf, sz);
        if (rc == 0) rc = pb_read_all(tmp, check, sizeof(check), &read_bytes);
        if (rc == 0 && (read_bytes != sz || !pb_memeq(buf, check, sz))) rc = -74;
        if (rc == 0) {
            rc = pb_sc(SYS_RENAMEAT, AT_FDCWD, (long)tmp, AT_FDCWD,
                       (long)g_pb_menu_slots[g_pb_menu_next_slot], 0, 0);
        }
        if (rc == 0) {
            struct pb_menu_revision *next = &g_pb_menu_revisions[g_pb_menu_revision_count++];
            *next = candidate;
            g_pb_menu_next_slot ^= 1u;
            __atomic_store_n(&g_pb_menu_saved, next, __ATOMIC_RELEASE);
        } else {
            (void)pb_sc(SYS_UNLINKAT, AT_FDCWD, (long)tmp, 0, 0, 0, 0);
        }
    }
    __atomic_store_n(&g_pb_menu_installing, 0u, __ATOMIC_RELEASE);
    return rc;
}
#endif
