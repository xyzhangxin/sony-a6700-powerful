/* PowerBox v2 Freestanding AArch64 Micro-HTTP/1.1 Server & Package/Asset Installer.
 *
 * Security & Product Boundaries:
 *  - Fixed user-configurable 4-digit PIN (persisted in A/B /setting/pb/config.a|b, default "6700");
 *    per-session cryptographic 32-hex token (X-PB-Token); 5 wrong PIN guesses lock out session.
 *  - Serves the single shared embedded gzipped shell (camera-shell/index.html) at GET /
 *    with Content-Encoding: gzip (zero external dependencies; 2.5s auto-fallback to offline).
 *  - Strict filesystem sandbox: ONLY /setting/pb/{apps,assets/<app_id>,core,staging,config.*,schedule*,boot.log,wifi_session.txt}.
 *  - On-camera SHA-256 + RFC 8032 Ed25519 verification before any atomic write to /setting/pb/apps/,
 *    /setting/pb/schedule.pbs, or /setting/pb/core/active.a1 (atomic self-upgrade of Core & Offline UI).
 *  - Unified declarative plugin asset contract: POST /api/app/asset & POST /api/app/asset/delete.
 */
#ifndef PB_HTTPD_H
#define PB_HTTPD_H

#include "pb_webui.h"

#define PB_HTTP_PORT            6700u
#define PB_HTTP_IDLE_NS         (600ULL * 1000000000ULL) /* 10 min idle timeout */
#define PB_HTTP_MAX_BODY        PB_MAX_PKG_BYTES
#define PB_HTTP_MAX_PIN_FAILS   5u

/* AArch64 Linux networking & fs syscalls */
#define SYS_IOCTL       29
#define SYS_MKDIRAT     34
#define SYS_UNLINKAT    35
#define SYS_PPOLL       73
#define SYS_SOCKET      198
#define SYS_BIND        200
#define SYS_LISTEN      201
#define SYS_SETSOCKOPT  208
#define SYS_ACCEPT4     242

#define AF_INET         2
#define SOCK_STREAM     1
#define SOCK_DGRAM      2
#define SOL_SOCKET      1
#define SO_REUSEADDR    2
#define SIOCGIFADDR     0x8915UL

struct pb_sockaddr_in {
    u16 sin_family;
    u16 sin_port;
    u32 sin_addr;
    u8  sin_zero[8];
};

struct pb_ifreq {
    char ifr_name[16];
    struct pb_sockaddr_in ifr_addr;
    u8   pad[8];
};

struct pb_pollfd {
    int   fd;
    short events;
    short revents;
};

struct pb_wireless_state {
    u32 active;
    u32 locked_out;
    u32 bad_pin_count;
    u32 port;
    long listen_fd;
    u64 last_activity_ns;
    char wlan_ip[20];
    char pin[8];
    char token[36];
};

static struct pb_wireless_state g_wifi;

/* ---- Freestanding String / JSON / Formatting Helpers ---- */
#include "pb_json.h"

