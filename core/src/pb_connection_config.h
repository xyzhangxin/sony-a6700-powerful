/* PB-owned connection configuration; included after the HTTP session helpers.
 * Writers return busy rather than wait/reenter. This serializes these native
 * setters and POST /api/config, NOT every legacy config writer or GUI reader.
 * Native GUI wiring must respect that remaining ownership boundary. */
#ifndef PB_CONNECTION_CONFIG_H
#define PB_CONNECTION_CONFIG_H

#include "pb_connection_controls.h"

static u32 g_pb_connection_config_writer;

static long pb_connection_config_begin(void) {
    if (__atomic_exchange_n(&g_guard_busy,1u,__ATOMIC_ACQUIRE)) return -16;
    u32 expected = 0u;
    long rc=__atomic_compare_exchange_n(&g_pb_connection_config_writer, &expected, 1u,
                                       0, __ATOMIC_ACQUIRE, __ATOMIC_RELAXED) ? 0 : -16;
    if (rc) __atomic_store_n(&g_guard_busy,0u,__ATOMIC_RELEASE);
    return rc;
}

static void pb_connection_config_end(void) {
    __atomic_store_n(&g_pb_connection_config_writer, 0u, __ATOMIC_RELEASE);
    __atomic_store_n(&g_guard_busy,0u,__ATOMIC_RELEASE);
}

/* Caller holds the writer token and has saved the entire previous config. */
static long pb_connection_config_commit(const struct pb_config_file *previous, int pin_changed) {
    long rc = pb_cfg_save();
    if (rc != 0) {
        g_cfg = *previous;
    } else {
        g_log.config_flags = g_cfg.flags;
        if (pin_changed) {
            pb_strcopy(g_wifi.pin, g_cfg.fixed_pin, sizeof(g_wifi.pin));
            pb_write_wifi_session_file();
        }
    }
    pb_connection_config_end();
    return rc;
}

/* Stable internal APIs for the PB-owned controller; no Sony model setters.
 * 'used' retains the real freestanding routines for source-bound ARM tests
 * before the native screen factory is wired. There is no new HTTP/CTL route. */
static long pb_set_config_flag(u32 flag, int enabled) {
    long rc = pb_connection_config_begin();
    if (rc) return rc;
    if (!!(g_cfg.flags & flag) == enabled) {
        pb_connection_config_end();
        return 0;
    }
    struct pb_config_file previous = g_cfg;
#ifdef PB_DEVICE_DEV
    if (flag == PB_CFG_DEV_MODE) {
        if (!enabled && pb_personal_busy()) {
            pb_connection_config_end();
            return -16;
        }
        if (enabled) g_cfg.flags |= PB_CFG_LOCAL_CONSENT;
        else g_cfg.flags &= ~PB_CFG_LOCAL_CONSENT;
    }
#endif
    if (enabled) g_cfg.flags |= flag;
    else g_cfg.flags &= ~flag;
    return pb_connection_config_commit(&previous, 0);
}

__attribute__((used, noinline))
static long pb_set_pin(const char *pin) {
    if (!pb_valid_pin4(pin)) return -22;
    long rc = pb_connection_config_begin();
    if (rc != 0) return rc;
    struct pb_config_file previous = g_cfg;
    pb_strcopy(g_cfg.fixed_pin, pin, sizeof(g_cfg.fixed_pin));
    return pb_connection_config_commit(&previous, 1);
}

__attribute__((used, noinline))
static u32 pb_connection_policy(void) {
    if (!(g_cfg.flags & PB_CFG_WIFI_ON_BOOT))
        return (g_cfg.flags & PB_CFG_WIFI_AUTO_EXPLICIT) ? 0u : 2u;
    return (g_cfg.flags & PB_CFG_WIFI_NO_IDLE) ? 1u : 2u;
}

__attribute__((used, noinline))
static long pb_set_connection_policy(u32 policy) {
    if (policy > 2u) return -22;
    long rc = pb_connection_config_begin();
    if (rc != 0) return rc;
    struct pb_config_file previous = g_cfg;
    g_cfg.flags &= ~(PB_CFG_WIFI_ON_BOOT | PB_CFG_WIFI_NO_IDLE | PB_CFG_WIFI_AUTO_EXPLICIT);
    g_cfg.flags |= PB_CFG_WIFI_AUTO_EXPLICIT;
    if (policy != 0u) g_cfg.flags |= PB_CFG_WIFI_ON_BOOT;
    if (policy == 1u) g_cfg.flags |= PB_CFG_WIFI_NO_IDLE;
    return pb_connection_config_commit(&previous, 0);
}

static int pb_connection_read_native(void *owner, pb_connection_page page,
                                     pb_connection_status *status) {
    (void)owner;
    long rc = pb_connection_config_begin();
    if (rc) return (int)rc;
    status->policy = (u8)pb_connection_policy();
    if (page == PB_CONNECTION_PIN)
        memcpy(status->pin, g_cfg.fixed_pin, sizeof(status->pin));
    pb_connection_config_end();
    if (page == PB_CONNECTION_INFO) {
        status->port = g_wifi.port ? g_wifi.port : PB_HTTP_PORT;
        pb_read_wlan_ip(status->ip, sizeof(status->ip));
    }
    return 0;
}

static long pb_spawn_wifi_daemon(void);

static int pb_connection_save_policy_native(void *owner, uint8_t policy) {
    (void)owner;
    int rc = (int)pb_set_connection_policy(policy);
    if (rc == 0) {
        if (policy != 0u && !g_wifi.active) {
            if (pb_wireless_start() == 0) (void)pb_spawn_wifi_daemon();
        } else if (policy == 0u && g_wifi.active) {
            pb_wireless_stop();
        }
    }
    return rc;
}

static int pb_connection_save_pin_native(void *owner, const char candidate[5]) {
    (void)owner;
    return (int)pb_set_pin(candidate);
}

/* The native navigation adapter is responsible for the controller lifetime.
 * The page state stays in PB memory for the complete parent/child session. */
static inline int pb_connection_open_native(pb_connection_pages *pages) {
    return pb_connection_open(pages, pb_connection_read_native,
                              pb_connection_save_policy_native, pb_connection_save_pin_native, 0);
}

static inline int pb_connection_control_open_native(pb_connection_controls *controls,
                                                     const void *host, uint32_t pin_screen_id) {
    if (!host || pin_screen_id == PB_PIN_NO_SCREEN) return PB_PIN_INVALID;
    if (controls->host) return PB_PIN_BUSY;
    int rc = pb_connection_open_native(&controls->pages);
    if (rc) return rc;
    controls->host = host;
    controls->pin_screen_id = pin_screen_id;
    return 0;
}

#endif
