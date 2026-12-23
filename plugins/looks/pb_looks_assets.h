/* PowerBox 1.0.8 Decoupled Resource Handler for com.powerbox.looks (10 .pblook slots).
 *
 * Implements PB_OP_RESOURCE (DESCRIBE, LIST, READ, WRITE, DELETE, CLEANUP) completely
 * inside the plugin so it runs cleanly on the live hardware-verified PowerBox 1.0.8 base
 * without requiring core firmware changes.
 */
#ifndef PB_LOOKS_ASSETS_H
#define PB_LOOKS_ASSETS_H

#include "pb_freestanding.h"
#include "pb_json.h"
#include "pb_look_format.h"

#ifndef SYS_MKDIRAT
#define SYS_MKDIRAT 34
#endif
#ifndef SYS_UNLINKAT
#define SYS_UNLINKAT 35
#endif

#define LOOKS_ASSET_APP_ID "com.powerbox.looks"
#define LOOKS_MAX_FILE_BYTES 16384u

static void looks_asset_path(char path[160], u32 slot, const char *ext) {
    struct pb_buf b;
    jb_init(&b, path, 160u);
    jb_str(&b, "/setting/pb/assets/" LOOKS_ASSET_APP_ID "/slot");
    if (slot < 10u) jb_raw(&b, "0", 1u);
    jb_u64(&b, slot);
    jb_str(&b, ext);
}

#ifndef PB_NC_INNER_TRIAL
static long looks_remove(const char *path) {
    long rc = pb_sc(SYS_UNLINKAT, AT_FDCWD, (long)path, 0, 0, 0, 0);
    return rc == -2 ? 0 : rc;
}

static long looks_asset_delete(u32 slot) {
    if (slot < 1u || slot > 10u) return -22;
    char path[160];
    static const char *const exts[4] = {".pblook", ".pblook.tmp", ".name", ".label"};
    for (u32 i = 0; i < 4u; ++i) {
        looks_asset_path(path, slot, exts[i]);
        long rc = looks_remove(path);
        if (rc) return rc;
    }
    return 0;
}

static long looks_asset_write(struct pb_resource_request *r) {
    if (r->slot<1 || r->slot>10 || !r->input || r->input_bytes < 64u || r->input_bytes > LOOKS_MAX_FILE_BYTES) return -22;
    const struct pb_look_file_hdr *lhdr = 0;
    const struct pb_look_meta *lmeta = 0;
    long vrc = pb_look_validate(r->input, (size_t)r->input_bytes, &lhdr, &lmeta, 0, 0);
    if (vrc != 0) return vrc;
    /* Legacy files remain readable, never accept them for a new write. */
    if (lhdr->version != PB_LOOK_CATALOG_VER) return -22;

    static const char *const dirs[3] = {
        "/setting/pb",
        "/setting/pb/assets",
        "/setting/pb/assets/" LOOKS_ASSET_APP_ID,
    };
    for (u32 i = 0; i < 3u; ++i) (void)pb_sc(SYS_MKDIRAT, AT_FDCWD, (long)dirs[i], 0755, 0, 0, 0);

    char stage[160], dest[160];
    looks_asset_path(stage, r->slot, ".pblook.tmp");
    looks_asset_path(dest, r->slot, ".pblook");
    long rc = pb_write_sync(stage, r->input, r->input_bytes);
    if (rc) return rc;
    rc = pb_sc(SYS_RENAMEAT, AT_FDCWD, (long)stage, AT_FDCWD, (long)dest, 0, 0);
    if (rc) {
        (void)looks_remove(stage);
        return rc;
    }

    const char *name = (lmeta && lmeta->name_utf8[0])
        ? lmeta->name_utf8
        : ((r->name && r->name[0]) ? r->name : "custom.pblook");
    looks_asset_path(dest, r->slot, ".name");
    rc = pb_write_sync(dest, (const u8 *)name, pb_strlen(name, 63u));
    if (rc) return rc;

    const char *label = (lmeta && lmeta->short_label[0]) ? lmeta->short_label : "LK";
    looks_asset_path(dest, r->slot, ".label");
    rc = pb_write_sync(dest, (const u8 *)label, pb_strlen(label, 7u));
    if (rc) return rc;

    r->duration_ms = 0u;
    return 0;
}

#endif

static long looks_asset_read(struct pb_resource_request *r) {
    if (!r->output || r->output_cap < LOOKS_MAX_FILE_BYTES) return -27;
    char path[160];
    looks_asset_path(path, r->slot, ".pblook");
    u64 len = 0;
    long rc = pb_read_all(path, r->output, r->output_cap, &len);
    if (rc) return rc;
    rc = pb_look_validate(r->output, (size_t)len, 0, 0, 0, 0);
    if (rc) return rc;
    r->output_bytes = len;
    r->duration_ms = 0u;
    pb_strcopy(r->content_type, "application/octet-stream", sizeof(r->content_type));
    return 0;
}