static int pb_valid_app_id(const char *s) {
    if (!s || !s[0]) return 0;
    u32 n = 0;
    for (; s[n] && n < 31u; ++n) {
        char c = s[n];
        int ok = (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '.' || c == '_' || c == '-';
        if (!ok) return 0;
    }
    if (n == 0 || n >= 31u) return 0;
    for (u32 i = 0; i + 1u < n; ++i) {
        if (s[i] == '.' && s[i + 1u] == '.') return 0;
    }
    return 1;
}

static int pb_valid_asset_name(const char *s) {
    if (!s || !s[0]) return 0;
    u32 n = 0;
    for (; s[n] && n < 63u; ++n) {
        u8 c = (u8)s[n];
        if (c < 32u || c == '/' || c == '\\') return 0;
    }
    if (n == 0 || n >= 63u) return 0;
    if (s[0] == '.') return 0;
    for (u32 i = 0; i + 1u < n; ++i) {
        if (s[i] == '.' && s[i + 1u] == '.') return 0;
    }
    return 1;
}

static int pb_build_app_path(char *out, u32 cap, const char *dir_pfx, const char *app_id, const char *ext) {
    if (!pb_valid_app_id(app_id)) return -22;
    u32 pl = pb_strlen(dir_pfx, 64), al = pb_strlen(app_id, 32), el = pb_strlen(ext, 16);
    if (pl + al + el + 1u > cap) return -36;
    memcpy(out, dir_pfx, pl);
    memcpy(out + pl, app_id, al);
    memcpy(out + pl + al, ext, el + 1u);
    return 0;
}

static void pb_ensure_dirs(void) {
    static const char *dirs[] = {
        "/setting/pb", "/setting/pb/apps", "/setting/pb/assets",
        "/setting/pb/core", "/setting/pb/staging"
    };
    for (u32 i = 0; i < 5u; ++i) {
        (void)pb_sc(SYS_MKDIRAT, AT_FDCWD, (long)dirs[i], 0755, 0, 0, 0);
    }
}

static u32 pb_wlan_ipv4(void) {
    long fd = pb_sc(SYS_SOCKET, AF_INET, SOCK_DGRAM | 0x80000 /* SOCK_CLOEXEC */, 0, 0, 0, 0);
    if (fd < 0) return 0;
    struct pb_ifreq ifr;
    memset(&ifr, 0, sizeof(ifr));
    pb_strcopy(ifr.ifr_name, "wlan0", 16);
    long rc = pb_sc(SYS_IOCTL, fd, (long)SIOCGIFADDR, (long)&ifr, 0, 0, 0);
    pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
    return rc == 0 ? ifr.ifr_addr.sin_addr : 0;
}

static void pb_read_wlan_ip(char *out, u32 cap) {
    u32 ip = pb_wlan_ipv4();
    struct pb_buf b;
    jb_init(&b, out, cap);
    jb_u64(&b, ip & 0xffu); jb_raw(&b, ".", 1);
    jb_u64(&b, (ip >> 8) & 0xffu); jb_raw(&b, ".", 1);
    jb_u64(&b, (ip >> 16) & 0xffu); jb_raw(&b, ".", 1);
    jb_u64(&b, (ip >> 24) & 0xffu);
}

#include "pb_lan_discovery.h"

static void pb_refresh_wlan_ip(void) {
    pb_read_wlan_ip(g_wifi.wlan_ip, sizeof(g_wifi.wlan_ip));
}

/* Fixed 4-digit PIN loaded from persistent A/B config; only session token rotates per session */
static void pb_init_session_secrets(void) {
    if (!pb_valid_pin4(g_cfg.fixed_pin)) {
        pb_strcopy(g_cfg.fixed_pin, "6700", sizeof(g_cfg.fixed_pin));
    }
    pb_strcopy(g_wifi.pin, g_cfg.fixed_pin, sizeof(g_wifi.pin));

    u64 seed[4] = {
        pb_now_ns(), g_req.boot_generation,
        (u64)pb_sc(SYS_GETPID, 0, 0, 0, 0, 0, 0),
        g_wifi.last_activity_ns ^ 0x9e3779b97f4a7c15ULL
    };
    u8 h[32];
    pb_sha256_calc((const u8 *)seed, sizeof(seed), h);
    static const char hex[] = "0123456789abcdef";
    for (u32 i = 0; i < 16u; ++i) {
        g_wifi.token[i * 2u]     = hex[h[16u + i] >> 4];
        g_wifi.token[i * 2u + 1] = hex[h[16u + i] & 15u];
    }
    g_wifi.token[32] = 0;
}

static u32 pb_parse_hex_u64(const char *s, u64 *out) {
    if (!s || !s[0]) return 0;
    if (s[0] == '0' && (s[1] == 'x' || s[1] == 'X')) s += 2;
    u64 v = 0;
    u32 digits = 0;
    while (*s && digits < 16u) {
        char c = *s++;
        u32 d;
        if (c >= '0' && c <= '9') d = (u32)(c - '0');
        else if (c >= 'a' && c <= 'f') d = 10u + (u32)(c - 'a');
        else if (c >= 'A' && c <= 'F') d = 10u + (u32)(c - 'A');
        else break;
        v = (v << 4) | d;
        digits++;
    }
    if (!digits) return 0;
    *out = v;
    return 1;
}

static u32 pb_hex_to_bytes(const char *hex, u8 *out, u32 max_bytes) {
    u32 n = 0;
    while (hex[0] && hex[1] && n < max_bytes) {
        u8 b = 0;
        for (u32 k = 0; k < 2u; ++k) {
            char c = hex[k];
            u8 d;
            if (c >= '0' && c <= '9') d = (u8)(c - '0');
            else if (c >= 'a' && c <= 'f') d = (u8)(10u + c - 'a');
            else if (c >= 'A' && c <= 'F') d = (u8)(10u + c - 'A');
            else return 0;
            b = (u8)((b << 4) | d);
        }
        out[n++] = b;
        hex += 2;
    }
    return hex[0] ? 0 : n;
}

static void jb_hex_bytes(struct pb_buf *b, const u8 *p, u32 n) {
    static const char hx[] = "0123456789abcdef";
    for (u32 i = 0; i < n; ++i) {
        char pair[2] = { hx[p[i] >> 4], hx[p[i] & 15u] };
        jb_raw(b, pair, 2);
    }
}

static int pb_hex_nib(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return 10 + (c - 'a');
    if (c >= 'A' && c <= 'F') return 10 + (c - 'A');
    return -1;
}

static void pb_url_decode(const char *in, char *out, u32 cap) {
    u32 k = 0;
    for (u32 i = 0; in[i] && k + 1u < cap; ++i) {
        if (in[i] == '%' && in[i + 1] && in[i + 2]) {
            int hi = pb_hex_nib(in[i + 1]);
            int lo = pb_hex_nib(in[i + 2]);
            if (hi >= 0 && lo >= 0) {
                out[k++] = (char)((hi << 4) | lo);
                i += 2;
                continue;
            }
        }
        out[k++] = in[i];
    }
    out[k] = 0;
}

static void pb_write_wifi_session_file(void) {
    pb_ensure_dirs();
    char sbuf[160];
    struct pb_buf b;
    jb_init(&b, sbuf, sizeof(sbuf));
    jb_str(&b, "active="); jb_u64(&b, g_wifi.active);
    jb_str(&b, "\nip="); jb_str(&b, g_wifi.wlan_ip);
    jb_str(&b, "\nport="); jb_u64(&b, g_wifi.port);
    jb_str(&b, "\npin="); jb_str(&b, g_wifi.pin);
    jb_str(&b, "\nboot_gen="); jb_u64(&b, g_log.boot_gen);
    jb_str(&b, "\n");
    (void)pb_write_sync("/setting/pb/wifi_session.txt", (const u8 *)b.data, b.len);
    if (g_req.boot_ctx) {
        u8 *dst = (u8 *)g_req.boot_ctx + 3616u;
        memset(dst, 0, 128u);
        u64 copy_n = b.len < 127u ? b.len : 127u;
        memcpy(dst, b.data, copy_n);
    }
}

static long pb_wireless_start(void) {
    if (g_wifi.active) return 0;
    pb_ensure_dirs();
    pb_refresh_wlan_ip();
    pb_init_session_secrets();
    g_wifi.port = PB_HTTP_PORT;
    g_wifi.locked_out = 0;
    g_wifi.bad_pin_count = 0;
    g_wifi.last_activity_ns = pb_now_ns();
    g_wifi.listen_fd = -1;

    long fd = pb_sc(SYS_SOCKET, AF_INET, SOCK_STREAM | 0x80000 /* SOCK_CLOEXEC */, 0, 0, 0, 0);
    if (fd >= 0) {
        int one = 1;
        (void)pb_sc(SYS_SETSOCKOPT, fd, SOL_SOCKET, SO_REUSEADDR, (long)&one, sizeof(one), 0);
        struct pb_sockaddr_in sa;
        memset(&sa, 0, sizeof(sa));
        sa.sin_family = AF_INET;
        sa.sin_port = (u16)(((PB_HTTP_PORT & 0xffu) << 8) | ((PB_HTTP_PORT >> 8) & 0xffu));
        sa.sin_addr = 0;
        if (pb_sc(SYS_BIND, fd, (long)&sa, sizeof(sa), 0, 0, 0) == 0 &&
            pb_sc(SYS_LISTEN, fd, 16, 0, 0, 0, 0) == 0) {
            g_wifi.listen_fd = fd;
        } else {
            pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
            return -98;
        }
    }
    g_wifi.active = 1;
    pb_write_wifi_session_file();
    return 0;
}

#include "pb_wifi_guard.h"
#include "pb_cold_reboot.h"

static void pb_wireless_stop(void) {
    if (g_wifi.listen_fd >= 0) {
        pb_sc(SYS_CLOSE, g_wifi.listen_fd, 0, 0, 0, 0, 0);
        g_wifi.listen_fd = -1;
    }
    g_wifi.active = 0;
    pb_write_wifi_session_file();
}

static const char *pb_wifi_auto_mode(void) {
    if (!(g_cfg.flags & PB_CFG_WIFI_ON_BOOT))
        return (g_cfg.flags & PB_CFG_WIFI_AUTO_EXPLICIT) ? "off" : "idle_10m";
    return (g_cfg.flags & PB_CFG_WIFI_NO_IDLE) ? "always" : "idle_10m";
}

static int pb_wifi_should_auto_start(int safe_mode) {
    if (safe_mode || (g_cfg.flags & PB_CFG_WIFI_ON_BOOT)) return 1;
    if (g_cfg.flags & PB_CFG_WIFI_AUTO_EXPLICIT) return 0;
    return 1;
}

#ifdef PB_MENU_UPDATES
#include "pb_menu_key.h"
#include "pb_connection_config.h"
#endif

/* ---- Package Validation & Wireless Install (including Core Self-Upgrade) ---- */
static long pb_validate_pkg_buffer(const u8 *buf, u64 sz, struct pb_loaded_app *out, u8 digest_out[32]) {
    if (!buf || sz < sizeof(struct pb_pkg_header) || sz > PB_MAX_PKG_BYTES) return -22;
    memset(out, 0, sizeof(*out));
    memcpy(&out->hdr, buf, sizeof(out->hdr));
    static const u8 magic[8] = {'P','B','P','K','G','0','1',0};
    if (!pb_memeq(out->hdr.magic, magic, 8) || out->hdr.format_ver != PB_FORMAT_VER ||
        out->hdr.abi_ver != PB_ABI_VER || out->hdr.total_bytes != sz ||
        out->hdr.manifest_off != sizeof(struct pb_pkg_header) ||
        out->hdr.manifest_bytes < sizeof(struct pb_manifest_hdr) ||
        !a1_span(out->hdr.manifest_off, out->hdr.manifest_bytes, sz) ||
        !a1_span(out->hdr.payload_off, out->hdr.payload_bytes, sz) ||
        !a1_span(out->hdr.aux_off, out->hdr.aux_bytes, sz)) {
        return -22;
    }
    pb_sha256_calc(buf + out->hdr.manifest_off, (u32)(sz - out->hdr.manifest_off), digest_out);
    if (!pb_memeq(digest_out, out->hdr.content_sha256, 32)) return -74;

    int is_dev = (out->hdr.flags & PB_PKG_FLAG_DEV_SIGNED) != 0;
    if (!pb_pkg_is_feature(out->hdr.kind) && !pb_pkg_requires_root(out->hdr.kind) &&
        out->hdr.kind != PB_KIND_MENU_UPDATE) return -95;
    if (pb_pkg_requires_root(out->hdr.kind) && is_dev) return -13;

    if (pb_personal(&out->hdr)) {
        long rc=pb_personal_check(buf,sz);
        if (rc) return rc;
        if (!pb_local_developer()) return -13;
    } else if (out->hdr.kind == PB_KIND_MENU_UPDATE) {
#ifdef PB_MENU_UPDATES
        if (out->hdr.flags || !pb_memeq(out->hdr.key_id, (const u8 *)"PBMENU01", 8u)) return -13;
        if (pb_ed25519_verify(out->hdr.ed25519_sig, buf, 104u, pb_menu_pubkey) != 0) return -74;
#else
        return -95;
#endif
    } else if (is_dev) {
        if (!pb_dev_signer_enabled(g_cfg.flags)) return -13;
        if (pb_ed25519_verify(out->hdr.ed25519_sig, buf, 104u, pb_dev_pubkey) != 0) return -74;
    } else {
        const u8 *key = pb_pkg_requires_root(out->hdr.kind) ? pb_maintainer_pubkey : pb_feature_pubkey;
        if (pb_ed25519_verify(out->hdr.ed25519_sig, buf, 104u, key) != 0) return -74;
    }

    memcpy(&out->man, buf + out->hdr.manifest_off, sizeof(out->man));
    u64 need_man = sizeof(struct pb_manifest_hdr) +
                   (u64)out->man.phase_count * sizeof(struct pb_phase_desc) +
                   (u64)out->man.dep_count * sizeof(struct pb_dep_desc) +
                   (u64)out->man.claim_count * sizeof(struct pb_addr_claim) +
                   (u64)out->man.flash_tx_bytes;
    if (!pb_valid_app_id(out->man.app_id) ||
        out->man.phase_count > PB_MAX_PHASES_PER_APP ||
        out->man.dep_count > PB_MAX_DEPS_PER_APP ||
        out->man.claim_count > PB_MAX_CLAIMS_PER_APP ||
        need_man > out->hdr.manifest_bytes) {
        return -22;
    }
    if (out->hdr.kind != PB_KIND_CORE_UPDATE && out->hdr.kind != PB_KIND_WEBUI_UPDATE &&
        out->hdr.kind != PB_KIND_MENU_UPDATE && !out->man.phase_count) return -22;
    if (!pb_streq(out->man.target_model, "ILCE-6700", 16) ||
        !pb_streq(out->man.target_fw, "2.00", 16)) {
        return -95;
    }
    if (!pb_exec_caps_supported(&out->man)) return PB_EXEC_CAP_UNSUPPORTED;
    if (out->hdr.flags & PB_PKG_FLAG_HAS_FLASH_TX) {
        struct pb_flash_tx_view fv;
        long vrc = pb_flash_tx_view_init(buf, sz, &out->hdr, &out->man, &fv);
        if (vrc != 0) return vrc;
    }
    return 0;
}

#ifdef PB_MENU_UPDATES
#include "pb_menu_data.h"
#endif

static void pb_fmt_ver(u64 vcode, char out[24]) {
    struct pb_buf b;
    jb_init(&b, out, 24u);
    u64 maj = vcode / 10000ULL;
    u64 rem = vcode % 10000ULL;
    u64 mn = rem / 100ULL;
    u64 pt = rem % 100ULL;
    jb_u64(&b, maj); jb_raw(&b, ".", 1); jb_u64(&b, mn); jb_raw(&b, ".", 1); jb_u64(&b, pt);
}

static u8 g_shell_override_buf[65536];

static long pb_wireless_install_webui_update(const u8 *buf, const struct pb_loaded_app *cand) {
    /* Payload must be gzipped HTML (1f 8b) <= 60 KiB; takes effect immediately without reboot! */
    if (cand->hdr.payload_bytes < 32u || cand->hdr.payload_bytes > 61440u) return -22;
    const u8 *gz = buf + cand->hdr.payload_off;
    if (gz[0] != 0x1fu || gz[1] != 0x8bu) return -22;
    const u8 *stored = gz;
    u64 stored_bytes = cand->hdr.payload_bytes;
#ifdef PB_PRODUCTION_BOOT
    stored = buf;
    stored_bytes = cand->hdr.total_bytes;
    if (stored_bytes > sizeof(g_shell_override_buf)) return -22;
#endif

    pb_ensure_dirs();
    long wrc = pb_write_sync("/setting/pb/staging/shell.html.gz.tmp", stored, stored_bytes);
    if (wrc != 0) return wrc;
    wrc = pb_sc(SYS_RENAMEAT, AT_FDCWD, (long)"/setting/pb/staging/shell.html.gz.tmp",
                AT_FDCWD, (long)"/setting/pb/core/shell.html.gz", 0, 0);
    if (wrc != 0) return wrc;

    /* Independent readback & SHA-256 verification */
    u64 rlen = 0;
    if (pb_read_all("/setting/pb/core/shell.html.gz", g_shell_override_buf, sizeof(g_shell_override_buf), &rlen) != 0 ||
        rlen != stored_bytes) return -5;
    u8 want_sha[32], got_sha[32];
    pb_sha256_calc(stored, (u32)stored_bytes, want_sha);
    pb_sha256_calc(g_shell_override_buf, (u32)rlen, got_sha);
    if (!pb_memeq(want_sha, got_sha, 32u)) return -74;

    struct pb_core_slot_meta meta;
    memset(&meta, 0, sizeof(meta));
    memcpy(meta.magic, "PBSHEL01", 8);
    meta.version_code = cand->hdr.version_code;
    meta.bytes = (u32)stored_bytes;
    memcpy(meta.sha256, want_sha, 32u);
    meta.crc32 = pb_crc32((const u8 *)&meta, sizeof(meta) - 8u);
    wrc = pb_write_sync("/setting/pb/staging/shell.meta.tmp", (const u8 *)&meta, sizeof(meta));
    if (wrc != 0) return wrc;
    wrc = pb_sc(SYS_RENAMEAT, AT_FDCWD, (long)"/setting/pb/staging/shell.meta.tmp",
                AT_FDCWD, (long)"/setting/pb/core/shell.meta", 0, 0);
    if (wrc == 0) {
        pb_log_add("pb.webui", "hot_upgrade", 1, 0, cand->hdr.version_code, 0, PB_EVT_CORE_UPGRADE, 0);
        pb_flush_log();
    }
    return wrc;
}

static long pb_wireless_install_core_update(const u8 *buf, const struct pb_loaded_app *cand) {
#if PB_NATIVE_MENU_V1
    struct pb_core_slot_state current;
    if (pb_core_state_load(&current) && current.pending_status == PB_CORE_PENDING_STAGED &&
        current.pending_tries) return -16;  /* Preserve the in-flight trial and its confirmed fallback. */
#endif
    /* Payload must be a valid FL23A1L1 container -> staged into dual-slot pending.a1 + independent readback */
    if (cand->hdr.payload_bytes < 128u || cand->hdr.payload_bytes > 1024u * 1024u) return -22;
    const u8 *a1 = buf + cand->hdr.payload_off;
    static const u8 a1m[8] = {'F','L','2','3','A','1','L','1'};
    if (!pb_memeq(a1, a1m, 8)) return -22;
    const u8 *stored = a1;
    u32 stored_bytes = cand->hdr.payload_bytes;
#ifdef PB_PRODUCTION_BOOT
    if (cand->hdr.flags || cand->hdr.manifest_bytes != sizeof(struct pb_manifest_hdr) ||
        cand->hdr.payload_off != sizeof(struct pb_pkg_header) + sizeof(struct pb_manifest_hdr) ||
        cand->hdr.aux_bytes || cand->hdr.aux_off != cand->hdr.total_bytes ||
        cand->hdr.total_bytes != (u64)cand->hdr.payload_off + cand->hdr.payload_bytes ||
        !pb_memeq(cand->hdr.key_id, (const u8 *)"PBMAIN01", 8u) ||
        !pb_streq(cand->man.app_id, "com.powerbox.core", sizeof(cand->man.app_id))) return -22;
    stored = buf;
    stored_bytes = (u32)cand->hdr.total_bytes;
#endif

    pb_ensure_dirs();
    long wrc = pb_write_sync("/setting/pb/staging/pending.a1.tmp", stored, stored_bytes);
    if (wrc != 0) return wrc;
    wrc = pb_sc(SYS_RENAMEAT, AT_FDCWD, (long)"/setting/pb/staging/pending.a1.tmp",
                AT_FDCWD, (long)"/setting/pb/core/pending.a1", 0, 0);
    if (wrc != 0) return wrc;

    /* Independent readback of pending.a1 and SHA-256 verification */
    u64 msz = a1_align(stored_bytes, 4096u);
    long rmap = pb_sc(SYS_MMAP, 0, (long)msz, 3, 0x22, -1, 0);
    if ((u64)rmap >= (u64)-4095LL) return -12;
    u64 rlen = 0;
    long rrc = pb_read_all("/setting/pb/core/pending.a1", (u8 *)rmap, stored_bytes, &rlen);
    u8 want_sha[32], got_sha[32];
    pb_sha256_calc(stored, stored_bytes, want_sha);
    if (rrc == 0 && rlen == stored_bytes) {
        pb_sha256_calc((const u8 *)rmap, (u32)rlen, got_sha);
        if (!pb_memeq(want_sha, got_sha, 32u)) rrc = -74;
    } else if (rrc == 0) {
        rrc = -5;
    }
    pb_sc(SYS_MUNMAP, rmap, (long)msz, 0, 0, 0, 0);
    if (rrc != 0) return rrc;

    struct pb_core_slot_state st;
    if (!pb_core_state_load(&st)) memset(&st, 0, sizeof(st));
    st.pending_status = PB_CORE_PENDING_STAGED;
    st.pending_tries = 0u;
    st.pending_ver = cand->hdr.version_code;
    st.pending_bytes = stored_bytes;
    memcpy(st.pending_sha256, want_sha, 32u);
    wrc = pb_core_state_save(&st);
    if (wrc == 0) {
        g_core_state = st;
        g_core_state_valid = 1u;
        pb_log_add("pb.core", "stage_upgrade", 1, 0, cand->hdr.version_code, 0, PB_EVT_CORE_UPGRADE, 0);
        pb_flush_log();
    }
    return wrc;
}

#define pb_sim_reconcile pb_native_reconcile
#include "pb_persistent_recovery.h"
#undef pb_sim_reconcile
#include "pb_core_trial.h"

static long pb_wireless_install_pkg_inner(struct pb_native_tx *tx, const u8 *buf, u64 sz, int ephemeral, int dry_run, u32 inject_fail_at,
                                    char out_app_id[32], u64 *out_ver, u32 *out_kind,
                                    int *out_has_ftx, struct pb_flash_tx_result *out_ftx);
static long pb_wireless_install_pkg(const u8 *buf, u64 sz, int ephemeral, int dry_run, u32 inject_fail_at,
                                    char out_app_id[32], u64 *out_ver, u32 *out_kind,
                                    int *out_has_ftx, struct pb_flash_tx_result *out_ftx) {
    PB_GUARD_SCOPE_IF(1);
    struct pb_native_tx tx={0};
    long result=pb_wireless_install_pkg_inner(&tx,buf,sz,ephemeral,dry_run,inject_fail_at,out_app_id,out_ver,out_kind,out_has_ftx,out_ftx);
    return pb_native_finish(&tx,result,out_ftx);
}

static long pb_wireless_install_pkg_inner(struct pb_native_tx *tx, const u8 *buf, u64 sz, int ephemeral, int dry_run, u32 inject_fail_at,
                                    char out_app_id[32], u64 *out_ver, u32 *out_kind,
                                    int *out_has_ftx, struct pb_flash_tx_result *out_ftx) {
    if (out_has_ftx) *out_has_ftx = 0;
    if (out_ftx) memset(out_ftx, 0, sizeof(*out_ftx));
    if (ephemeral && !(g_cfg.flags & PB_CFG_DEV_MODE)) return -13;
#if PB_GUARDED_LIFECYCLE
#endif
    struct pb_loaded_app cand;
    u8 dig[32];
    long rc = pb_validate_pkg_buffer(buf, sz, &cand, dig);
    if (rc != 0) return rc;

    if (pb_personal(&cand.hdr)) {
        int existing=0;
        for (u32 i=0;i<g_app_count;i++) {
            const struct pb_loaded_app *old=&g_apps[i];
            if (!old->used || !pb_streq(old->man.app_id,cand.man.app_id,32)) continue;
            if (ephemeral || !pb_personal(&old->hdr) || !pb_personal_allowed(old) ||
                !pb_memeq(old->pkg_map+old->pkg_bytes-32,buf+sz-32,32) ||
                old->running || old->execution_busy) return -16;
            existing=1;
        }
        char path[128];
        if (!existing && (pb_build_app_path(path,sizeof(path),"/setting/pb/apps/",cand.man.app_id,".pb") ||
            pb_sc(SYS_FACCESSAT,AT_FDCWD,(long)path,0,0,0,0)!=-2)) return -16;
    }
    if (out_app_id) pb_strcopy(out_app_id, cand.man.app_id, 32);
    if (out_ver) *out_ver = cand.hdr.version_code;
    if (out_kind) *out_kind = cand.hdr.kind;

#if PB_GUARDED_LIFECYCLE
    if (pb_persistent_pending()) return PB_ERR_UNCERTAIN;
    if (g_guard_inventory_unknown) return -74;
    rc = pb_guard_validate(&cand, buf, ephemeral);
    if (rc) return rc;
    if (pb_guarded(&cand)) {
        /* A staged or unconfirmed slot can fall back to a core without this
         * contract. A built-in core has no slot state until its first upgrade. */
        struct pb_core_slot_state current;
        if (pb_core_state_load(&current)) {
            if (dry_run && pb_trial_active()) {
                if (!pb_trial_clean() || !pb_trial_state(&current)) return -74;
            } else if ((current.pending_status != PB_CORE_PENDING_NONE && current.pending_status != PB_CORE_PENDING_ROLLED_BACK) || current.pending_tries ||
                current.active_source != 1u || current.confirmed_ver != PB_CORE_VERSION_CODE ||
                !current.confirmed_bytes) return -16;
        } else if (g_core_state_valid || pb_file_exists("/setting/pb/core/state.bin")) return -74;
        if ((!pb_cfg_find(cand.man.app_id) && g_cfg.entry_count >= PB_MAX_APPS) ||
            g_app_count >= PB_MAX_APPS) return -28;
    }
#endif
    int has_ftx = (cand.hdr.flags & PB_PKG_FLAG_HAS_FLASH_TX) != 0;
    struct pb_flash_tx_view ftx_view;
    memset(&ftx_view, 0, sizeof(ftx_view));
    u64 effective_base = g_req.base_caps_mask;
    if (has_ftx) {
        if (ephemeral) return -22;
        rc = pb_flash_tx_view_init(buf, sz, &cand.hdr, &cand.man, &ftx_view);
        if (rc != 0) return rc;
        rc = pb_flash_tx_check_app_conflicts(&ftx_view, cand.man.app_id);
        if (rc != 0) return rc;
#if PB_GUARDED_LIFECYCLE
        if (ftx_view.hdr.grants_base_mask & PB_BASE_GUARDED_LIFECYCLE) return -95;
#endif
        effective_base |= ftx_view.hdr.grants_base_mask;
        if (out_has_ftx) *out_has_ftx = 1;
    }
    if ((cand.man.requires_base_mask & effective_base) != cand.man.requires_base_mask)
        return -19;

#ifdef PB_MENU_UPDATES
    if (cand.hdr.kind == PB_KIND_MENU_UPDATE) {
        if (ephemeral || dry_run) return -22;
        return pb_menu_install_data(buf, sz, &cand);
    }
#endif

    /* Zero-reboot hot-reload of offline Web UI */
    if (cand.hdr.kind == PB_KIND_WEBUI_UPDATE) {
        if (ephemeral || dry_run) return -22;
        return pb_wireless_install_webui_update(buf, &cand);
    }

    /* Atomic dual-slot self-upgrade of PowerBox Core + embedded offline shell */
    if (cand.hdr.kind == PB_KIND_CORE_UPDATE) {
        if (ephemeral || dry_run) return -22;
        return pb_wireless_install_core_update(buf, &cand);
    }

    cand.pkg_map = (u8 *)buf;
    cand.pkg_bytes = sz;
    const struct pb_addr_claim *cc = app_claims(&cand);
    for (u32 i = 0; i < cand.man.claim_count; ++i) {
        u64 lo = cc[i].rva_start, hi = lo + cc[i].rva_len;
        for (u32 a = 0; a < g_app_count; ++a) {
            if (!g_apps[a].used || pb_streq(g_apps[a].man.app_id, cand.man.app_id, 32)) continue;
            const struct pb_addr_claim *oc = app_claims(&g_apps[a]);
            for (u32 j = 0; j < g_apps[a].man.claim_count; ++j) {
                u64 olo = oc[j].rva_start, ohi = olo + oc[j].rva_len;
                if (lo < ohi && olo < hi) {
                    int shared = ((cc[i].flags & PB_CLAIM_SHARED_OK) && (oc[j].flags & PB_CLAIM_SHARED_OK));
                    if (!(shared && cc[i].value_hash_lo == oc[j].value_hash_lo)) return -16;
                }
            }
        }
    }

#if PB_GUARDED_LIFECYCLE
    int persist_upgrade = 0;
    if (pb_guarded(&cand)) {
        if (pb_persistent(&cand)) {
            const struct pb_loaded_app *old_p = pb_persistent_find_old(cand.man.app_id);
            if (old_p) {
                if (!pb_persistent_upgrade_old(&cand)) return -16;
                struct pb_flash_tx_view old_fv;
                if (!has_ftx || pb_flash_tx_view_init(old_p->pkg_map, old_p->pkg_bytes,
                    &old_p->hdr, &old_p->man, &old_fv) != 0 ||
                    !pb_flash_tx_is_superset(&old_fv, &ftx_view)) return -16;
                persist_upgrade = 1;
                ftx_view.upgrade = 1u;
            } else {
                char path[128];
                if (pb_build_app_path(path,sizeof(path),"/setting/pb/apps/",cand.man.app_id,".pb") ||
                    pb_sc(SYS_FACCESSAT,AT_FDCWD,(long)path,0,0,0,0) != -2) return -16;
            }
        }
        if (!persist_upgrade) {
            rc = pb_guard_candidate(&cand);
            if (rc) return rc;
        }
    }
#endif
    /* Ephemeral RAM-only sandbox push (dev mode only): zero flash write */
    if (ephemeral) {
        u64 msz = a1_align(sz, 4096u);
        long map = pb_sc(SYS_MMAP, 0, (long)msz, 3, 0x22, -1, 0);
        if ((u64)map >= (u64)-4095LL) return -12;
        memcpy((void *)map, buf, sz);
        cand.pkg_map = (u8 *)map;
        cand.pkg_map_bytes = msz;
        cand.used = 1;
        cand.ephemeral = 1;
        cand.config_mode = PB_MODE_MANUAL;
        cand.pkg_sha_lo = pb_u64_le(dig);
        if (g_app_count >= PB_MAX_APPS) {
            pb_sc(SYS_MUNMAP, map, (long)msz, 0, 0, 0, 0);
            return -28;
        }
        u32 slot = g_app_count++;
        g_apps[slot] = cand;
        struct pb_manual_request mreq;
        memset(&mreq, 0, sizeof(mreq));
        mreq.magic = 0x314e414d42500000ULL;
        mreq.op = 1u;
        pb_strcopy(mreq.app_id, cand.man.app_id, 32);
#if PB_GUARDED_LIFECYCLE
        long rrc = pb_core_manual_locked(&mreq);
#else
        long rrc = pb_core_manual_op(&mreq);
#endif
        g_apps[slot].used = 0;
        g_app_count--;
        pb_sc(SYS_MUNMAP, map, (long)msz, 0, 0, 0, 0);
        return rrc;
    }

    /* Generic declarative nflasha sector transaction (preflight / guarded apply / rollback) */
    struct pb_flash_tx_result ftx_res;
    memset(&ftx_res, 0, sizeof(ftx_res));
    if (has_ftx) {
        if (ftx_view.persistent && !dry_run) {
            long begin=pb_native_begin(tx,&cand,&ftx_view,1);
            if (begin) return begin;
        }
        long frc = pb_flash_tx_run(cand.man.app_id, &ftx_view, 1 /* apply */, dry_run, inject_fail_at, &ftx_res);
        if (out_ftx) *out_ftx = ftx_res;
        if (frc != 0 || dry_run) return frc;
    } else if (dry_run) {
        return 0;
    }

    pb_ensure_dirs();
    char stg[128], dst[128];
    if (pb_build_app_path(stg, sizeof(stg), "/setting/pb/staging/", cand.man.app_id, ".pb.tmp") != 0 ||
        pb_build_app_path(dst, sizeof(dst), "/setting/pb/apps/", cand.man.app_id, ".pb") != 0) {
        if (has_ftx && ftx_res.sectors_written > 0u) {
            if (ftx_view.persistent)
                return pb_persistent_compensate(cand.man.app_id,&ftx_view,0,-22,out_ftx);
            struct pb_flash_tx_result rb;
            (void)pb_flash_tx_run(cand.man.app_id, &ftx_view, 0, 0, 0, &rb);
        }
        return -22;
    }

    int existing = -1;
    for (u32 i = 0; i < g_app_count; ++i) {
        if (g_apps[i].used && pb_streq(g_apps[i].man.app_id, cand.man.app_id, 32)) { existing = (int)i; break; }
    }
    u32 idx = (existing >= 0) ? (u32)existing : g_app_count;
    if (idx >= PB_MAX_APPS) {
        if (has_ftx && ftx_res.sectors_written > 0u) {
            if (ftx_view.persistent)
                return pb_persistent_compensate(cand.man.app_id,&ftx_view,0,-28,out_ftx);
            struct pb_flash_tx_result rb;
            (void)pb_flash_tx_run(cand.man.app_id, &ftx_view, 0, 0, 0, &rb);
        }
        return -28;
    }
    u64 msz = a1_align(sz, 4096u);
    long map = pb_sc(SYS_MMAP, 0, (long)msz, 3, 0x22, -1, 0);
    if ((u64)map >= (u64)-4095LL) {
        if (has_ftx && ftx_res.sectors_written > 0u) {
            if (ftx_view.persistent)
                return pb_persistent_compensate(cand.man.app_id,&ftx_view,0,-12,out_ftx);
            struct pb_flash_tx_result rb;
            (void)pb_flash_tx_run(cand.man.app_id, &ftx_view, 0, 0, 0, &rb);
        }
        return -12;
    }
    long wrc = pb_write_sync(stg, buf, sz);
    u64 verified_bytes = 0;
    if (!wrc) wrc = pb_read_all(stg, (u8 *)map, sz, &verified_bytes);
    if (!wrc && (verified_bytes != sz || !pb_memeq((const u8 *)map, buf, (u32)sz))) wrc = -74;
    if (!wrc) wrc = pb_sc(SYS_RENAMEAT, AT_FDCWD, (long)stg, AT_FDCWD, (long)dst, 0, 0);
    if (wrc) {
        pb_sc(SYS_MUNMAP, map, (long)msz, 0, 0, 0, 0);
        (void)pb_sc(35 /* SYS_UNLINKAT */, AT_FDCWD, (long)stg, 0, 0, 0, 0);
        if (has_ftx && ftx_res.sectors_written > 0u) {
            if (ftx_view.persistent)
                return pb_persistent_compensate(cand.man.app_id,&ftx_view,0,wrc,out_ftx);
            struct pb_flash_tx_result rb;
            (void)pb_flash_tx_run(cand.man.app_id, &ftx_view, 0, 0, 0, &rb);
        }
        return wrc;
    }

    if (existing >= 0) {
        if (g_apps[idx].pic.entry) (void)pb_a1_unmap_impl(&g_apps[idx].pic);
        if (g_apps[idx].app_state) {
            pb_sc(SYS_MUNMAP, (long)g_apps[idx].app_state, 4096, 0, 0, 0, 0);
            g_apps[idx].app_state = 0;
        }
        if (g_apps[idx].pkg_map && g_apps[idx].pkg_map_bytes) {
            pb_sc(SYS_MUNMAP, (long)g_apps[idx].pkg_map, (long)g_apps[idx].pkg_map_bytes, 0, 0, 0, 0);
        }
    }
    u8 def_mode = (cand.hdr.flags & PB_PKG_FLAG_DEFAULT_AUTO) ? PB_MODE_AUTO : PB_MODE_MANUAL;
#if PB_GUARDED_LIFECYCLE
    u32 old_count = g_cfg.entry_count;
#endif
    struct pb_config_entry *ce = pb_cfg_find_or_add(cand.man.app_id, def_mode);
    if (ce) {
#if PB_GUARDED_LIFECYCLE
        struct pb_config_entry previous = *ce;
#endif
        if (existing < 0) ce->mode = def_mode;
        ce->quarantined = 0;
        ce->fail_count = 0;
#if PB_GUARDED_LIFECYCLE
        long save_rc = (persist_upgrade && existing >= 0 &&
                        previous.mode == ce->mode && !previous.quarantined && !previous.fail_count)
                       ? 0 : pb_cfg_save();
        if (save_rc && pb_guarded(&cand)) {
            if (persist_upgrade) {
                g_guard_inventory_unknown = 1;
                return PB_ERR_UNCERTAIN;
            }
            /* Fresh guarded installs never replace an existing package. */
            *ce = previous;
            g_cfg.entry_count = old_count;
            pb_sc(SYS_MUNMAP, map, (long)msz, 0, 0, 0, 0);
            if (ftx_view.persistent) {
                pb_persistent_compensate(cand.man.app_id,&ftx_view,0,save_rc,out_ftx);
                if (g_guard_inventory_unknown) return PB_ERR_UNCERTAIN;
            }
            if (pb_sc(SYS_UNLINKAT, AT_FDCWD, (long)dst, 0, 0, 0, 0)) {
                if (ftx_view.persistent && out_ftx) out_ftx->rollback_verified = 0;
                g_guard_inventory_unknown = 1;
                return PB_ERR_UNCERTAIN;
            }
            return save_rc;
        }
#else
        (void)pb_cfg_save();
#endif
    }
    cand.used = 1;
    cand.pkg_map = (u8 *)map;
    cand.pkg_map_bytes = msz;
    cand.pkg_bytes = sz;
    cand.pkg_sha_lo = pb_u64_le(dig);
    cand.config_mode = pb_personal(&cand.hdr) ? PB_MODE_MANUAL : (ce ? ce->mode : def_mode);
    u64 grants_missing = has_ftx ? (ftx_view.hdr.grants_base_mask & ~g_req.base_caps_mask) : 0ULL;
    cand.needs_reboot = ((has_ftx && ftx_res.restart_required) ||
                         (grants_missing != 0ULL) ||
                         (existing >= 0 && g_apps[idx].needs_reboot)) ? 1u : 0u;
    g_apps[idx] = cand;
    if (existing < 0) g_app_count++;
    (void)pb_menu_sync_ready_rows();
    pb_log_add(cand.man.app_id, has_ftx ? "flash_tx_install" : "install_verify", 1, 0,
               has_ftx ? ftx_res.sectors_written : cand.hdr.version_code, 0,
               has_ftx ? PB_EVT_FLASH_TX : PB_EVT_PHASE_OK, 0);
    pb_flush_log();
    return 0;
}

static long pb_wireless_update_schedule(const u8 *buf, u64 sz, u64 *out_ver) {
    if (!buf || sz < sizeof(struct pb_sched_header) ||
        sz > sizeof(struct pb_sched_header) + PB_MAX_SCHED_ENTRIES * sizeof(struct pb_sched_entry)) return -22;
    struct pb_sched_header hdr;
    memcpy(&hdr, buf, sizeof(hdr));
    static const u8 magic[8] = {'P','B','S','C','H','0','1',0};
    if (!pb_memeq(hdr.magic, magic, 8) || hdr.format_ver != PB_FORMAT_VER ||
        hdr.abi_ver != PB_ABI_VER || hdr.entry_count > PB_MAX_SCHED_ENTRIES ||
        hdr.total_bytes != sizeof(hdr) + hdr.entry_count * sizeof(struct pb_sched_entry) ||
        hdr.total_bytes != sz) return -22;
    u8 dig[32];
    pb_sha256_calc(buf + sizeof(hdr), (u32)(sz - sizeof(hdr)), dig);
    if (!pb_memeq(dig, hdr.content_sha256, 32)) return -74;
    if (pb_ed25519_verify(hdr.ed25519_sig, buf, 72u, pb_maintainer_pubkey) != 0) return -13;

    pb_ensure_dirs();
    long wrc = pb_write_sync("/setting/pb/staging/schedule.pbs.tmp", buf, sz);
    if (wrc != 0) return wrc;
    wrc = pb_sc(SYS_RENAMEAT, AT_FDCWD, (long)"/setting/pb/staging/schedule.pbs.tmp",
                AT_FDCWD, (long)"/setting/pb/schedule.pbs", 0, 0);
    if (wrc != 0) return wrc;
    g_sched_hdr = hdr;
    for (u32 i = 0; i < hdr.entry_count; ++i) {
        memcpy(&g_sched_entries[i], buf + sizeof(hdr) + (u64)i * sizeof(struct pb_sched_entry),
               sizeof(struct pb_sched_entry));
    }
    g_sched_valid = 1;
    g_log.schedule_version = hdr.schedule_version;
    g_log.sched_source = 1;
    if (out_ver) *out_ver = hdr.schedule_version;
    return 0;
}

/* ---- Unified Declarative Plugin Asset Sandbox (/setting/pb/assets/<app_id>/) ---- */
static int pb_app_has_flag(const char *app_id, u32 flag) {
    for (u32 i = 0; i < g_app_count; ++i) {
        if (pb_streq(g_apps[i].man.app_id, app_id, 32)) {
            return (g_apps[i].hdr.flags & flag) ? 1 : 0;
        }
    }
    return 0;
}

static long pb_read_head(const char *path, u8 *buf, u64 cap, u64 *out_len) {
    if (!path || !buf || !cap) return -22;
    long fd = pb_sc(SYS_OPENAT, AT_FDCWD, (long)path, O_RDONLY | O_CLOEXEC, 0, 0, 0);
    if (fd < 0) return fd;
    u64 got = 0;
    for (u32 tries = 0; got < cap && tries < 64u; ++tries) {
        long r = pb_sc(SYS_READ, fd, (long)(buf + got), (long)(cap - got), 0, 0, 0);
        if (r == -4) continue;
        if (r <= 0) break;
        got += (u64)r;
    }
    (void)pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
    if (out_len) *out_len = got;
    return 0;
}

static struct pb_loaded_app *pb_resource_owner(const char *app_id) {
    if(!pb_valid_app_id(app_id))return 0;
    for(u32 i=0;i<g_app_count;i++)if(g_apps[i].used&&pb_streq(g_apps[i].man.app_id,app_id,32u))return &g_apps[i];
    return 0;
}
static long pb_resource_request(const char *app_id,struct pb_resource_request *r) {
    struct pb_loaded_app *a=pb_resource_owner(app_id);if(!a)return -2;
    return pb_resource_call(a,r);
}
static void jb_append_resources(struct pb_buf *j,const char *app_id,u32 action) {
    u8 buffer[4096];struct pb_resource_request r={.version=PB_RESOURCE_ABI,.action=action,.output=buffer,.output_cap=sizeof(buffer)};
    long rc=pb_resource_request(app_id,&r);
    if(!rc&&r.output_bytes)jb_raw(j,(const char*)buffer,r.output_bytes);
    else jb_str(j,action==PB_RESOURCE_DESCRIBE?"null":"[]");
}

static long pb_asset_write(const char *app_id, u32 slot, const char *raw_name, const u8 *buf, u64 sz, u32 *out_dur_ms) {
    if (!pb_valid_app_id(app_id) || !buf || !sz || sz > PB_MAX_ASSET_BYTES) return -22;
    struct pb_loaded_app *owner=pb_resource_owner(app_id);
    if(!owner)return -2;
    if(owner->hdr.flags&PB_PKG_FLAG_RESOURCE_OPS){
        struct pb_resource_request r={.version=PB_RESOURCE_ABI,.action=PB_RESOURCE_WRITE,.slot=slot,.name=raw_name,.input=buf,.input_bytes=sz};
        long rc=pb_resource_call(owner,&r);if(!rc&&out_dur_ms)*out_dur_ms=r.duration_ms;return rc;
    }
    pb_ensure_dirs();

    char adir[96];
    if (pb_build_app_path(adir, sizeof(adir), "/setting/pb/assets/", app_id, "") != 0) return -22;
    (void)pb_sc(SYS_MKDIRAT, AT_FDCWD, (long)adir, 0755, 0, 0, 0);

    char stg[160], dst[160];
    if (slot >= 1u && slot <= 10u) {
        int is_look = pb_app_has_flag(app_id, PB_PKG_FLAG_HAS_LOOK_SLOTS) ||
                      (sz >= 8u && pb_memeq(buf, (const u8 *)"PBLF0001", 8u));
        if (is_look) {
            const struct pb_look_file_hdr *lhdr = NULL;
            const struct pb_look_meta *lmeta = NULL;
            long vrc = pb_look_validate(buf, (size_t)sz, &lhdr, &lmeta, NULL, NULL);
            if (vrc != 0) return vrc;
            if (out_dur_ms) *out_dur_ms = 0u;

            struct pb_buf bs, bd, bn, bl;
            char npath[160], lpath[160];
            jb_init(&bs, stg, sizeof(stg));
            jb_str(&bs, adir); jb_str(&bs, "/slot");
            if (slot < 10u) jb_raw(&bs, "0", 1);
            jb_u64(&bs, slot); jb_str(&bs, ".pblook.tmp");

            jb_init(&bd, dst, sizeof(dst));
            jb_str(&bd, adir); jb_str(&bd, "/slot");
            if (slot < 10u) jb_raw(&bd, "0", 1);
            jb_u64(&bd, slot); jb_str(&bd, ".pblook");

            long rc = pb_write_sync(stg, buf, sz);
            if (rc != 0) return rc;
            rc = pb_sc(SYS_RENAMEAT, AT_FDCWD, (long)stg, AT_FDCWD, (long)dst, 0, 0);
            if (rc != 0) return rc;

            jb_init(&bn, npath, sizeof(npath));
            jb_str(&bn, adir); jb_str(&bn, "/slot");
            if (slot < 10u) jb_raw(&bn, "0", 1);
            jb_u64(&bn, slot); jb_str(&bn, ".name");
            const char *lname = (lmeta && lmeta->name_utf8[0]) ? lmeta->name_utf8
                                : ((raw_name && raw_name[0]) ? raw_name : "custom.pblook");
            (void)pb_write_sync(npath, (const u8 *)lname, pb_strlen(lname, 63u));

            jb_init(&bl, lpath, sizeof(lpath));
            jb_str(&bl, adir); jb_str(&bl, "/slot");
            if (slot < 10u) jb_raw(&bl, "0", 1);
            jb_u64(&bl, slot); jb_str(&bl, ".label");
            const char *slabel = (lmeta && lmeta->short_label[0]) ? lmeta->short_label : "LUT";
            (void)pb_write_sync(lpath, (const u8 *)slabel, pb_strlen(slabel, 7u));

            pb_log_add(app_id, "look_slot", 1, 0, slot, 0, PB_EVT_ASSET_OP, 0);
            return 0;
        }

        return -95; /* A slot requires a package resource provider or existing look adapter. */
    }

    if (!pb_valid_asset_name(raw_name)) return -22;
    struct pb_buf bs, bd;
    jb_init(&bs, stg, sizeof(stg));
    jb_str(&bs, adir); jb_str(&bs, "/.tmp_"); jb_str(&bs, raw_name);
    jb_init(&bd, dst, sizeof(dst));
    jb_str(&bd, adir); jb_str(&bd, "/"); jb_str(&bd, raw_name);

    long rc = pb_write_sync(stg, buf, sz);
    if (rc != 0) return rc;
    rc = pb_sc(SYS_RENAMEAT, AT_FDCWD, (long)stg, AT_FDCWD, (long)dst, 0, 0);
    if (rc == 0) pb_log_add(app_id, "asset_file", 1, 0, sz, 0, PB_EVT_ASSET_OP, 0);
    return rc;
}

static long pb_asset_delete(const char *app_id, u32 slot, const char *name) {
    if (!pb_valid_app_id(app_id)) return -22;
    struct pb_loaded_app *owner=pb_resource_owner(app_id);if(!owner)return -2;
    if(owner->hdr.flags&PB_PKG_FLAG_RESOURCE_OPS){
        struct pb_resource_request r={.version=PB_RESOURCE_ABI,.action=PB_RESOURCE_DELETE,.slot=slot,.name=name};
        return pb_resource_call(owner,&r);
    }
    char adir[96], path[160];
    if (pb_build_app_path(adir, sizeof(adir), "/setting/pb/assets/", app_id, "") != 0) return -22;
    struct pb_buf bp;
    if (slot >= 1u && slot <= 10u) {
        static const char *const exts[3] = {".pblook", ".name", ".label"};
        for (u32 e = 0; e < 3u; ++e) {
            jb_init(&bp, path, sizeof(path));
            jb_str(&bp, adir); jb_str(&bp, "/slot");
            if (slot < 10u) jb_raw(&bp, "0", 1);
            jb_u64(&bp, slot); jb_str(&bp, exts[e]);
            (void)pb_sc(SYS_UNLINKAT, AT_FDCWD, (long)path, 0, 0, 0, 0);
        }
        return 0;
    }
    if (!pb_valid_asset_name(name)) return -22;
    jb_init(&bp, path, sizeof(path));
    jb_str(&bp, adir); jb_str(&bp, "/"); jb_str(&bp, name);
    return pb_sc(SYS_UNLINKAT, AT_FDCWD, (long)path, 0, 0, 0, 0);
}

static long pb_wireless_uninstall_app_ext_inner(struct pb_native_tx *tx, const char *app_id, int dry_run, u32 inject_fail_at,
                                          int *out_has_ftx, struct pb_flash_tx_result *out_ftx);
static long pb_wireless_uninstall_app_ext(const char *app_id, int dry_run, u32 inject_fail_at,
                                          int *out_has_ftx, struct pb_flash_tx_result *out_ftx) {
    PB_GUARD_SCOPE_IF(1);
    struct pb_native_tx tx={0};
    long result=pb_wireless_uninstall_app_ext_inner(&tx,app_id,dry_run,inject_fail_at,out_has_ftx,out_ftx);
    return pb_native_finish(&tx,result,out_ftx);
}

static long pb_wireless_uninstall_app_ext_inner(struct pb_native_tx *tx, const char *app_id, int dry_run, u32 inject_fail_at,
                                          int *out_has_ftx, struct pb_flash_tx_result *out_ftx) {
    if (out_has_ftx) *out_has_ftx = 0;
    if (out_ftx) memset(out_ftx, 0, sizeof(*out_ftx));
#if PB_GUARDED_LIFECYCLE
#endif
    char dst[128];
    if (pb_build_app_path(dst, sizeof(dst), "/setting/pb/apps/", app_id, ".pb") != 0) return -22;
    for (u32 i = 0; i < g_app_count; ++i) {
        if (!g_apps[i].used || pb_streq(g_apps[i].man.app_id, app_id, 32)) continue;
        const struct pb_dep_desc *deps = app_deps(&g_apps[i]);
        for (u32 d = 0; d < g_apps[i].man.dep_count; ++d) {
            if (deps[d].kind == PB_DEP_REQUIRES && pb_streq(deps[d].target_app_id, app_id, 32)) return -16;
        }
    }
    int found = -1;
    for (u32 i = 0; i < g_app_count; ++i) {
        if (g_apps[i].used && pb_streq(g_apps[i].man.app_id, app_id, 32)) { found = (int)i; break; }
    }
    if (found < 0) {
        long ofd = pb_sc(SYS_OPENAT, AT_FDCWD, (long)dst, O_RDONLY | O_CLOEXEC, 0, 0, 0);
        if (ofd < 0) return -2;
#if PB_GUARDED_LIFECYCLE
        if (pb_persistent_pending()) { pb_sc(SYS_CLOSE, ofd, 0, 0, 0, 0, 0); return PB_ERR_UNCERTAIN; }
        if (g_guard_inventory_unknown) { pb_sc(SYS_CLOSE, ofd, 0, 0, 0, 0, 0); return -74; }
#endif
        long osz = pb_sc(SYS_LSEEK, ofd, 0, 2, 0, 0, 0);
        if (osz < (long)sizeof(struct pb_pkg_header) || (u64)osz > PB_MAX_PKG_BYTES) {
            pb_sc(SYS_CLOSE, ofd, 0, 0, 0, 0, 0);
            return -74;
        }
        u64 omsz = a1_align((u64)osz, 4096u);
        long omap = pb_sc(SYS_MMAP, 0, (long)omsz, 3, 0x22, -1, 0);
        if ((u64)omap >= (u64)-4095LL) { pb_sc(SYS_CLOSE, ofd, 0, 0, 0, 0, 0); return -12; }
        u8 *obuf = (u8 *)omap;
        u64 ooff = 0;
        while (ooff < (u64)osz) {
            long r = pb_sc(SYS_PREAD64, ofd, (long)(obuf + ooff), (long)((u64)osz - ooff), (long)ooff, 0, 0);
            if (r == -4) continue;
            if (r <= 0) break;
            ooff += (u64)r;
        }
        pb_sc(SYS_CLOSE, ofd, 0, 0, 0, 0, 0);
        if (ooff != (u64)osz) { pb_sc(SYS_MUNMAP, omap, (long)omsz, 0, 0, 0, 0); return -5; }
        struct pb_loaded_app ocand;
        u8 odig[32];
        long orc = pb_validate_pkg_buffer(obuf, (u64)osz, &ocand, odig);
        if (orc == 0 && !pb_streq(ocand.man.app_id, app_id, 32)) orc = -74;
#if PB_GUARDED_LIFECYCLE
        if (orc == 0 && (pb_persistent(&ocand) || pb_guarded(&ocand))) orc = -74;
#endif
        if (orc == 0 && (ocand.hdr.flags & PB_PKG_FLAG_HAS_FLASH_TX)) {
            if (out_has_ftx) *out_has_ftx = 1;
            struct pb_flash_tx_view ofv;
            orc = pb_flash_tx_view_init(obuf, (u64)osz, &ocand.hdr, &ocand.man, &ofv);
            if (orc == 0) orc = pb_flash_tx_check_app_conflicts(&ofv, app_id);
            if (orc == 0) {
                struct pb_flash_tx_result ofres;
                orc = pb_flash_tx_run(app_id, &ofv, 0, dry_run, inject_fail_at, &ofres);
                if (out_ftx) *out_ftx = ofres;
            }
        }
        pb_sc(SYS_MUNMAP, omap, (long)omsz, 0, 0, 0, 0);
        if (orc != 0 || dry_run) return orc;
        long ourc = pb_sc(SYS_UNLINKAT, AT_FDCWD, (long)dst, 0, 0, 0, 0);
        if (ourc) return ourc;
#if PB_GUARDED_LIFECYCLE
        if (g_unadmitted_prereq_count) g_unadmitted_prereq_count--;
#endif
        struct pb_config_entry *oce = pb_cfg_find_or_add(app_id, PB_MODE_DISABLED);
        if (oce) { oce->mode = PB_MODE_DISABLED; (void)pb_cfg_save(); }
        if (out_has_ftx && *out_has_ftx && out_ftx) {
            pb_log_add(app_id, "flash_tx_uninstall", 1, 0, out_ftx->sectors_written, 0, PB_EVT_FLASH_TX, 0);
            pb_flush_log();
        }
        return 0;
    }
    if (g_apps[found].running || g_apps[found].execution_busy) return -16;

#if PB_GUARDED_LIFECYCLE
    struct pb_flash_tx_view fv;
    if (pb_persistent_pending()) return PB_ERR_UNCERTAIN;
    if (pb_persistent(&g_apps[found]) && (g_guard_inventory_unknown ||
        !pb_persistent_owner(&g_apps[found]))) return -74;
    if (pb_guarded(&g_apps[found])) {
        if (pb_guard_in_use(&g_apps[found], 1)) return -16;
        long rc = pb_guard_preflight(&g_apps[found], 1);
        if (rc) return rc;
    }
#endif
    if (g_apps[found].hdr.flags & PB_PKG_FLAG_HAS_FLASH_TX) {
        long vrc = pb_flash_tx_view_init(g_apps[found].pkg_map, g_apps[found].pkg_bytes,
                                         &g_apps[found].hdr, &g_apps[found].man, &fv);
        if (vrc != 0) return vrc;
        if (fv.hdr.grants_base_mask) {
            u64 still_granted = 0;
            for (u32 i = 0; i < g_app_count; ++i) {
                if (!g_apps[i].used || (int)i == found || !(g_apps[i].hdr.flags & PB_PKG_FLAG_HAS_FLASH_TX)) continue;
                struct pb_flash_tx_view ov;
                if (pb_flash_tx_view_init(g_apps[i].pkg_map, g_apps[i].pkg_bytes, &g_apps[i].hdr, &g_apps[i].man, &ov) == 0)
                    still_granted |= ov.hdr.grants_base_mask;
            }
            u64 lost = fv.hdr.grants_base_mask & ~still_granted;
            if (lost) {
                for (u32 i = 0; i < g_app_count; ++i) {
                    if (!g_apps[i].used || (int)i == found) continue;
                    if (g_apps[i].man.requires_base_mask & lost) return -16;
                }
            }
        }
        if (out_has_ftx) *out_has_ftx = 1;
        struct pb_flash_tx_result fres;
        if (fv.persistent && !dry_run) {
            long begin=pb_native_begin(tx,&g_apps[found],&fv,0);
            if (begin) return begin;
        }
        long frc = pb_flash_tx_run(app_id, &fv, 0 /* revert */, dry_run, inject_fail_at, &fres);
        if (out_ftx) *out_ftx = fres;
        if (frc != 0 || dry_run) return frc;
    } else if (dry_run) {
        return 0;
    }

    if(g_apps[found].hdr.flags&PB_PKG_FLAG_RESOURCE_OPS){
        struct pb_resource_request r={.version=PB_RESOURCE_ABI,.action=PB_RESOURCE_CLEANUP};
        long rc=pb_resource_call(&g_apps[found],&r);
        if (rc && pb_persistent(&g_apps[found]))
            return pb_persistent_restore(&g_apps[found],&fv,rc,out_ftx);
        if (rc) return rc;
    }else if(g_apps[found].hdr.flags&PB_PKG_FLAG_HAS_LOOK_SLOTS){
        for(u32 slot=1;slot<=10u;slot++)(void)pb_asset_delete(app_id,slot,0);
    }
#if PB_GUARDED_LIFECYCLE
    long unlink_rc = pb_sc(SYS_UNLINKAT, AT_FDCWD, (long)dst, 0, 0, 0, 0);
    if (unlink_rc && pb_persistent(&g_apps[found]))
        return pb_persistent_restore(&g_apps[found],&fv,unlink_rc,out_ftx);
    if (unlink_rc && (pb_guarded(&g_apps[found]) || pb_personal(&g_apps[found].hdr))) return unlink_rc;
#else
    (void)pb_sc(SYS_UNLINKAT, AT_FDCWD, (long)dst, 0, 0, 0, 0);
#endif
    g_apps[found].used = 0;
    g_apps[found].running = 0;
    struct pb_config_entry *ce = pb_cfg_find_or_add(app_id, PB_MODE_DISABLED);
    if (ce) { ce->mode = PB_MODE_DISABLED; (void)pb_cfg_save(); }
    if (out_has_ftx && *out_has_ftx && out_ftx) {
        pb_log_add(app_id, "flash_tx_uninstall", 1, 0, out_ftx->sectors_written, 0, PB_EVT_FLASH_TX, 0);
        pb_flush_log();
    }
    return 0;
}

/* ---- Minimal HTTP/1.1 Parser & JSON Extractors ---- */
static const char *http_find_substr(const char *hay, u64 hlen, const char *needle) {
    u32 nlen = pb_strlen(needle, 64);
    if (!nlen || nlen > hlen) return 0;
    for (u64 i = 0; i + nlen <= hlen; ++i) {
        if (pb_memeq((const u8 *)(hay + i), (const u8 *)needle, nlen)) return hay + i;
    }
    return 0;
}

static int http_header_val(const char *hdrs, u64 hlen, const char *name, char *out, u32 cap) {
    u32 nlen = pb_strlen(name, 64);
    for (u64 i = 0; i + nlen + 1u < hlen; ++i) {
        if (i > 0 && hdrs[i - 1] != '\n') continue;
        int match = 1;
        for (u32 j = 0; j < nlen; ++j) {
            char a = hdrs[i + j], b = name[j];
            if (a >= 'A' && a <= 'Z') a += 32;
            if (b >= 'A' && b <= 'Z') b += 32;
            if (a != b) { match = 0; break; }
        }
        if (match && hdrs[i + nlen] == ':') {
            u64 p = i + nlen + 1u;
            while (p < hlen && (hdrs[p] == ' ' || hdrs[p] == '\t')) ++p;
            u32 k = 0;
            while (p < hlen && hdrs[p] != '\r' && hdrs[p] != '\n' && k + 1u < cap) out[k++] = hdrs[p++];
            out[k] = 0;
            return 1;
        }
    }
    out[0] = 0;
    return 0;
}

static int query_get_param(const char *path, const char *key, char *out, u32 cap) {
    const char *q = http_find_substr(path, pb_strlen(path, 192u), "?");
    if (!q) return 0;
    ++q;
    u32 klen = pb_strlen(key, 32u);
    while (*q) {
        if (pb_memeq((const u8 *)q, (const u8 *)key, klen) && q[klen] == '=') {
            const char *v = q + klen + 1u;
            u32 n = 0;
            while (v[n] && v[n] != '&' && n + 1u < cap) { out[n] = v[n]; ++n; }
            out[n] = 0;
            return 1;
        }
        while (*q && *q != '&') ++q;
        if (*q == '&') ++q;
    }
    return 0;
}

static int json_get_str(const char *body, u64 blen, const char *key, char *out, u32 cap) {
    char pat[48];
    struct pb_buf b;
    jb_init(&b, pat, sizeof(pat));
    jb_raw(&b, "\"", 1); jb_str(&b, key); jb_raw(&b, "\"", 1);
    const char *p = http_find_substr(body, blen, pat);
    if (!p) return 0;
    p += b.len;
    const char *end = body + blen;
    while (p < end && (*p == ' ' || *p == ':')) ++p;
    if (p >= end || *p != '"') return 0;
    ++p;
    u32 k = 0;
    while (p < end && *p != '"' && k + 1u < cap) out[k++] = *p++;
    out[k] = 0;
    return p < end && *p == '"';
}

static int json_get_u32(const char *body, u64 blen, const char *key, u32 *out) {
    char pat[48];
    struct pb_buf b;
    jb_init(&b, pat, sizeof(pat));
    jb_raw(&b, "\"", 1); jb_str(&b, key); jb_raw(&b, "\"", 1);
    const char *p = http_find_substr(body, blen, pat);
    if (!p) return 0;
    p += b.len;
    const char *end = body + blen;
    while (p < end && (*p == ' ' || *p == ':')) ++p;
    if (p >= end || *p < '0' || *p > '9') return 0;
    u32 v = 0;
    while (p < end && *p >= '0' && *p <= '9') { v = v * 10u + (u32)(*p - '0'); ++p; }
    *out = v;
    return 1;
}

static void http_write_resp_ext(struct pb_buf *out, u32 status, const char *reason,
                                const char *ctype, const char *extra_hdr, const u8 *body, u64 blen) {
    jb_str(out, "HTTP/1.1 "); jb_u64(out, status); jb_raw(out, " ", 1); jb_str(out, reason);
    jb_str(out, "\r\nContent-Type: "); jb_str(out, ctype);
    if (extra_hdr && extra_hdr[0]) { jb_str(out, "\r\n"); jb_str(out, extra_hdr); }
    jb_str(out, "\r\nContent-Length: "); jb_u64(out, blen);
    jb_str(out, "\r\nConnection: close\r\nCache-Control: no-store\r\n\r\n");
    jb_raw(out, (const char *)body, blen);
}

static void http_write_resp(struct pb_buf *out, u32 status, const char *reason,
                            const char *ctype, const char *body, u64 blen) {
    http_write_resp_ext(out, status, reason, ctype, 0, (const u8 *)body, blen);
}

static void http_json_err(struct pb_buf *out, u32 status, const char *msg, i64 code) {
    char jb[256];
    struct pb_buf b;
    jb_init(&b, jb, sizeof(jb));
    jb_str(&b, "{\"ok\":false,\"error\":"); jb_qstr(&b, msg);
    jb_str(&b, ",\"code\":"); jb_i64(&b, code); jb_str(&b, "}");
    http_write_resp(out, status, status == 401 ? "Unauthorized" : (status == 403 ? "Forbidden" : "Bad Request"),
                    "application/json", b.data, b.len);
}

/* Base owns authentication, bounds and transport; package owns format/slot semantics. */
static int pb_resource_slot(const char *value,u32 *slot){
    u32 n=pb_strlen(value,16u);if(!n||n>9u||(value[0]=='0'&&n>1u))return 0;
    u32 v=0;for(u32 i=0;i<n;i++){if(value[i]<'0'||value[i]>'9')return 0;v=v*10u+(u32)(value[i]-'0');}
    *slot=v;return 1;
}
static void http_read_resource(struct pb_buf *out,const char *aid,u32 slot,const char *name) {
    u64 cap=PB_MAX_ASSET_BYTES;long map=pb_sc(SYS_MMAP,0,(long)cap,3,0x22,-1,0);
    if((u64)map>=(u64)-4095LL){http_json_err(out,503,"no_memory",-12);return;}
    struct pb_resource_request r={.version=PB_RESOURCE_ABI,.action=PB_RESOURCE_READ,.slot=slot,.name=name,.output=(u8*)map,.output_cap=cap};
    long rc=pb_resource_request(aid,&r);
    if(!rc){
        u32 n=pb_strlen(r.content_type,sizeof(r.content_type));
        if(!n||n==sizeof(r.content_type))rc=-22;
        for(u32 i=0;i<n;i++)if((u8)r.content_type[i]<32u||(u8)r.content_type[i]>126u)rc=-22;
    }
    if(rc)http_json_err(out,rc==-2?404:400,"resource_unavailable",rc);
    else http_write_resp_ext(out,200,"OK",r.content_type,0,r.output,r.output_bytes);
    pb_sc(SYS_MUNMAP,map,(long)cap,0,0,0,0);
}

static void jb_append_look_assets(struct pb_buf *j, const char *app_id) {
    char adir[96], fpath[160], npath[160], lpath[160], nbuf[72], lbuf[16];
    if (pb_build_app_path(adir, sizeof(adir), "/setting/pb/assets/", app_id, "") != 0) return;
    u32 first = 1;
    for (u32 sl = 1u; sl <= 10u; ++sl) {
        struct pb_buf bf, bn, bl;
        jb_init(&bf, fpath, sizeof(fpath));
        jb_str(&bf, adir); jb_str(&bf, "/slot"); if (sl < 10u) jb_raw(&bf, "0", 1); jb_u64(&bf, sl); jb_str(&bf, ".pblook");
        long fd = pb_sc(SYS_OPENAT, AT_FDCWD, (long)fpath, O_RDONLY | O_CLOEXEC, 0, 0, 0);
        if (fd < 0) continue;
        long sz = pb_sc(SYS_LSEEK, fd, 0, 2, 0, 0, 0);
        pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
        if (sz < (long)(sizeof(struct pb_look_file_hdr) + sizeof(struct pb_look_meta))) continue;

        jb_init(&bn, npath, sizeof(npath));
        jb_str(&bn, adir); jb_str(&bn, "/slot"); if (sl < 10u) jb_raw(&bn, "0", 1); jb_u64(&bn, sl); jb_str(&bn, ".name");
        memset(nbuf, 0, sizeof(nbuf));
        u64 nlen = 0;
        if (pb_read_all(npath, (u8 *)nbuf, sizeof(nbuf) - 1u, &nlen) != 0 || !nlen) {
            jb_init(&bn, nbuf, sizeof(nbuf));
            jb_str(&bn, "slot"); if (sl < 10u) jb_raw(&bn, "0", 1); jb_u64(&bn, sl); jb_str(&bn, ".pblook");
        }

        jb_init(&bl, lpath, sizeof(lpath));
        jb_str(&bl, adir); jb_str(&bl, "/slot"); if (sl < 10u) jb_raw(&bl, "0", 1); jb_u64(&bl, sl); jb_str(&bl, ".label");
        memset(lbuf, 0, sizeof(lbuf));
        u64 llen = 0;
        if (pb_read_all(lpath, (u8 *)lbuf, sizeof(lbuf) - 1u, &llen) != 0 || !llen) {
            pb_strcopy(lbuf, "LUT", sizeof(lbuf));
        }

        if (!first) jb_raw(j, ",", 1);
        first = 0;
        jb_str(j, "{\"slot\":"); jb_u64(j, sl);
        jb_str(j, ",\"name\":"); jb_qstr(j, nbuf);
        jb_str(j, ",\"label\":"); jb_qstr(j, lbuf);
        jb_str(j, ",\"bytes\":"); jb_u64(j, (u64)sz);
        jb_str(j, "}");
    }
}

/* ---- Deterministic HTTP/1.1 Request Dispatcher ---- */
static char g_json_scratch[16384];

static long pb_http_handle_buffer(const u8 *req_raw, u64 req_len, u8 *resp_out, u64 resp_cap, u64 *resp_len) {
    struct pb_buf out;
    jb_init(&out, (char *)resp_out, resp_cap);
    g_wifi.last_activity_ns = pb_now_ns();

    const char *req = (const char *)req_raw;
    const char *sep = http_find_substr(req, req_len, "\r\n\r\n");
    if (!sep) {
        http_json_err(&out, 400, "malformed_http", -22);
        *resp_len = out.len;
        return 0;
    }
    u64 hlen = (u64)(sep - req) + 2u;
    const u8 *body = (const u8 *)(sep + 4);
    u64 blen = req_len - (u64)(body - req_raw);

    char method[12], full_path[192], path[96];
    u32 mi = 0, pi = 0;
    u64 pos = 0;
    while (pos < hlen && req[pos] != ' ' && mi + 1u < sizeof(method)) method[mi++] = req[pos++];
    method[mi] = 0;
    if (pos < hlen && req[pos] == ' ') ++pos;
    while (pos < hlen && req[pos] != ' ' && req[pos] != '\r' && pi + 1u < sizeof(full_path)) full_path[pi++] = req[pos++];
    full_path[pi] = 0;
    u32 qi = 0;
    while (full_path[qi] && full_path[qi] != '?' && qi + 1u < sizeof(path)) { path[qi] = full_path[qi]; ++qi; }
    path[qi] = 0;

    /* 1. Public Shared Web Console Shell at GET / (prefers hot-reloaded shell.html.gz, falls back to compiled-in) */
    if (pb_streq(method, "GET", 12) && (pb_streq(path, "/", 96) || pb_streq(path, "/index.html", 96))) {
        const u8 *serve_buf = pb_webui_gz;
        u64 serve_len = sizeof(pb_webui_gz);
        struct pb_core_slot_meta smeta;
        u64 mlen = 0, slen = 0;
        if (pb_read_all("/setting/pb/core/shell.meta", (u8 *)&smeta, sizeof(smeta), &mlen) == 0 &&
            mlen == sizeof(smeta) && pb_memeq(smeta.magic, (const u8 *)"PBSHEL01", 8) &&
            smeta.crc32 == pb_crc32((const u8 *)&smeta, sizeof(smeta) - 8u) &&
            smeta.bytes >= 32u && smeta.bytes <= sizeof(g_shell_override_buf) &&
            pb_read_all("/setting/pb/core/shell.html.gz", g_shell_override_buf, smeta.bytes, &slen) == 0 &&
            slen == smeta.bytes) {
            u8 dig[32];
            pb_sha256_calc(g_shell_override_buf, (u32)slen, dig);
            if (pb_memeq(dig, smeta.sha256, 32u)) {
#ifdef PB_PRODUCTION_BOOT
                struct pb_loaded_app shell;
                u8 content_digest[32];
                if (pb_validate_pkg_buffer(g_shell_override_buf, slen, &shell, content_digest) == 0 &&
                    shell.hdr.kind == PB_KIND_WEBUI_UPDATE && shell.hdr.payload_bytes >= 32u) {
                    const u8 *gz = g_shell_override_buf + shell.hdr.payload_off;
                    if (gz[0] == 0x1fu && gz[1] == 0x8bu) {
                        serve_buf = gz;
                        serve_len = shell.hdr.payload_bytes;
                    }
                }
#else
                serve_buf = g_shell_override_buf;
                serve_len = slen;
#endif
            }
        }
        http_write_resp_ext(&out, 200, "OK", "text/html; charset=utf-8", "Content-Encoding: gzip",
                            serve_buf, serve_len);
        *resp_len = out.len;
        return 0;
    }

    /* Read-only identification from the official site, before PIN authentication. */
    if (pb_streq(method, "GET", 12) && pb_streq(path, "/api/discovery", 96)) {
        char origin[64];
        if (!http_header_val(req, hlen, "origin", origin, sizeof(origin)) ||
            !pb_streq(origin, "https://pb.susukele.com", sizeof(origin))) {
            http_json_err(&out, 403, "origin_not_allowed", -13);
        } else {
            char ip[16];
            pb_read_wlan_ip(ip, sizeof(ip));
            struct pb_buf identity;
            jb_init(&identity, g_json_scratch, sizeof(g_json_scratch));
            jb_str(&identity, "{\"brand\":\"PowerBox\",\"model\":\"ILCE-6700\",\"ip\":");
            jb_qstr(&identity, ip);
            jb_str(&identity, ",\"port\":6700}");
            http_write_resp_ext(&out, 200, "OK", "application/json",
                "Access-Control-Allow-Origin: https://pb.susukele.com\r\nVary: Origin",
                (const u8 *)identity.data, identity.len);
        }
        *resp_len = out.len;
        return 0;
    }

    /* 2. Public Bootstrap Metadata at GET /api/bootstrap */
    if (pb_streq(method, "GET", 12) && pb_streq(path, "/api/bootstrap", 96)) {
        const char *market_base = g_cfg.remote_ui_base[0] ? g_cfg.remote_ui_base : PB_DEFAULT_REMOTE_UI_BASE;
        struct pb_buf j;
        jb_init(&j, g_json_scratch, sizeof(g_json_scratch));
        jb_str(&j, "{\"ok\":true,\"brand\":\"PowerBox\",\"model\":\"ILCE-6700\",\"firmware\":\"2.00\",\"core_version\":\"");
        jb_str(&j, PB_CORE_VERSION_STR);
        jb_str(&j, "\",\"remote_ui_base\":"); jb_qstr(&j, market_base);
        jb_str(&j, ",\"catalog_url\":\"");
        if (market_base[0]) { jb_str(&j, market_base); jb_str(&j, "/catalog/a6700-2.00.json"); }
        jb_str(&j, "\"}");
        http_write_resp(&out, 200, "OK", "application/json", j.data, j.len);
        *resp_len = out.len;
        return 0;
    }

    /* 3. Fixed 4-Digit PIN Authentication at POST /api/auth (no lockout) */
    if (pb_streq(method, "POST", 12) && pb_streq(path, "/api/auth", 96)) {
        char pin[16];
        if (!json_get_str((const char *)body, blen, "pin", pin, sizeof(pin)) ||
            !pb_memeq((const u8 *)pin, (const u8 *)g_wifi.pin, 5u)) {
            http_json_err(&out, 401, "invalid_pin", -13);
            *resp_len = out.len;
            return 0;
        }
        struct pb_buf j;
        jb_init(&j, g_json_scratch, sizeof(g_json_scratch));
        jb_str(&j, "{\"ok\":true,\"token\":"); jb_qstr(&j, g_wifi.token); jb_str(&j, "}");
        http_write_resp(&out, 200, "OK", "application/json", j.data, j.len);
        *resp_len = out.len;
        return 0;
    }

    /* All other /api/ endpoints require valid X-PB-Token (or legacy X-P67-Token) */
    char tok[64];
    int has_tok = http_header_val(req, hlen, "x-pb-token", tok, sizeof(tok)) ||
                  http_header_val(req, hlen, "x-p67-token", tok, sizeof(tok));
    if (!has_tok || !pb_memeq((const u8 *)tok, (const u8 *)g_wifi.token, 33u)) {
        http_json_err(&out, 401, "unauthorized", -13);
        *resp_len = out.len;
        return 0;
    }

    struct pb_buf j;
    jb_init(&j, g_json_scratch, sizeof(g_json_scratch));

    int get=pb_streq(method,"GET",12),post=pb_streq(method,"POST",12);
    int detail=get && pb_streq(full_path,"/api/core/trial",192);
    int confirm=post && pb_streq(full_path,"/api/core/confirm-trial",192);
    int plan=post && pb_streq(full_path,"/api/native/plan-recovery",192);
    int recover=post && pb_streq(full_path,"/api/native/confirm-recovery",192);
    if (detail || confirm || plan || recover) {
        long rc=detail ? pb_trial_status(&j) : confirm ? pb_accept_core(body,blen) :
                pb_restore_native_api(body,blen,plan);
        if (rc) http_json_err(&out,409,"management_rejected",rc);
        else {
            if (!detail) {
                jb_str(&j,"{\"ok\":true,\"generation\":"); jb_u64(&j,g_req.boot_generation);
                jb_str(&j,",\"dry_run\":"); jb_u64(&j,plan ? 1u : 0u);
                jb_str(&j,",\"restart_required\":"); jb_str(&j,recover ? "true}" : "false}");
            }
            http_write_resp(&out,200,"OK","application/json",j.data,j.len);
        }
    } else if (post && pb_trial_active() &&
               !pb_streq(full_path,"/api/install?dry_run=1",192)) {
        http_json_err(&out,409,"core_trial_unconfirmed",-16);
    } else if (pb_streq(method, "GET", 12) && pb_streq(path, "/api/status", 96)) {
        jb_str(&j, "{\"ok\":true,\"model\":\"ILCE-6700\",\"firmware\":\"2.00\",\"core_version\":\"");
        jb_str(&j, PB_CORE_VERSION_STR);
        jb_str(&j, "\",\"boot_gen\":"); jb_u64(&j, g_log.boot_gen);
        jb_str(&j, ",\"safe_mode\":"); jb_u64(&j, g_log.safe_mode);
        jb_str(&j, ",\"base_caps_mask\":"); jb_u64(&j, g_req.base_caps_mask);
        jb_str(&j, ",\"safe_next_boot\":"); jb_u64(&j, (g_cfg.flags & PB_CFG_SAFE_NEXT_BOOT) ? 1u : 0u);
        jb_str(&j, ",\"personal_signing\":1,\"third_party_import\":1");
        jb_str(&j, ",\"dev_mode\":"); jb_u64(&j, (g_cfg.flags & PB_CFG_DEV_MODE) ? 1u : 0u);
        jb_str(&j, ",\"wifi_on_boot\":"); jb_u64(&j, (g_cfg.flags & PB_CFG_WIFI_ON_BOOT) ? 1u : 0u);
        jb_str(&j, ",\"wifi_auto_mode\":"); jb_qstr(&j, pb_wifi_auto_mode());
        jb_str(&j, ",\"wifi_auto_explicit\":"); jb_u64(&j, (g_cfg.flags & PB_CFG_WIFI_AUTO_EXPLICIT) ? 1u : 0u);
        jb_str(&j, ",\"wifi_start_on_boot\":"); jb_u64(&j, pb_wifi_should_auto_start(g_log.safe_mode));
        jb_str(&j, ",\"schedule_version\":"); jb_u64(&j, g_log.schedule_version);
        jb_str(&j, ",\"sched_source\":"); jb_u64(&j, g_log.sched_source);
        jb_str(&j, ",\"wlan_ip\":"); jb_qstr(&j, g_wifi.wlan_ip);
        jb_str(&j, ",\"wifi_guard_active\":"); jb_u64(&j, pb_wifi_always_on() ? 1u : 0u);
        jb_str(&j, ",\"wifi_keepalive_probes\":"); jb_u64(&j, g_wifi_guard.keepalive_probes);
        jb_str(&j, ",\"wifi_reconnect_attempts\":"); jb_u64(&j, g_wifi_guard.reconnect_attempts);
        jb_str(&j, ",\"wifi_reconnect_recoveries\":"); jb_u64(&j, g_wifi_guard.reconnect_recoveries);
        jb_str(&j, ",\"wifi_pm_rc\":"); jb_i64(&j, g_wifi_guard.last_pm_rc);
        jb_str(&j, ",\"wifi_guard_skip\":"); jb_u64(&j, g_wifi_guard.last_skip_reason);
        jb_str(&j, ",\"wifi_direct_active\":"); jb_u64(&j, g_wifi_guard.direct_active);
        jb_str(&j, ",\"cold_reboot_supported\":1,\"native_upgrade_supported\":1,\"mymenu_persist_supported\":1,\"mymenu_saved_count\":");
        jb_u64(&j, g_pb_mymenu_saved_count);
        jb_str(&j, ",\"mymenu_restored_count\":");
        jb_u64(&j, g_pb_mymenu_restored_count);
        jb_str(&j, ",\"auto_recover_verified\":1");
        jb_str(&j, ",\"menu_mounted\":"); jb_u64(&j, (g_menu_mount_rc == 0) ? 1u : 0u);
        jb_str(&j, ",\"menu_rc\":"); jb_i64(&j, g_menu_mount_rc);
        jb_str(&j, ",\"menu_flags\":"); jb_u64(&j, g_menu_mount_flags);
#ifdef PB_MENU_UPDATES
        u64 active_menu = pb_menu_active_version();
        u64 saved_menu = pb_menu_saved_version();
        jb_str(&j, ",\"menu_version_code\":"); jb_u64(&j, active_menu);
        jb_str(&j, ",\"pending_menu_version_code\":"); jb_u64(&j, saved_menu != active_menu ? saved_menu : 0u);
#endif
        jb_str(&j, ",\"menu_quarantined\":"); jb_u64(&j, (g_cfg.flags & PB_CFG_MENU_QUARANTINED) ? 1u : 0u);
        jb_str(&j, ",\"factory_uninstalled\":"); jb_u64(&j, g_pb_factory_uninstalled);
        jb_str(&j, ",\"sd_state\":");
        jb_qstr(&j, g_sd_state == PB_SD_SAFE_TRIGGERED ? "safe_triggered" :
                    (g_sd_state == PB_SD_MOUNTED_NO_MARKER ? "mounted_no_marker" : "not_mounted"));
        jb_str(&j, ",\"core_just_confirmed\":"); jb_u64(&j, g_core_just_confirmed);
        if (g_core_state_valid && g_core_state.pending_status == PB_CORE_PENDING_STAGED && g_core_state.pending_ver) {
            char pv[24]; pb_fmt_ver(g_core_state.pending_ver, pv);
            jb_str(&j, ",\"pending_core_version\":"); jb_qstr(&j, pv);
            jb_str(&j, ",\"pending_core_status\":\"staged\"");
        } else if (g_core_state_valid && g_core_state.pending_status == PB_CORE_PENDING_ROLLED_BACK && g_core_state.failed_ver) {
            char fv[24]; pb_fmt_ver(g_core_state.failed_ver, fv);
            jb_str(&j, ",\"failed_core_version\":"); jb_qstr(&j, fv);
            jb_str(&j, ",\"pending_core_status\":\"rolled_back\"");
        } else {
            jb_str(&j, ",\"pending_core_status\":\"none\"");
        }
        if (g_prev_boot_valid) {
            jb_str(&j, ",\"prev_boot\":{\"boot_gen\":"); jb_u64(&j, g_prev_boot_log.boot_gen);
            jb_str(&j, ",\"phases_ok\":"); jb_u64(&j, g_prev_boot_log.phases_ok);
            jb_str(&j, ",\"phases_failed\":"); jb_u64(&j, g_prev_boot_log.phases_failed);
            jb_str(&j, ",\"safe_mode\":"); jb_u64(&j, g_prev_boot_log.safe_mode);
            jb_str(&j, "}");
        }
        jb_str(&j, ",\"apps\":[");
        u32 first = 1;
        for (u32 i = 0; i < g_app_count; ++i) {
            if (!g_apps[i].used) continue;
            if (!first) jb_raw(&j, ",", 1);
            first = 0;
            struct pb_config_entry *ce = pb_cfg_find(g_apps[i].man.app_id);
            jb_str(&j, "{\"app_id\":"); jb_qstr(&j, g_apps[i].man.app_id);
            jb_str(&j, ",\"display_name\":"); jb_qstr(&j, g_apps[i].man.display_name);
            jb_str(&j, ",\"kind\":"); jb_u64(&j, g_apps[i].hdr.kind);
            jb_str(&j, ",\"version_code\":"); jb_u64(&j, g_apps[i].hdr.version_code);
            jb_str(&j, ",\"mode\":"); jb_u64(&j, g_apps[i].config_mode);
            if (pb_personal(&g_apps[i].hdr)) {
                jb_str(&j,",\"personal\":1,\"personal_locked\":");
                jb_u64(&j,!pb_personal_allowed(&g_apps[i]));
            }
            jb_str(&j, ",\"user_priority\":"); jb_u64(&j, ce ? ce->user_priority : 0u);
            jb_str(&j, ",\"running\":"); jb_u64(&j, g_apps[i].running);
            jb_str(&j, ",\"native_menu_visible\":"); jb_i64(&j, pb_menu_app_ready_visible(&g_apps[i]));
            jb_str(&j, ",\"needs_reboot\":"); jb_u64(&j, g_apps[i].needs_reboot);
            jb_str(&j, ",\"quarantined\":"); jb_u64(&j, g_apps[i].quarantined);
            jb_str(&j, ",\"hot_stop\":"); jb_u64(&j, (g_apps[i].hdr.flags & PB_PKG_FLAG_HOT_STOP) ? 1u : 0u);
            jb_str(&j, ",\"depends_on\":[");
            const struct pb_dep_desc *deps = app_deps(&g_apps[i]);
            u32 df = 1;
            for (u32 d = 0; d < g_apps[i].man.dep_count; ++d) {
                if (deps[d].kind == PB_DEP_REQUIRES || deps[d].kind == PB_DEP_AFTER) {
                    if (!df) jb_raw(&j, ",", 1);
                    df = 0;
                    jb_qstr(&j, deps[d].target_app_id);
                }
            }
            jb_str(&j, "]");
            if(g_apps[i].hdr.flags&PB_PKG_FLAG_RESOURCE_OPS){
                jb_str(&j,",\"asset_spec\":");jb_append_resources(&j,g_apps[i].man.app_id,PB_RESOURCE_DESCRIBE);
                jb_str(&j,",\"assets\":");jb_append_resources(&j,g_apps[i].man.app_id,PB_RESOURCE_LIST);
            } else if (g_apps[i].hdr.flags & PB_PKG_FLAG_HAS_LOOK_SLOTS) {
                jb_str(&j, ",\"asset_spec\":{\"kind\":\"look_slots\",\"slots\":10,\"accept\":\".pblook\",\"target_dir\":\"/setting/pb/assets/");
                jb_str(&j, g_apps[i].man.app_id);
                jb_str(&j, "/\",\"hint\":\"A6700 独立 10 槽自定义创意外观（.pblook，不占用原厂自订 1-6）\",\"hint_en\":\"10 independent A6700 Custom Creative Look slots (.pblook, preserves stock Custom 1-6)\"},\"assets\":[");
                jb_append_look_assets(&j, g_apps[i].man.app_id);
                jb_str(&j, "]");
            }
            jb_str(&j, "}");
        }
        jb_str(&j, "]}");
        http_write_resp(&out, 200, "OK", "application/json", j.data, j.len);
    } else if (pb_streq(method, "GET", 12) && pb_streq(path, "/api/logs", 96)) {
        jb_str(&j, "{\"ok\":true,\"boot_gen\":"); jb_u64(&j, g_log.boot_gen);
        jb_str(&j, ",\"phases_ok\":"); jb_u64(&j, g_log.phases_ok);
        jb_str(&j, ",\"phases_failed\":"); jb_u64(&j, g_log.phases_failed);
        jb_str(&j, ",\"records\":[");
        for (u32 i = 0; i < g_log.record_count; ++i) {
            if (i) jb_raw(&j, ",", 1);
            const struct pb_log_record *r = &g_log.records[i];
            jb_str(&j, "{\"seq\":"); jb_u64(&j, r->order_seq);
            jb_str(&j, ",\"app_id\":"); jb_qstr(&j, r->app_id);
            jb_str(&j, ",\"phase\":"); jb_qstr(&j, r->phase_id);
            jb_str(&j, ",\"attempts\":"); jb_u64(&j, r->attempts);
            jb_str(&j, ",\"status\":"); jb_i64(&j, r->status);
            jb_str(&j, ",\"detail\":"); jb_u64(&j, r->detail);
            if (r->event_kind == PB_EVT_APP_QUARANTINED && g_log.interrupted_checkpoint) {
                jb_str(&j, ",\"interrupted_checkpoint\":");
                jb_u64(&j, g_log.interrupted_checkpoint);
            }
            jb_str(&j, ",\"elapsed_ms\":"); jb_u64(&j, r->elapsed_ns / 1000000ULL);
            jb_str(&j, ",\"event\":"); jb_qstr(&j, r->status == 0 ? "OK" : "ERR");
            jb_str(&j, "}");
        }
        jb_str(&j, "]}");
        http_write_resp(&out, 200, "OK", "application/json", j.data, j.len);
    } else if (pb_streq(method, "POST", 12) && pb_streq(path, "/api/install", 96)) {
        char eph_h[16], dry_s[16], inj_s[16];
        int eph = (http_header_val(req, hlen, "x-pb-ephemeral", eph_h, sizeof(eph_h)) ||
                   http_header_val(req, hlen, "x-p67-ephemeral", eph_h, sizeof(eph_h))) && eph_h[0] == '1';
        int dry_run = query_get_param(full_path, "dry_run", dry_s, sizeof(dry_s)) && dry_s[0] == '1';
        u32 inject_fail_at = 0;
        if ((g_cfg.flags & PB_CFG_DEV_MODE) && query_get_param(full_path, "inject_fail_at", inj_s, sizeof(inj_s))) {
            for (u32 k = 0; inj_s[k] >= '0' && inj_s[k] <= '9'; ++k) inject_fail_at = inject_fail_at * 10u + (u32)(inj_s[k] - '0');
        }
        char aid[32]; u64 ver = 0; u32 pkind = 0;
        int has_ftx = 0;
        struct pb_flash_tx_result ftx;
        memset(aid, 0, sizeof(aid));
        long rc = pb_wireless_install_pkg(body, blen, eph, dry_run, inject_fail_at, aid, &ver, &pkind, &has_ftx, &ftx);
        if (rc != 0) {
            if (pkind == PB_KIND_MENU_UPDATE && rc == -16) {
                http_json_err(&out, 409, "menu_update_pending", rc);
            } else if (rc == PB_EXEC_CAP_UNSUPPORTED) {
                http_json_err(&out, 409, "execution_capability_unsupported", rc);
            } else if (pkind && rc == -19) {
                http_json_err(&out, 409, "base_capability_missing", rc);
            } else if (has_ftx) {
                jb_str(&j, "{\"ok\":false,\"error\":\"flash_tx_install_failed\",\"code\":"); jb_i64(&j, rc);
                jb_str(&j, ",\"block_access_ok\":"); jb_u64(&j, ftx.block_access_ok);
                jb_str(&j, ",\"flash_sectors_checked\":"); jb_u64(&j, ftx.sectors_checked);
                jb_str(&j, ",\"flash_sectors_to_write\":"); jb_u64(&j, ftx.sectors_to_write);
                jb_str(&j, ",\"flash_sectors_written\":"); jb_u64(&j, ftx.sectors_written);
                jb_str(&j, ",\"rollback_attempted\":"); jb_u64(&j, ftx.rollback_attempted);
                jb_str(&j, ",\"rollback_verified\":"); jb_u64(&j, ftx.rollback_verified);
                jb_str(&j, ",\"failed_sector\":"); jb_u64(&j, ftx.failed_sector);
                jb_str(&j, "}");
                http_write_resp(&out, rc == -13 ? 403 : 409, rc == -13 ? "Forbidden" : "Conflict",
                                "application/json", j.data, j.len);
            } else {
                http_json_err(&out, rc == -13 ? 403 : (rc == -16 ? 409 : 400), "install_rejected", rc);
            }
        } else {
            char vstr[24]; pb_fmt_ver(ver, vstr);
            jb_str(&j, "{\"ok\":true,\"app_id\":"); jb_qstr(&j, aid);
            jb_str(&j, ",\"version_code\":"); jb_u64(&j, ver);
            jb_str(&j, ",\"version\":"); jb_qstr(&j, vstr);
            jb_str(&j, ",\"kind\":"); jb_u64(&j, pkind);
            jb_str(&j, ",\"ephemeral\":"); jb_u64(&j, (u64)eph);
            jb_str(&j, ",\"dry_run\":"); jb_u64(&j, dry_run ? 1u : 0u);
            if (has_ftx) {
                jb_str(&j, ",\"flash_tx\":true,\"block_access_ok\":"); jb_u64(&j, ftx.block_access_ok);
                jb_str(&j, ",\"flash_sectors_checked\":"); jb_u64(&j, ftx.sectors_checked);
                jb_str(&j, ",\"flash_sectors_to_write\":"); jb_u64(&j, ftx.sectors_to_write);
                jb_str(&j, ",\"flash_sectors_written\":"); jb_u64(&j, ftx.sectors_written);
                jb_str(&j, ",\"flash_sectors_already\":"); jb_u64(&j, ftx.sectors_already);
                jb_str(&j, ",\"restart_required\":"); jb_str(&j, ftx.restart_required ? "true" : "false");
            } else if (pkind == PB_KIND_CORE_UPDATE) {
                jb_str(&j, ",\"restart_required\":true,\"message\":\"已准备 v");
                jb_str(&j, vstr);
                jb_str(&j, "，请断电重启查看版本号\"");
            } else if (pkind == PB_KIND_WEBUI_UPDATE) {
                jb_str(&j, ",\"restart_required\":false,\"hot_reloaded\":true,\"message\":\"离线控制台已即时热更新，刷新页面即可生效\"");
            } else if (pkind == PB_KIND_MENU_UPDATE) {
                jb_str(&j, ",\"restart_required\":false,\"message\":\"菜单已准备，请在相机上重新选中 PowerBox\"");
            }
            jb_str(&j, "}");
            http_write_resp(&out, 200, "OK", "application/json", j.data, j.len);
        }
    } else if (pb_streq(method, "POST", 12) && pb_streq(path, "/api/order", 96)) {
        char aid[32]; u32 prio = 0;
        if (!json_get_str((const char *)body, blen, "app_id", aid, sizeof(aid)) ||
            !json_get_u32((const char *)body, blen, "priority", &prio) || prio > 999u) {
            http_json_err(&out, 400, "invalid_order", -22);
        } else {
            /* Check if user priority contradicts any hard dependency (dep must run before dependent) */
            const char *conflict_dep = 0;
            if (prio > 0u) {
                for (u32 i = 0; i < g_app_count; ++i) {
                    if (!g_apps[i].used) continue;
                    if (pb_streq(g_apps[i].man.app_id, aid, 32)) {
                        const struct pb_dep_desc *deps = app_deps(&g_apps[i]);
                        for (u32 d = 0; d < g_apps[i].man.dep_count; ++d) {
                            if (deps[d].kind == PB_DEP_REQUIRES || deps[d].kind == PB_DEP_AFTER) {
                                struct pb_config_entry *dce = pb_cfg_find(deps[d].target_app_id);
                                if (dce && dce->user_priority > 0u && prio < dce->user_priority) {
                                    conflict_dep = deps[d].target_app_id;
                                    break;
                                }
                            }
                        }
                    } else {
                        /* Reverse check: if another app depends on `aid`, `aid` cannot be ordered after it */
                        const struct pb_dep_desc *deps = app_deps(&g_apps[i]);
                        for (u32 d = 0; d < g_apps[i].man.dep_count; ++d) {
                            if ((deps[d].kind == PB_DEP_REQUIRES || deps[d].kind == PB_DEP_AFTER) &&
                                pb_streq(deps[d].target_app_id, aid, 32)) {
                                struct pb_config_entry *oce = pb_cfg_find(g_apps[i].man.app_id);
                                if (oce && oce->user_priority > 0u && prio > oce->user_priority) {
                                    conflict_dep = g_apps[i].man.app_id;
                                    break;
                                }
                            }
                        }
                    }
                    if (conflict_dep) break;
                }
            }
            if (conflict_dep) {
                jb_str(&j, "{\"ok\":false,\"error\":\"dependency_order_conflict\",\"dep_app_id\":");
                jb_qstr(&j, conflict_dep);
                jb_str(&j, ",\"reason\":\"此项与 ");
                jb_str(&j, conflict_dep);
                jb_str(&j, " 存在启动依赖关系，依赖项必须先就绪\"}");
                http_write_resp(&out, 409, "Conflict", "application/json", j.data, j.len);
            } else {
                struct pb_config_entry *ce = pb_cfg_find_or_add(aid, PB_MODE_AUTO);
                if (!ce) {
                    http_json_err(&out, 400, "config_full", -28);
                } else {
                    ce->user_priority = (u16)prio;
                    (void)pb_cfg_save();
                    jb_str(&j, "{\"ok\":true,\"app_id\":"); jb_qstr(&j, aid);
                    jb_str(&j, ",\"priority\":"); jb_u64(&j, prio);
                    jb_str(&j, ",\"effective\":\"next_boot\"}");
                    http_write_resp(&out, 200, "OK", "application/json", j.data, j.len);
                }
            }
        }
    } else if (pb_streq(method, "POST", 12) && pb_streq(path, "/api/schedule", 96)) {
        u64 ver = 0;
        long rc = pb_wireless_update_schedule(body, blen, &ver);
        if (rc != 0) http_json_err(&out, rc == -13 ? 403 : 400, "schedule_rejected", rc);
        else {
            jb_str(&j, "{\"ok\":true,\"schedule_version\":"); jb_u64(&j, ver); jb_str(&j, "}");
            http_write_resp(&out, 200, "OK", "application/json", j.data, j.len);
        }
    } else if (pb_streq(method, "GET", 12) && pb_streq(path, "/api/app/assets", 96)) {
        char aid[48];
        memset(aid, 0, sizeof(aid));
        if (!query_get_param(full_path, "app_id", aid, sizeof(aid)) || !pb_valid_app_id(aid)) {
            http_json_err(&out, 400, "missing_app_id", -22);
        } else {
            jb_str(&j, "{\"ok\":true,\"app_id\":"); jb_qstr(&j, aid);
            jb_str(&j, ",\"assets\":");
            if(pb_app_has_flag(aid,PB_PKG_FLAG_RESOURCE_OPS))jb_append_resources(&j,aid,PB_RESOURCE_LIST);
            else {jb_str(&j,"[");if(pb_app_has_flag(aid,PB_PKG_FLAG_HAS_LOOK_SLOTS))jb_append_look_assets(&j,aid);jb_str(&j,"]");}
            jb_str(&j, "}");
            http_write_resp(&out, 200, "OK", "application/json", j.data, j.len);
        }
    } else if (pb_streq(method, "GET", 12) && pb_streq(path, "/api/app/asset", 96)) {
        char aid[48]={0},value[16]={0},name[64]={0};u32 slot=0,valid=1;
        if(query_get_param(full_path,"slot",value,sizeof(value)))valid=pb_resource_slot(value,&slot);
        if(!query_get_param(full_path,"app_id",aid,sizeof(aid))||!pb_valid_app_id(aid)||!valid)http_json_err(&out,400,"invalid_resource_request",-22);
        else {query_get_param(full_path,"name",name,sizeof(name));http_read_resource(&out,aid,slot,name);}
    } else if (pb_streq(method, "POST", 12) && pb_streq(path, "/api/app/asset", 96)) {
        char aid[48], slot_s[16], raw_fn[128], dec_fn[64];
        memset(aid, 0, sizeof(aid)); memset(slot_s, 0, sizeof(slot_s));
        memset(raw_fn, 0, sizeof(raw_fn)); memset(dec_fn, 0, sizeof(dec_fn));
        u32 slot = 0, dur_ms = 0;
        if (!query_get_param(full_path, "app_id", aid, sizeof(aid))) {
            http_json_err(&out, 400, "missing_app_id", -22);
        } else {
            if (query_get_param(full_path, "slot", slot_s, sizeof(slot_s))) {
                if(!pb_resource_slot(slot_s,&slot)){http_json_err(&out,400,"invalid_resource_slot",-22);*resp_len=out.len;return 0;}
            }
            if (http_header_val(req, hlen, "x-pb-filename", raw_fn, sizeof(raw_fn)) ||
                query_get_param(full_path, "name", raw_fn, sizeof(raw_fn))) {
                pb_url_decode(raw_fn, dec_fn, sizeof(dec_fn));
            }
            long rc = pb_asset_write(aid, slot, dec_fn, body, blen, &dur_ms);
            if (rc != 0) http_json_err(&out, 400, "asset_rejected", rc);
            else {
                jb_str(&j, "{\"ok\":true,\"app_id\":"); jb_qstr(&j, aid);
                jb_str(&j, ",\"slot\":"); jb_u64(&j, slot);
                jb_str(&j, ",\"duration_ms\":"); jb_u64(&j, dur_ms);
                jb_str(&j, ",\"bytes\":"); jb_u64(&j, blen); jb_str(&j, "}");
                http_write_resp(&out, 200, "OK", "application/json", j.data, j.len);
            }
        }
    } else if (pb_streq(method, "POST", 12) && pb_streq(path, "/api/app/asset/delete", 96)) {
        char aid[48], name[64];
        u32 slot = 0;
        memset(name, 0, sizeof(name));
        (void)json_get_u32((const char *)body, blen, "slot", &slot);
        (void)json_get_str((const char *)body, blen, "name", name, sizeof(name));
        if (!json_get_str((const char *)body, blen, "app_id", aid, sizeof(aid))) {
            http_json_err(&out, 400, "missing_app_id", -22);
        } else {
            long rc = pb_asset_delete(aid, slot, name);
            if (rc != 0 && rc != -2) http_json_err(&out, 400, "asset_delete_failed", rc);
            else { jb_str(&j, "{\"ok\":true}"); http_write_resp(&out, 200, "OK", "application/json", j.data, j.len); }
        }
    } else if (pb_streq(method, "POST", 12) && pb_streq(path, "/api/app/start", 96)) {
        char aid[32];
        if (!json_get_str((const char *)body, blen, "app_id", aid, sizeof(aid))) {
            http_json_err(&out, 400, "missing_app_id", -22);
        } else {
            struct pb_manual_request mreq;
            memset(&mreq, 0, sizeof(mreq));
            mreq.magic = 0x314e414d42500000ULL; mreq.op = 1u;
            pb_strcopy(mreq.app_id, aid, 32);
            long rc = pb_core_manual_op(&mreq);
            if (rc == -11) http_json_err(&out, 409, "restart_required", rc);
            else if (rc != 0) http_json_err(&out, 400, "start_failed", rc);
            else { jb_str(&j, "{\"ok\":true}"); http_write_resp(&out, 200, "OK", "application/json", j.data, j.len); }
        }
    } else if (pb_streq(method, "POST", 12) && pb_streq(path, "/api/app/stop", 96)) {
        char aid[32];
        if (!json_get_str((const char *)body, blen, "app_id", aid, sizeof(aid))) {
            http_json_err(&out, 400, "missing_app_id", -22);
        } else {
            struct pb_manual_request mreq;
            memset(&mreq, 0, sizeof(mreq));
            mreq.magic = 0x314e414d42500000ULL; mreq.op = 2u;
            pb_strcopy(mreq.app_id, aid, 32);
            long rc = pb_core_manual_op(&mreq);
            if (rc != 0) http_json_err(&out, 400, rc == PB_ERR_NOTSUP ? "hot_stop_unsupported" : "stop_failed", rc);
            else { jb_str(&j, "{\"ok\":true}"); http_write_resp(&out, 200, "OK", "application/json", j.data, j.len); }
        }
    } else if (pb_streq(method, "POST", 12) && pb_streq(path, "/api/app/mode", 96)) {
        char aid[32]; u32 mode = 0;
        if (!json_get_str((const char *)body, blen, "app_id", aid, sizeof(aid)) ||
            !json_get_u32((const char *)body, blen, "mode", &mode) || mode > 2u) {
            http_json_err(&out, 400, "invalid_mode", -22);
        } else {
            struct pb_manual_request mreq;
            memset(&mreq, 0, sizeof(mreq));
            mreq.magic = 0x314e414d42500000ULL; mreq.op = 3u; mreq.mode_arg = mode;
            pb_strcopy(mreq.app_id, aid, 32);
            long rc = pb_core_manual_op(&mreq);
            if (rc != 0) http_json_err(&out, 400, "mode_failed", rc);
            else { jb_str(&j, "{\"ok\":true}"); http_write_resp(&out, 200, "OK", "application/json", j.data, j.len); }
        }
    } else if (pb_streq(method, "POST", 12) && pb_streq(path, "/api/app/uninstall", 96)) {
        char aid[32];
        u32 dry_run = 0, inject_fail_at = 0;
        (void)json_get_u32((const char *)body, blen, "dry_run", &dry_run);
        if (g_cfg.flags & PB_CFG_DEV_MODE) {
            (void)json_get_u32((const char *)body, blen, "inject_fail_at", &inject_fail_at);
        }
        if (!json_get_str((const char *)body, blen, "app_id", aid, sizeof(aid))) {
            http_json_err(&out, 400, "missing_app_id", -22);
        } else {
            int has_ftx = 0;
            struct pb_flash_tx_result ftx;
            long rc = pb_wireless_uninstall_app_ext(aid, dry_run ? 1 : 0, inject_fail_at, &has_ftx, &ftx);
            if (rc != 0) {
                if (has_ftx) {
                    jb_str(&j, "{\"ok\":false,\"error\":\"flash_tx_uninstall_failed\",\"code\":"); jb_i64(&j, rc);
                    jb_str(&j, ",\"flash_sectors_checked\":"); jb_u64(&j, ftx.sectors_checked);
                    jb_str(&j, ",\"rollback_attempted\":"); jb_u64(&j, ftx.rollback_attempted);
                    jb_str(&j, ",\"rollback_verified\":"); jb_u64(&j, ftx.rollback_verified);
                    jb_str(&j, ",\"failed_sector\":"); jb_u64(&j, ftx.failed_sector);
                    jb_str(&j, "}");
                    http_write_resp(&out, 409, "Conflict", "application/json", j.data, j.len);
                } else {
                    http_json_err(&out, rc == -16 ? 409 : 400, rc == -16 ? "dependency_in_use" : "uninstall_failed", rc);
                }
            } else {
                jb_str(&j, "{\"ok\":true,\"dry_run\":"); jb_u64(&j, dry_run ? 1u : 0u);
                if (has_ftx) {
                    jb_str(&j, ",\"flash_tx\":true,\"flash_sectors_checked\":"); jb_u64(&j, ftx.sectors_checked);
                    jb_str(&j, ",\"flash_sectors_to_restore\":"); jb_u64(&j, ftx.sectors_to_write);
                    jb_str(&j, ",\"flash_sectors_restored\":"); jb_u64(&j, ftx.sectors_written);
                    jb_str(&j, ",\"flash_sectors_already\":"); jb_u64(&j, ftx.sectors_already);
                    jb_str(&j, ",\"restart_required\":"); jb_str(&j, ftx.restart_required ? "true" : "false");
                }
                jb_str(&j, "}");
                http_write_resp(&out, 200, "OK", "application/json", j.data, j.len);
            }
        }
    } else if (pb_streq(method, "POST", 12) && pb_streq(path, "/api/system/reboot", 96)) {
        u32 reason = 0u;
        long rrc = pb_cold_reboot_schedule(pb_now_ns(), 200000000ULL, &reason);
        if (rrc != 0) {
            jb_str(&j, "{\"ok\":false,\"error\":\"reboot_blocked\",\"code\":"); jb_i64(&j, rrc);
            jb_str(&j, ",\"reason\":"); jb_u64(&j, reason); jb_str(&j, "}");
            http_write_resp(&out, 409, "Conflict", "application/json", j.data, j.len);
        } else {
            jb_str(&j, "{\"ok\":true,\"rebooting\":true,\"boot_gen\":");
            jb_u64(&j, g_req.boot_generation); jb_str(&j, "}");
            http_write_resp(&out, 200, "OK", "application/json", j.data, j.len);
        }
    } else if (pb_streq(method, "POST", 12) && pb_streq(path, "/api/config", 96)) {
        u32 v = 0;
        char new_pin[16], new_url[128], wifi_auto[16];
        const char *config = (const char *)body;
        int pin_supplied = json_get_str(config, blen, "pin", new_pin, sizeof(new_pin));
        u32 wifi_flags = 0;
        int auto_supplied = http_find_substr(config, blen, "\"wifi_auto_mode\"") != 0;
        if (auto_supplied) {
            if (!json_get_str(config, blen, "wifi_auto_mode", wifi_auto, sizeof(wifi_auto)) ||
                (!pb_streq(wifi_auto, "off", 16) && !pb_streq(wifi_auto, "always", 16) &&
                 !pb_streq(wifi_auto, "idle_10m", 16))) {
                http_json_err(&out, 400, "invalid_wifi_auto_mode", -22);
                *resp_len = out.len;
                return 0;
            }
            wifi_flags = PB_CFG_WIFI_AUTO_EXPLICIT;
            if (!pb_streq(wifi_auto, "off", 16)) wifi_flags |= PB_CFG_WIFI_ON_BOOT;
            if (pb_streq(wifi_auto, "always", 16)) wifi_flags |= PB_CFG_WIFI_NO_IDLE;
        }
        if (pin_supplied && !pb_valid_pin4(new_pin)) {
            http_json_err(&out, 400, "invalid_pin_format", -22);
            *resp_len = out.len;
            return 0;
        }
#ifdef PB_MENU_UPDATES
        if (pb_connection_config_begin() != 0) {
            http_json_err(&out, 409, "config_busy", -16);
            *resp_len = out.len;
            return 0;
        }
#endif
        if (json_get_u32((const char *)body, blen, "dev_mode", &v)) {
            pb_connection_config_end();
            http_json_err(&out,403,"developer_mode_on_camera",-13);
            *resp_len = out.len;
            return 0;
        }
        struct pb_config_file previous = g_cfg;
        if (pin_supplied) pb_strcopy(g_cfg.fixed_pin, new_pin, sizeof(g_cfg.fixed_pin));
        if (json_get_str(config, blen, "remote_ui_base", new_url, sizeof(new_url))) {
            pb_strcopy(g_cfg.remote_ui_base, new_url, sizeof(g_cfg.remote_ui_base));
        }

        if (json_get_u32((const char *)body, blen, "safe_next_boot", &v)) {
            if (v) g_cfg.flags |= PB_CFG_SAFE_NEXT_BOOT; else g_cfg.flags &= ~PB_CFG_SAFE_NEXT_BOOT;
        }
        if (auto_supplied) {
            g_cfg.flags &= ~(PB_CFG_WIFI_ON_BOOT | PB_CFG_WIFI_AUTO_EXPLICIT | PB_CFG_WIFI_NO_IDLE);
            g_cfg.flags |= wifi_flags;
        } else if (json_get_u32(config, blen, "wifi_on_boot", &v)) {
            if (v) g_cfg.flags |= PB_CFG_WIFI_ON_BOOT;
            else g_cfg.flags &= ~(PB_CFG_WIFI_ON_BOOT | PB_CFG_WIFI_NO_IDLE);
        }
#ifdef PB_MENU_UPDATES
        long cfg_rc = pb_connection_config_commit(&previous, pin_supplied);
#else
        long cfg_rc = pb_cfg_save();
#endif
        if (cfg_rc != 0) {
#ifndef PB_MENU_UPDATES
            g_cfg = previous;
#endif
            http_json_err(&out, 500, "config_save_failed", cfg_rc);
            *resp_len = out.len;
            return 0;
        }
#ifndef PB_MENU_UPDATES
        g_log.config_flags = g_cfg.flags;
        if (pin_supplied) {
            pb_strcopy(g_wifi.pin, g_cfg.fixed_pin, sizeof(g_wifi.pin));
            pb_write_wifi_session_file();
        }
#endif
        jb_str(&j, "{\"ok\":true,\"dev_mode\":"); jb_u64(&j, (g_cfg.flags & PB_CFG_DEV_MODE) ? 1u : 0u);
        jb_str(&j, ",\"wifi_on_boot\":"); jb_u64(&j, (g_cfg.flags & PB_CFG_WIFI_ON_BOOT) ? 1u : 0u);
        jb_str(&j, ",\"wifi_auto_mode\":"); jb_qstr(&j, pb_wifi_auto_mode());
        jb_str(&j, ",\"safe_next_boot\":"); jb_u64(&j, (g_cfg.flags & PB_CFG_SAFE_NEXT_BOOT) ? 1u : 0u);
        jb_str(&j, "}");
        http_write_resp(&out, 200, "OK", "application/json", j.data, j.len);
    } else if (pb_streq(method, "POST", 12) && pb_streq(path, "/api/system/factory-uninstall", 96)) {
        char pin_in[16], confirm_in[32];
        u32 keep_assets = 0, dry_run = 0, inject_fail = 0;
        memset(pin_in, 0, sizeof(pin_in));
        memset(confirm_in, 0, sizeof(confirm_in));
        (void)json_get_u32((const char *)body, blen, "keep_assets", &keep_assets);
        (void)json_get_u32((const char *)body, blen, "dry_run", &dry_run);
        if (g_cfg.flags & PB_CFG_DEV_MODE) {
            (void)json_get_u32((const char *)body, blen, "inject_fail_stage", &inject_fail);
        }
        if (!json_get_str((const char *)body, blen, "pin", pin_in, sizeof(pin_in)) ||
            !pb_streq(pin_in, g_wifi.pin, 8)) {
            http_json_err(&out, 403, "invalid_pin", -13);
        } else if (!dry_run && (!json_get_str((const char *)body, blen, "confirm", confirm_in, sizeof(confirm_in)) ||
                                !pb_streq(confirm_in, "UNINSTALL_POWERBOX", 32))) {
            http_json_err(&out, 400, "confirm_required", -22);
        } else {
            struct pb_factory_result fres;
            long rc = pb_factory_uninstall_ext(dry_run ? 1 : 0, keep_assets ? 1 : 0, inject_fail, &fres);
            if (rc != 0) {
                jb_str(&j, "{\"ok\":false,\"error\":\"factory_uninstall_failed\",\"code\":");
                jb_i64(&j, rc);
                jb_str(&j, ",\"block_access_ok\":"); jb_u64(&j, fres.block_access_ok);
                jb_str(&j, ",\"sectors_checked\":"); jb_u64(&j, fres.sectors_checked);
                jb_str(&j, ",\"sectors_restored\":"); jb_u64(&j, fres.sectors_restored);
                jb_str(&j, ",\"apps_removed\":"); jb_u64(&j, fres.apps_removed);
                jb_str(&j, ",\"remaining_files\":"); jb_u64(&j, fres.remaining_files);
                jb_str(&j, ",\"stock_boot_restored\":"); jb_u64(&j, fres.stock_boot_restored);
                jb_str(&j, ",\"rollback_attempted\":"); jb_u64(&j, fres.rollback_attempted);
                jb_str(&j, ",\"rollback_verified\":"); jb_u64(&j, fres.rollback_verified);
                jb_str(&j, ",\"failed_stage\":"); jb_u64(&j, fres.failed_stage);
                jb_str(&j, ",\"failed_sector\":"); jb_u64(&j, fres.failed_sector);
                jb_str(&j, "}");
                http_write_resp(&out, rc == -13 ? 403 : 409, rc == -13 ? "Forbidden" : "Conflict",
                                "application/json", j.data, j.len);
            } else {
                jb_str(&j, "{\"ok\":true,\"dry_run\":"); jb_u64(&j, dry_run ? 1u : 0u);
                jb_str(&j, ",\"block_access_ok\":"); jb_u64(&j, fres.block_access_ok);
                jb_str(&j, ",\"sectors_checked\":"); jb_u64(&j, fres.sectors_checked);
                jb_str(&j, ",\"sectors_restored\":"); jb_u64(&j, fres.sectors_restored);
                jb_str(&j, ",\"sectors_already_stock\":"); jb_u64(&j, fres.sectors_already_stock);
                jb_str(&j, ",\"feature_sectors_restored\":"); jb_u64(&j, fres.feature_sectors_restored);
                jb_str(&j, ",\"apps_removed\":"); jb_u64(&j, fres.apps_removed);
                jb_str(&j, ",\"files_removed\":"); jb_u64(&j, fres.files_removed);
                jb_str(&j, ",\"remaining_files\":"); jb_u64(&j, fres.remaining_files);
                jb_str(&j, ",\"stock_boot_restored\":"); jb_u64(&j, fres.stock_boot_restored);
                jb_str(&j, ",\"restart_required\":"); jb_str(&j, dry_run ? "false" : "true");
                jb_str(&j, "}");
                http_write_resp(&out, 200, "OK", "application/json", j.data, j.len);
            }
        }
    } else if (pb_streq(method, "GET", 12) && pb_streq(path, "/api/dev/services", 96)) {
        if (!(g_cfg.flags & PB_CFG_DEV_MODE)) {
            http_json_err(&out, 403, "dev_mode_required", -13);
        } else {
            jb_str(&j, "{\"ok\":true,\"app_bias\":\"0x");
            u8 bias_be[8];
            for (u32 k = 0; k < 8u; ++k) bias_be[k] = (u8)(g_req.app_bias >> (56u - k * 8u));
            jb_hex_bytes(&j, bias_be, 8u);
            jb_str(&j, "\",\"boot_gen\":"); jb_u64(&j, g_req.boot_generation);
            jb_str(&j, ",\"pid\":"); jb_u64(&j, (u64)pb_sc(SYS_GETPID, 0, 0, 0, 0, 0, 0));
            jb_str(&j, ",\"services\":[");
            u32 first = 1;
            for (u32 i = 0; i < PB_MAX_SERVICES; ++i) {
                if (!g_services[i].used) continue;
                if (!first) jb_raw(&j, ",", 1);
                first = 0;
                jb_str(&j, "{\"name\":"); jb_qstr(&j, g_services[i].name);
                jb_str(&j, ",\"version\":"); jb_u64(&j, g_services[i].version);
                jb_str(&j, "}");
            }
            jb_str(&j, "]}");
            http_write_resp(&out, 200, "OK", "application/json", j.data, j.len);
        }
    } else if (pb_streq(method, "POST", 12) && pb_streq(path, "/api/dev/mem_read", 96)) {
        if (!(g_cfg.flags & PB_CFG_DEV_MODE)) {
            http_json_err(&out, 403, "dev_mode_required", -13);
        } else {
            char rva_s[32]; u64 target = 0; u32 rlen = 0;
            int has_rva = json_get_str((const char *)body, blen, "rva", rva_s, sizeof(rva_s)) && pb_parse_hex_u64(rva_s, &target);
            if (!has_rva || (!json_get_u32((const char *)body, blen, "length", &rlen) && !json_get_u32((const char *)body, blen, "len", &rlen)) || !rlen || rlen > 256u) {
                http_json_err(&out, 400, "invalid_mem_read", -22);
            } else {
                u8 mem[256];
                long rc = pb_mem_read_safe(g_req.app_bias + target, mem, rlen);
                if (rc != 0) http_json_err(&out, 400, "mem_unmapped", rc);
                else {
                    jb_str(&j, "{\"ok\":true,\"rva\":"); jb_qstr(&j, rva_s);
                    jb_str(&j, ",\"length\":"); jb_u64(&j, rlen);
                    jb_str(&j, ",\"hex\":\""); jb_hex_bytes(&j, mem, rlen); jb_str(&j, "\"}");
                    http_write_resp(&out, 200, "OK", "application/json", j.data, j.len);
                }
            }
        }
    } else {
        http_json_err(&out, 404, "not_found", -2);
    }

    *resp_len = out.len;
    return 0;
}

static long pb_wireless_poll_once(u32 timeout_ms) {
    if (!g_wifi.active || g_wifi.listen_fd < 0) return -19;
    u64 now = pb_now_ns();
    if (!(g_cfg.flags & PB_CFG_WIFI_NO_IDLE) && now > g_wifi.last_activity_ns &&
        (now - g_wifi.last_activity_ns) >= PB_HTTP_IDLE_NS) {
        pb_wireless_stop();
        return -110;
    }
    struct pb_pollfd pfd = { (int)g_wifi.listen_fd, 1, 0 };
    u64 ts[2] = { timeout_ms / 1000u, (u64)(timeout_ms % 1000u) * 1000000ULL };
    long prc = pb_sc(SYS_PPOLL, (long)&pfd, 1, (long)ts, 0, 0, 0);
    if (prc <= 0 || !(pfd.revents & 1)) return 0;

    long cfd = pb_sc(SYS_ACCEPT4, g_wifi.listen_fd, 0, 0, O_CLOEXEC, 0, 0);
    if (cfd < 0) return cfd;

    /* Quickly drop speculative empty browser preconnections (300ms) instead of
     * stalling the single worker, then allow generous timeouts for 2.4G jitter. */
    struct pb_pollfd cpfd = { (int)cfd, 1, 0 };
    u64 cts[2] = { 0u, 300000000ULL };
    long cprc = pb_sc(SYS_PPOLL, (long)&cpfd, 1, (long)cts, 0, 0, 0);
    if (cprc <= 0 || !(cpfd.revents & 1)) {
        pb_sc(SYS_CLOSE, cfd, 0, 0, 0, 0, 0);
        return 0;
    }
    const u64 receive_timeout[2] = {4u, 0u};
    const u64 send_timeout[2] = {8u, 0u};
    if (pb_sc(SYS_SETSOCKOPT, cfd, SOL_SOCKET, 20 /* SO_RCVTIMEO */,
              (long)receive_timeout, sizeof(receive_timeout), 0) != 0 ||
        pb_sc(SYS_SETSOCKOPT, cfd, SOL_SOCKET, 21 /* SO_SNDTIMEO */,
              (long)send_timeout, sizeof(send_timeout), 0) != 0) {
        pb_sc(SYS_CLOSE, cfd, 0, 0, 0, 0, 0);
        return -5;
    }

    u64 io_cap = PB_HTTP_MAX_BODY + 8192u;
    u64 out_cap = 65536u;
    long rmap = pb_sc(SYS_MMAP, 0, (long)io_cap, 3, 0x22, -1, 0);
    long wmap = pb_sc(SYS_MMAP, 0, (long)out_cap, 3, 0x22, -1, 0);
    if ((u64)rmap < (u64)-4095LL && (u64)wmap < (u64)-4095LL) {
        u8 *rbuf = (u8 *)rmap;
        u64 got = 0, expect_total = 0;
        int hdr_done = 0;
        while (got < io_cap) {
            long n = pb_sc(SYS_READ, cfd, (long)(rbuf + got), (long)(io_cap - got), 0, 0, 0);
            if (n == -4) continue;
            if (n <= 0) break;
            got += (u64)n;
            if (!hdr_done) {
                const char *sep = http_find_substr((const char *)rbuf, got, "\r\n\r\n");
                if (sep) {
                    hdr_done = 1;
                    u64 hbytes = (u64)(sep - (const char *)rbuf) + 4u;
                    char cl[24];
                    u64 clen = 0;
                    if (http_header_val((const char *)rbuf, hbytes, "content-length", cl, sizeof(cl))) {
                        for (u32 k = 0; cl[k] >= '0' && cl[k] <= '9'; ++k) clen = clen * 10u + (u64)(cl[k] - '0');
                    }
                    expect_total = hbytes + clen;
                    if (expect_total > io_cap) break;
                    if (clen) {
                        const u64 body_timeout[2] = {15u, 0u};
                        if (pb_sc(SYS_SETSOCKOPT, cfd, SOL_SOCKET, 20,
                                  (long)body_timeout, sizeof(body_timeout), 0) != 0) break;
                    }
                }
            }
            if (hdr_done && got >= expect_total) break;
        }
        u64 rlen = 0;
        if (hdr_done && got == expect_total && expect_total <= io_cap)
            pb_http_handle_buffer(rbuf, got, (u8 *)wmap, out_cap, &rlen);
        u64 sent = 0;
        while (sent < rlen) {
            long w = pb_sc(206 /* sendto */, cfd, wmap + (long)sent, (long)(rlen - sent),
                           0x4000 /* MSG_NOSIGNAL */, 0, 0);
            if (w == -4) continue;
            if (w <= 0) break;
            sent += (u64)w;
        }
    }
    if ((u64)rmap < (u64)-4095LL) pb_sc(SYS_MUNMAP, rmap, (long)io_cap, 0, 0, 0, 0);
    if ((u64)wmap < (u64)-4095LL) pb_sc(SYS_MUNMAP, wmap, (long)out_cap, 0, 0, 0, 0);
    pb_sc(SYS_CLOSE, cfd, 0, 0, 0, 0, 0);
    return 1;
}

#endif /* PB_HTTPD_H */
