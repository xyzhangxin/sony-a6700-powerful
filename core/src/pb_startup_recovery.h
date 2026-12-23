/* 1.0.24. Stage 0 owns l1_streak. Only act on this invocation's record. */
#define PB_CFG_MENU_RETRY (1u << 7)
static int pb_l1_recovery_boot(void) {
    struct pb_l1_watchdog wd;
    u64 n = 0;
    return pb_read_all("/setting/pb/l1_streak", (u8 *)&wd, sizeof(wd), &n) == 0 &&
        n == sizeof(wd) && pb_memeq(wd.magic, (const u8 *)"PBL1WD01", 8) &&
        wd.crc32 == pb_crc32((const u8 *)&wd, sizeof(wd) - 8u) &&
        wd.last_boot_gen == g_req.boot_generation && wd.streak == 2u;
}

/* Only the deferred native model callback can acknowledge publication. A
 * second interruption (even before marker creation) leaves recovery access
 * via Wi-Fi, without rearming a crash loop. Never edit the plugin entries. */
static int pb_menu_recovery_boot(void) {
    if (g_cfg.flags & PB_CFG_MENU_RETRY) {
        if (!(g_cfg.flags & PB_CFG_MENU_QUARANTINED))
            pb_quarantine_menu(g_req.boot_generation);
        return 1;
    }
    if (!(g_cfg.flags & PB_CFG_MENU_QUARANTINED)) return 0;
    struct pb_config_file old = g_cfg, check;
    u32 slot = g_cfg_active_slot;
    u64 n = 0;
    g_cfg.flags = (g_cfg.flags & ~PB_CFG_MENU_QUARANTINED) | PB_CFG_MENU_RETRY;
    if (pb_cfg_save() != 0 ||
        pb_read_all(g_cfg_active_slot ? "/setting/pb/config.b" : "/setting/pb/config.a",
                    (u8 *)&check, sizeof(check), &n) != 0 || n != sizeof(check) ||
        !pb_cfg_valid(&check) || !pb_memeq((const u8 *)&check, (const u8 *)&g_cfg, n)) {
        g_cfg = old;
        g_cfg_active_slot = slot;
    }
    g_log.config_flags = g_cfg.flags;
    return 1;
}
