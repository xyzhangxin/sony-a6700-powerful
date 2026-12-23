/* PowerBox Always-On Wi-Fi Stability & Auto-Reconnect Guard (PB Core 1.0.16+).
 *
 * Activates ONLY when the user selects Wi-Fi "Always On" (PB_CFG_WIFI_NO_IDLE).
 * When "10m idle" or "Off" is selected, performs zero keepalive probes, zero
 * driver ioctls, and zero reconnect calls (zero battery impact).
 *
 * Active behavior (ILCE-6700 2.00):
 *  1. Tracks wlan0 IPv4 and IFF_UP|IFF_RUNNING changes continuously and updates
 *     g_wifi.wlan_ip / wifi_session.txt whenever IP changes.
 *  2. While online: disables Broadcom 802.11 Power Save (WLC_SET_PM=86 -> 0 via
 *     SIOCDEVPRIVATE) and sends a 1-byte non-blocking UDP keepalive to the
 *     wlan0 default gateway (parsed from /proc/net/route) every 20s.
 *  3. When wlan0 drops for >=10s (after first online or >=30s post-boot):
 *     verifies all 6 guards (A6700 2.00 code guard at 0x2db0230, sequence
 *     engine ready, Airplane Mode OFF, Wi-Fi Connect ON, not recording movie,
 *     and still in "Always On" mode), then invokes Sony's thread-safe async
 *     model::model_api::wifi_connect_to_ap() with bounded backoff (15..120s). */
#ifndef PB_WIFI_GUARD_H
#define PB_WIFI_GUARD_H

#define PB_SIOCGIFFLAGS             0x8913UL
#define PB_SIOCDEVPRIVATE           0x89F0UL
#define PB_WLC_SET_PM               86u
#define PB_IFF_UP_RUNNING           0x41u /* IFF_UP (0x1) | IFF_RUNNING (0x40) */

#define PB_WIFI_CONNECT_WRAP_RVA    0x02db0230ULL
#define PB_WIFI_MODEL_SINGLETON_RVA 0x08d22f58ULL
#define PB_WIFI_SEQ_READY_RVA       0x08d22a18ULL
#define PB_WIFI_AIRPLANE_MODE_RVA   0x08d3895cULL /* 0=ON, 1=OFF */
#define PB_WIFI_CONNECT_SET_RVA     0x08d38838ULL /* 0=ON, 1=OFF */
#define PB_WIFI_MOVIE_REC_RVA       0x08d271d8ULL /* 0=idle */
#ifdef PB_WIFI_DIRECT_COMPAT
#define PB_WIFI_DIRECT_STATUS_RVA   0x08d33d58ULL /* 0=RUNNING, 1=NOT_RUNNING */
#define PB_WIFI_AP_MODE_STATUS_RVA  0x08d35e34ULL /* 0=INVALID, 1=NON_ACTIVE, 2=ACTIVE */
#define PB_WIFI_SMARTPHONE_CONN_RVA 0x08d8bb84ULL /* 0=NONE, 1=ONE_TIME, 2=WITH_BT */
#define PB_WIFI_IS_LAUNCHING_RVA    0x08d8e03cULL /* 0=FALSE, 1=TRUE */
#define PB_WIFI_DIRECT_GO_IP        0x017aa8c0u   /* 192.168.122.1 (LE net order) */
#endif

#define PB_WIFI_NS_SEC              1000000000ULL
#define PB_WIFI_BOOT_GRACE_NS       (30ULL * PB_WIFI_NS_SEC)
#define PB_WIFI_DROP_DEBOUNCE_NS    (10ULL * PB_WIFI_NS_SEC)
#define PB_WIFI_KEEPALIVE_NS        (20ULL * PB_WIFI_NS_SEC)
#define PB_WIFI_PM_REFRESH_NS       (60ULL * PB_WIFI_NS_SEC)

struct pb_wl_ioctl {
    u32 cmd;
    u32 pad0;
    void *buf;
    u32 len;
    u8  set;
    u8  pad1[3];
    u32 used;
    u32 needed;
};
_Static_assert(sizeof(struct pb_wl_ioctl) == 32, "wl_ioctl_t 64-bit ABI");