static void looks_append_list_json(struct pb_buf *j) {
    char ppath[160], npath[160], lpath[160], nbuf[72], lbuf[16];
    u32 first = 1u;
    for (u32 sl = 1u; sl <= 10u; ++sl) {
        looks_asset_path(ppath, sl, ".pblook");
        long fd = pb_sc(SYS_OPENAT, AT_FDCWD, (long)ppath, O_RDONLY | O_CLOEXEC, 0, 0, 0);
        if (fd < 0) continue;
        long sz = pb_sc(SYS_LSEEK, fd, 0, 2, 0, 0, 0);
        (void)pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
        if (sz < 64) continue;

        memset(nbuf, 0, sizeof(nbuf));
        looks_asset_path(npath, sl, ".name");
        u64 nlen = 0;
        if (pb_read_all(npath, (u8 *)nbuf, sizeof(nbuf) - 1u, &nlen) != 0 || !nlen) {
            struct pb_buf bn;
            jb_init(&bn, nbuf, sizeof(nbuf));
            jb_str(&bn, "slot");
            if (sl < 10u) jb_raw(&bn, "0", 1u);
            jb_u64(&bn, sl);
            jb_str(&bn, ".pblook");
        }

        memset(lbuf, 0, sizeof(lbuf));
        looks_asset_path(lpath, sl, ".label");
        u64 llen = 0;
        if (pb_read_all(lpath, (u8 *)lbuf, sizeof(lbuf) - 1u, &llen) != 0 || !llen) {
            lbuf[0] = 'L';
            lbuf[1] = (char)('0' + (sl % 10u));
            lbuf[2] = 0;
        }

        if (!first) jb_raw(j, ",", 1u);
        first = 0u;
        jb_str(j, "{\"slot\":"); jb_u64(j, sl);
        jb_str(j, ",\"name\":"); jb_qstr(j, nbuf);
        jb_str(j, ",\"label\":"); jb_qstr(j, lbuf);
        jb_str(j, ",\"bytes\":"); jb_u64(j, (u64)sz);
        jb_str(j, "}");
    }
}

/* Optional plugin hooks for named control/telemetry resources ("preview_slot", "cp_telemetry") */
static long looks_named_resource_hook(struct pb_resource_request *r);

static long looks_resources(struct pb_resource_request *r) {
    if (!r || r->version != PB_RESOURCE_ABI) return -95;
    r->output_bytes = 0u;
    if (r->action == PB_RESOURCE_DESCRIBE || r->action == PB_RESOURCE_LIST) {
        if (!r->output || r->output_cap < 4096u) return -27;
        struct pb_buf j;
        jb_init(&j, (char *)r->output, r->output_cap);
        if (r->action == PB_RESOURCE_DESCRIBE) {
            jb_str(&j, "{\"kind\":\"look_slots\","
#if defined(PB_LOOK_CATALOG_READER) && !defined(PB_NC_INNER_TRIAL)
                       "\"look_format\":2,"
#endif
                       "\"slots\":10,\"accept\":\".pblook\","
                       "\"target_dir\":\"/setting/pb/assets/" LOOKS_ASSET_APP_ID "/\","
                       "\"hint\":\"A6700 2.00 自定义创意外观 (.pblook, ≤16 KiB)\"}");
        } else {
            jb_str(&j, "[");
            looks_append_list_json(&j);
            jb_str(&j, "]");
        }
        r->output_bytes = j.len;
        pb_strcopy(r->content_type, "application/json", sizeof(r->content_type));
        return 0;
    }
#ifdef PB_NC_INNER_TRIAL
    if (r->action != PB_RESOURCE_READ) return -16;
#else
    if (r->action == PB_RESOURCE_CLEANUP) {
        for (u32 sl = 1u; sl <= 10u; ++sl) {
            long rc = looks_asset_delete(sl);
            if (rc) return rc;
        }
        static const char *const extras[4] = {
            "/setting/pb/assets/" LOOKS_ASSET_APP_ID "/state.a",
            "/setting/pb/assets/" LOOKS_ASSET_APP_ID "/state.b",
            "/setting/pb/assets/" LOOKS_ASSET_APP_ID "/state.tmp",
            "/setting/pb/assets/" LOOKS_ASSET_APP_ID "/preview_slot",
        };
        for (u32 i = 0; i < 4u; ++i) {
            long rc = looks_remove(extras[i]);
            if (rc) return rc;
        }
        (void)pb_sc(SYS_UNLINKAT, AT_FDCWD, (long)"/setting/pb/assets/" LOOKS_ASSET_APP_ID, 0x200, 0, 0, 0);
        return 0;
    }
#endif
    if (r->slot == 0u && r->name && r->name[0]) {
        return looks_named_resource_hook(r);
    }
    if (r->slot < 1u || r->slot > 10u) return -22;
    if (r->action == PB_RESOURCE_READ) return looks_asset_read(r);
#ifndef PB_NC_INNER_TRIAL
    if (r->action == PB_RESOURCE_WRITE) return looks_asset_write(r);
    if (r->action == PB_RESOURCE_DELETE) return looks_asset_delete(r->slot);
#endif
    return -95;
}

#endif /* PB_LOOKS_ASSETS_H */