struct pb_ifreq_raw {
    char ifr_name[16];
    union {
        u16 flags;
        void *data;
        u8 pad[24];
    } u;
};
_Static_assert(sizeof(struct pb_ifreq_raw) == 40, "ifreq 64-bit ABI");

struct pb_wifi_guard_state {
    u64 started_ns;
    u64 next_poll_ns;
    u64 next_keepalive_ns;
    u64 next_pm_ns;
    u64 disconnected_since_ns;
    u64 next_reconnect_ns;
    u32 last_ip;
    u32 ever_online;
    u32 outage_attempts;
    u32 keepalive_probes;
    u32 reconnect_attempts;
    u32 reconnect_recoveries;
    u32 last_skip_reason;
    int last_pm_rc;
#ifdef PB_WIFI_DIRECT_COMPAT
    u32 direct_active;
#endif
};

static struct pb_wifi_guard_state g_wifi_guard;

static int pb_wifi_always_on(void) {
    return (g_cfg.flags & PB_CFG_WIFI_NO_IDLE) != 0u;
}

static long pb_wlan_ifflags(u16 *flags_out) {
    long fd = pb_sc(SYS_SOCKET, AF_INET, SOCK_DGRAM | 0x80000 /* SOCK_CLOEXEC */, 0, 0, 0, 0);
    if (fd < 0) return fd;
    struct pb_ifreq_raw ifr;
    memset(&ifr, 0, sizeof(ifr));
    pb_strcopy(ifr.ifr_name, "wlan0", 16);
    long rc = pb_sc(SYS_IOCTL, fd, (long)PB_SIOCGIFFLAGS, (long)&ifr, 0, 0, 0);
    pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
    if (rc == 0 && flags_out) *flags_out = ifr.u.flags;
    return rc;
}

#ifdef PB_WIFI_DIRECT_COMPAT
static u32 pb_if_ipv4(const char *ifname) {
    long fd = pb_sc(SYS_SOCKET, AF_INET, SOCK_DGRAM | 0x80000 /* SOCK_CLOEXEC */, 0, 0, 0, 0);
    if (fd < 0) return 0;
    struct pb_ifreq ifr;
    memset(&ifr, 0, sizeof(ifr));
    pb_strcopy(ifr.ifr_name, ifname, 16);
    long rc = pb_sc(SYS_IOCTL, fd, (long)SIOCGIFADDR, (long)&ifr, 0, 0, 0);
    pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
    return rc == 0 ? ifr.ifr_addr.sin_addr : 0;
}

static long pb_if_flags(const char *ifname, u16 *flags_out) {
    long fd = pb_sc(SYS_SOCKET, AF_INET, SOCK_DGRAM | 0x80000 /* SOCK_CLOEXEC */, 0, 0, 0, 0);
    if (fd < 0) return fd;
    struct pb_ifreq_raw ifr;
    memset(&ifr, 0, sizeof(ifr));
    pb_strcopy(ifr.ifr_name, ifname, 16);
    long rc = pb_sc(SYS_IOCTL, fd, (long)PB_SIOCGIFFLAGS, (long)&ifr, 0, 0, 0);
    pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
    if (rc == 0 && flags_out) *flags_out = ifr.u.flags;
    return rc;
}

static void pb_format_ipv4(u32 ip, char *out, u32 cap) {
    struct pb_buf b;
    jb_init(&b, out, cap);
    jb_u64(&b, ip & 0xffu); jb_raw(&b, ".", 1);
    jb_u64(&b, (ip >> 8) & 0xffu); jb_raw(&b, ".", 1);
    jb_u64(&b, (ip >> 16) & 0xffu); jb_raw(&b, ".", 1);
    jb_u64(&b, (ip >> 24) & 0xffu);
}

static int pb_file_nonempty(const char *path) {
    long fd = pb_sc(SYS_OPENAT, AT_FDCWD, (long)path, O_RDONLY | O_CLOEXEC, 0, 0, 0);
    if (fd < 0) return 0;
    char ch = 0;
    long n = pb_sc(SYS_READ, fd, (long)&ch, 1, 0, 0, 0);
    pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
    return n > 0;
}

/* Scan /proc/net/dev for active P2P/SoftAP interfaces (p2p0, p2p-wlan0-0, etc.).
 * Ignore inactive p2p-dev-* management pseudo-devices unless they hold a LAN IP. */
static int pb_p2p_iface_active(u32 *p2p_ip_out) {
    if (p2p_ip_out) *p2p_ip_out = 0;
    long fd = pb_sc(SYS_OPENAT, AT_FDCWD, (long)"/proc/net/dev", O_RDONLY | O_CLOEXEC, 0, 0, 0);
    if (fd < 0) return 0;
    char buf[2048];
    u64 got = 0;
    while (got + 1u < sizeof(buf)) {
        long n = pb_sc(SYS_READ, fd, (long)(buf + got), (long)(sizeof(buf) - 1u - got), 0, 0, 0);
        if (n == -4) continue;
        if (n <= 0) break;
        got += (u64)n;
    }
    pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
    buf[got] = 0;

    u64 i = 0;
    /* Skip 2 header lines */
    for (u32 h = 0; h < 2u && i < got; ++h) {
        while (i < got && buf[i] != '\n') ++i;
        if (i < got) ++i;
    }
    while (i < got) {
        u64 ls = i;
        while (i < got && buf[i] != '\n') ++i;
        u64 le = i;
        if (i < got) ++i;
        while (ls < le && (buf[ls] == ' ' || buf[ls] == '\t')) ++ls;
        u64 colon = ls;
        while (colon < le && buf[colon] != ':') ++colon;
        if (colon >= le || colon <= ls) continue;
        u64 nlen = colon - ls;
        if (nlen < 4u || nlen >= 16u) continue;
        if (buf[ls] != 'p' || buf[ls + 1] != '2' || buf[ls + 2] != 'p') continue;
        char ifname[16];
        for (u64 k = 0; k < nlen; ++k) ifname[k] = buf[ls + k];
        ifname[nlen] = 0;

        u32 ip = pb_if_ipv4(ifname);
        if (ip != 0u && pb_lan_private_ip(ip)) {
            if (p2p_ip_out) *p2p_ip_out = ip;
            return 1;
        }
        int is_mgmt = (nlen >= 8u &&
                       ifname[3] == '-' && ifname[4] == 'd' &&
                       ifname[5] == 'e' && ifname[6] == 'v' && ifname[7] == '-');
        if (!is_mgmt) {
            u16 fl = 0;
            if (pb_if_flags(ifname, &fl) == 0 && (fl & PB_IFF_UP_RUNNING) == PB_IFF_UP_RUNNING) {
                return 1;
            }
        }
    }
    return 0;
}
#endif

static long pb_wlan_set_pm_off(void) {
    long fd = pb_sc(SYS_SOCKET, AF_INET, SOCK_DGRAM | 0x80000 /* SOCK_CLOEXEC */, 0, 0, 0, 0);
    if (fd < 0) return fd;
    u32 pm = 0u;
    struct pb_wl_ioctl ioc;
    memset(&ioc, 0, sizeof(ioc));
    ioc.cmd = PB_WLC_SET_PM;
    ioc.buf = &pm;
    ioc.len = 4u;
    ioc.set = 1u;
    struct pb_ifreq_raw ifr;
    memset(&ifr, 0, sizeof(ifr));
    pb_strcopy(ifr.ifr_name, "wlan0", 16);
    ifr.u.data = &ioc;
    long rc = pb_sc(SYS_IOCTL, fd, (long)PB_SIOCDEVPRIVATE, (long)&ifr, 0, 0, 0);
    pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
    return rc;
}

static int pb_hex_digit(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

static int pb_parse_hex_u32_exact(const char *s, u32 *out) {
    u32 v = 0;
    for (u32 i = 0; i < 8u; ++i) {
        int d = pb_hex_digit(s[i]);
        if (d < 0) return 0;
        v = (v << 4) | (u32)d;
    }
    *out = v;
    return 1;
}

/* Parse default IPv4 gateway for wlan0 from /proc/net/route. Returns 0 if absent. */
static u32 pb_wlan_default_gateway(void) {
    long fd = pb_sc(SYS_OPENAT, AT_FDCWD, (long)"/proc/net/route", O_RDONLY | O_CLOEXEC, 0, 0, 0);
    if (fd < 0) return 0;
    char buf[2048];
    u64 got = 0;
    while (got + 1u < sizeof(buf)) {
        long n = pb_sc(SYS_READ, fd, (long)(buf + got), (long)(sizeof(buf) - 1u - got), 0, 0, 0);
        if (n == -4) continue;
        if (n <= 0) break;
        got += (u64)n;
    }
    pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
    buf[got] = 0;

    u64 i = 0;
    /* Skip header line */
    while (i < got && buf[i] != '\n') ++i;
    if (i < got) ++i;
    while (i < got) {
        u64 ls = i;
        while (i < got && buf[i] != '\n') ++i;
        u64 le = i;
        if (i < got) ++i;
        /* Match "wlan0\t00000000\t<8HEX>" */
        if (le - ls < 24u) continue;
        if (buf[ls] != 'w' || buf[ls + 1] != 'l' || buf[ls + 2] != 'a' ||
            buf[ls + 3] != 'n' || buf[ls + 4] != '0' || buf[ls + 5] != '\t')
            continue;
        u32 dst = 1u, gw = 0u;
        if (!pb_parse_hex_u32_exact(buf + ls + 6u, &dst) || dst != 0u) continue;
        if (buf[ls + 14u] != '\t') continue;
        if (!pb_parse_hex_u32_exact(buf + ls + 15u, &gw) || !gw) continue;
        return gw;
    }
    return 0;
}

static void pb_wlan_send_keepalive(u32 gw_ip) {
    if (!gw_ip || !pb_lan_private_ip(gw_ip)) return;
    long fd = pb_sc(SYS_SOCKET, AF_INET, SOCK_DGRAM | 0x80800 /* CLOEXEC | NONBLOCK */, 0, 0, 0, 0);
    if (fd < 0) return;
    struct pb_sockaddr_in dst;
    memset(&dst, 0, sizeof(dst));
    dst.sin_family = AF_INET;
    dst.sin_port = 0x0900u; /* htons(9) RFC 863 discard */
    dst.sin_addr = gw_ip;
    static const u8 ping = 0x50u; /* 'P' */
    long rc = pb_sc(206 /* sendto */, fd, (long)&ping, 1, 0x4040 /* MSG_DONTWAIT | MSG_NOSIGNAL */,
                    (long)&dst, sizeof(dst));
    pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
    if (rc > 0) g_wifi_guard.keepalive_probes++;
}

/* Returns 0 if safe to invoke Sony's native wifi_connect_to_ap(), else skip reason 1..5. */
#ifdef PB_WIFI_DIRECT_COMPAT
static int pb_app_wifi_model_ready(void) {
    static const u8 wrap_guard[16] = {
        0xfd, 0x7b, 0xbc, 0xa9, 0x02, 0x00, 0x80, 0xd2,
        0x01, 0x00, 0x80, 0xd2, 0xfd, 0x03, 0x00, 0x91
    };
    u64 bias = g_req.app_bias;
    if (!bias) return 0;
    u8 code[16];
    if (pb_mem_read_safe(bias + PB_WIFI_CONNECT_WRAP_RVA, code, 16u) != 0 ||
        !pb_memeq(code, wrap_guard, 16u))
        return 0;
    u8 seq_ready = 0;
    if (pb_mem_read_safe(bias + PB_WIFI_SEQ_READY_RVA, &seq_ready, 1u) != 0 || !seq_ready)
        return 0;
    return 1;
}

/* Returns 0 for normal STA mode, or 1..6 when Smartphone Direct / SoftAP / Wi-Fi Direct is active. */
static u32 pb_wlan_direct_active(u32 wlan0_ip, u32 *direct_ip_out) {
    if (direct_ip_out) *direct_ip_out = 0;
    u32 p2p_ip = 0;
    if (pb_p2p_iface_active(&p2p_ip)) {
        if (direct_ip_out && p2p_ip) *direct_ip_out = p2p_ip;
        return 3u;
    }
    if (wlan0_ip == PB_WIFI_DIRECT_GO_IP) {
        if (direct_ip_out) *direct_ip_out = wlan0_ip;
        return 2u;
    }
    if (pb_file_nonempty("/tmp_network/run/dhcpd.pid")) {
        return 1u;
    }
    if (pb_app_wifi_model_ready()) {
        u64 bias = g_req.app_bias;
        u32 direct_st = 1u;
        if (pb_mem_read_safe(bias + PB_WIFI_DIRECT_STATUS_RVA, &direct_st, 4u) == 0 && direct_st == 0u)
            return 4u;
        u32 ap_mode = 1u;
        if (pb_mem_read_safe(bias + PB_WIFI_AP_MODE_STATUS_RVA, &ap_mode, 4u) == 0 && ap_mode == 2u)
            return 5u;
        u32 launching = 0u;
        if (pb_mem_read_safe(bias + PB_WIFI_IS_LAUNCHING_RVA, &launching, 4u) == 0 && launching == 1u)
            return 6u;
        u32 sp_conn = 0u;
        if (pb_mem_read_safe(bias + PB_WIFI_SMARTPHONE_CONN_RVA, &sp_conn, 4u) == 0 && sp_conn == 1u)
            return 6u;
    }
    return 0u;
}
#endif

static u32 pb_wlan_reconnect_safe_check(void) {
    static const u8 wrap_guard[16] = {
        0xfd, 0x7b, 0xbc, 0xa9, 0x02, 0x00, 0x80, 0xd2,
        0x01, 0x00, 0x80, 0xd2, 0xfd, 0x03, 0x00, 0x91
    };
    u64 bias = g_req.app_bias;
    if (!bias) return 1u;
    u8 code[16];
    if (pb_mem_read_safe(bias + PB_WIFI_CONNECT_WRAP_RVA, code, 16u) != 0 ||
        !pb_memeq(code, wrap_guard, 16u))
        return 1u;
    u8 seq_ready = 0;
    if (pb_mem_read_safe(bias + PB_WIFI_SEQ_READY_RVA, &seq_ready, 1u) != 0 || !seq_ready)
        return 2u;
    u32 airplane = 0;
    if (pb_mem_read_safe(bias + PB_WIFI_AIRPLANE_MODE_RVA, &airplane, 4u) != 0 || airplane != 1u)
        return 3u;
    u32 wifi_set = 1;
    if (pb_mem_read_safe(bias + PB_WIFI_CONNECT_SET_RVA, &wifi_set, 4u) != 0 || wifi_set != 0u)
        return 4u;
    u32 rec = 1;
    if (pb_mem_read_safe(bias + PB_WIFI_MOVIE_REC_RVA, &rec, 4u) != 0 || rec != 0u)
        return 5u;
#ifdef PB_WIFI_DIRECT_COMPAT
    u32 direct = pb_wlan_direct_active(pb_wlan_ipv4(), 0);
    if (direct != 0u) return 10u + direct;
#endif
    return 0u;
}

__attribute__((used, noinline))
static void pb_wifi_guard_init(u64 now) {
    memset(&g_wifi_guard, 0, sizeof(g_wifi_guard));
    g_wifi_guard.started_ns = now;
    g_wifi_guard.last_pm_rc = 0;
}

/* Called periodically (~250ms loop) from pb_wifi_daemon_thread. Work runs every 2s. */
__attribute__((used, noinline))
static void pb_wifi_guard_tick(u64 now) {
    if (now < g_wifi_guard.next_poll_ns) return;
    g_wifi_guard.next_poll_ns = now + (2ULL * PB_WIFI_NS_SEC);

    /* Always keep g_wifi.wlan_ip synced across IP changes (not only from 0.0.0.0). */
    u32 ip = pb_wlan_ipv4();
#ifdef PB_WIFI_DIRECT_COMPAT
    u32 direct_ip = 0;
    u32 direct = pb_wlan_direct_active(ip, &direct_ip);
    g_wifi_guard.direct_active = direct;
    u32 eff_ip = ip ? ip : direct_ip;
    if (eff_ip != g_wifi_guard.last_ip || (eff_ip != 0u && pb_streq(g_wifi.wlan_ip, "0.0.0.0", 16))) {
        g_wifi_guard.last_ip = eff_ip;
        pb_format_ipv4(eff_ip, g_wifi.wlan_ip, sizeof(g_wifi.wlan_ip));
        pb_write_wifi_session_file();
    }
#else
    if (ip != g_wifi_guard.last_ip || (ip != 0u && pb_streq(g_wifi.wlan_ip, "0.0.0.0", 16))) {
        g_wifi_guard.last_ip = ip;
        pb_refresh_wlan_ip();
        pb_write_wifi_session_file();
    }
#endif

    if (!pb_wifi_always_on()) {
        g_wifi_guard.disconnected_since_ns = 0;
        g_wifi_guard.next_reconnect_ns = 0;
        g_wifi_guard.outage_attempts = 0;
        g_wifi_guard.last_skip_reason = 0;
        return;
    }

#ifdef PB_WIFI_DIRECT_COMPAT
    /* Smartphone Direct / SoftAP / Wi-Fi Direct active: completely yield Wi-Fi control
     * (zero PM ioctls, zero keepalives, zero AP reconnect attempts). */
    if (direct != 0u) {
        g_wifi_guard.disconnected_since_ns = 0;
        g_wifi_guard.next_reconnect_ns = 0;
        g_wifi_guard.outage_attempts = 0;
        g_wifi_guard.last_skip_reason = 10u + direct;
        return;
    }
#endif

    u16 ifflags = PB_IFF_UP_RUNNING;
    long frc = pb_wlan_ifflags(&ifflags);
    int link_up = (frc == 0) ? ((ifflags & PB_IFF_UP_RUNNING) == PB_IFF_UP_RUNNING) : 1;
    int online = (ip != 0u && pb_lan_private_ip(ip) && link_up);

    if (online) {
        if (g_wifi_guard.outage_attempts > 0u) {
            g_wifi_guard.reconnect_recoveries++;
        }
        g_wifi_guard.ever_online = 1u;
        g_wifi_guard.disconnected_since_ns = 0;
        g_wifi_guard.next_reconnect_ns = 0;
        g_wifi_guard.outage_attempts = 0;
        g_wifi_guard.last_skip_reason = 0;

        if (now >= g_wifi_guard.next_pm_ns) {
            g_wifi_guard.last_pm_rc = (int)pb_wlan_set_pm_off();
            g_wifi_guard.next_pm_ns = now + PB_WIFI_PM_REFRESH_NS;
        }
        if (now >= g_wifi_guard.next_keepalive_ns) {
            u32 gw = pb_wlan_default_gateway();
            if (gw) pb_wlan_send_keepalive(gw);
            g_wifi_guard.next_keepalive_ns = now + PB_WIFI_KEEPALIVE_NS;
        }
        return;
    }

    /* Offline in Always-On mode: wait for initial boot grace if never connected yet. */
    if (!g_wifi_guard.ever_online && now < g_wifi_guard.started_ns + PB_WIFI_BOOT_GRACE_NS) {
        return;
    }
    if (!g_wifi_guard.disconnected_since_ns) {
        g_wifi_guard.disconnected_since_ns = now;
        return;
    }
    if (now < g_wifi_guard.disconnected_since_ns + PB_WIFI_DROP_DEBOUNCE_NS) {
        return;
    }
    if (now < g_wifi_guard.next_reconnect_ns) {
        return;
    }

    u32 skip = pb_wlan_reconnect_safe_check();
    g_wifi_guard.last_skip_reason = skip;
    if (skip != 0u) {
        g_wifi_guard.next_reconnect_ns = now + (15ULL * PB_WIFI_NS_SEC);
        return;
    }

    /* Invoke Sony's thread-safe async model::model_api::wifi_connect_to_ap(). */
    void *handle = (void *)(g_req.app_bias + PB_WIFI_MODEL_SINGLETON_RVA);
    typedef void (*pb_wifi_connect_fn)(void **);
    ((pb_wifi_connect_fn)(g_req.app_bias + PB_WIFI_CONNECT_WRAP_RVA))(&handle);

    g_wifi_guard.reconnect_attempts++;
    g_wifi_guard.outage_attempts++;
    g_wifi_guard.next_pm_ns = 0; /* Re-apply PM_OFF immediately once back online */

    u64 backoff_sec = 15ULL;
    if (g_wifi_guard.outage_attempts == 2u) backoff_sec = 30ULL;
    else if (g_wifi_guard.outage_attempts == 3u) backoff_sec = 60ULL;
    else if (g_wifi_guard.outage_attempts >= 4u) backoff_sec = 120ULL;
    g_wifi_guard.next_reconnect_ns = now + (backoff_sec * PB_WIFI_NS_SEC);
}

#endif /* PB_WIFI_GUARD_H */
