/* Personal signer, PBC 1.0.24. The web peer can offer a self-signed package,
 * never authorize it. The camera panel takes and confirms an exact snapshot.
 * The only personal profile is the Skill's single manual Native PIC phase.
 * Native code shares the host process. These checks are not a sandbox. */
#ifndef PB_PERSONAL_H
#define PB_PERSONAL_H
#define PB_OWNER_PATH "/setting/pb/personal.pub"
#ifndef PB_DEVICE_DEV
struct pb_owner_record { u8 key[32]; u8 checksum[32]; };
struct pb_owner_offer { u8 key[32]; u32 revoke; u64 deadline; };
static struct pb_owner_offer g_offer;
static struct pb_owner_record g_owner;
static u32 g_owner_valid;
#endif
static int pb_valid_app_id(const char *);

static int pb_personal(const struct pb_pkg_header *h) {
    return pb_memeq(h->key_id, (const u8 *)"PBUSR001", 8);
}

#ifdef PB_DEVICE_DEV
/* An old console-set dev bit is not evidence of consent on the camera. */
#define PB_CFG_LOCAL_CONSENT (1u << 8)
static void pb_owner_load(void) {
    if (!(g_cfg.flags & PB_CFG_LOCAL_CONSENT)) g_cfg.flags &= ~PB_CFG_DEV_MODE;
}
static int pb_local_developer(void) {
    return pb_dev_signer_enabled(g_cfg.flags) && (g_cfg.flags & PB_CFG_LOCAL_CONSENT);
}
static int pb_personal_busy(void) {
    for (u32 i=0;i<g_app_count;i++)
        if (g_apps[i].used && pb_personal(&g_apps[i].hdr) &&
            (g_apps[i].running || g_apps[i].execution_busy)) return 1;
    return 0;
}
#else
static void pb_owner_load(void) {
    u8 bytes[sizeof(g_owner)+1], hash[32];
    u64 n=0;
    g_owner_valid=0;
    if (pb_read_all(PB_OWNER_PATH,bytes,sizeof(bytes),&n) || n!=sizeof(g_owner)) return;
    pb_sha256_calc(bytes,32,hash);
    if (!pb_memeq(hash,bytes+32,32)) return;
    memcpy(&g_owner,bytes,sizeof(g_owner));
    g_owner_valid=1;
}

static int pb_owner_matches(const u8 *key) {
    return pb_dev_signer_enabled(g_cfg.flags) && g_owner_valid && pb_memeq(g_owner.key,key,32);
}

static void pb_owner_print(const u8 *key, char out[17]) {
    u8 hash[32];
    pb_sha256_calc(key,32,hash);
    for (u32 i=0;i<16;i++) out[i]="0123456789abcdef"[(hash[i/2]>>(i%2?0:4))&15];
    out[16]=0;
}

#endif

/* Verify identity and fixed profile without trusting the signer. Never map or
 * run a candidate merely because its own public key verifies its signature. */
static long pb_personal_check(const u8 *buf,u64 sz) {
    struct pb_pkg_header h;
    struct pb_manifest_hdr m;
    struct pb_phase_desc phase;
    u8 hash[32];
    if (sz<=sizeof(h)+sizeof(m)+sizeof(phase)+32 || sz>2097152u) return -22;
    memcpy(&h,buf,sizeof(h));
    if (!pb_personal(&h) || !pb_memeq(h.magic,(const u8 *)"PBPKG01",8) ||
        h.format_ver!=PB_FORMAT_VER || h.abi_ver!=PB_ABI_VER || !h.version_code ||
        h.kind!=PB_KIND_NATIVE_PIC || h.flags!=(PB_PKG_FLAG_DEV_SIGNED|PB_PKG_FLAG_HOT_STOP) ||
        h.total_bytes!=sz || h.manifest_off!=sizeof(h) ||
        h.manifest_bytes!=sizeof(m)+sizeof(phase) || h.payload_off!=sizeof(h)+h.manifest_bytes ||
        (u64)h.payload_off+h.payload_bytes!=sz-32 || h.aux_off!=sz-32 || h.aux_bytes!=32) return -13;
    memcpy(&m,buf+h.manifest_off,sizeof(m));
    memcpy(&phase,buf+h.manifest_off+sizeof(m),sizeof(phase));
    const struct pb_phase_desc expected={.phase_id="main",.band=2,.triggers=PB_TRIG_MANUAL,.max_attempts=1};
    if (!pb_valid_app_id(m.app_id) || m.app_id[0]=='.' ||
        pb_memeq((const u8*)m.app_id,(const u8*)"com.powerbox.",13) ||
        !m.display_name[0] || m.display_name[47] ||
        !pb_streq(m.target_model,"ILCE-6700",16) || !pb_streq(m.target_fw,"2.00",16) ||
        m.requires_base_mask || m.capabilities_mask || m.phase_count!=1 || m.dep_count ||
        m.claim_count || m.flash_tx_bytes ||
        !pb_memeq((const u8*)&phase,(const u8*)&expected,sizeof(phase))) return -13;
    pb_sha256_calc(buf+sizeof(h),(u32)sz-sizeof(h),hash);
    if (!pb_memeq(h.content_sha256,hash,32) ||
        pb_ed25519_verify(h.ed25519_sig,buf,104,buf+sz-32)!=0) return -74;
    return 0;
}

#ifdef PB_DEVICE_DEV
/* Both boot and install verify the complete signed profile before admission. */
static int pb_personal_allowed(const struct pb_loaded_app *a) {
    return !pb_personal(&a->hdr) || (pb_local_developer() && a->pkg_map && a->pkg_bytes>=32);
}
#else
static int pb_personal_allowed(const struct pb_loaded_app *a) {
    return !pb_personal(&a->hdr) || (a->pkg_map && a->pkg_bytes>=32 &&
           pb_owner_matches(a->pkg_map+a->pkg_bytes-32));
}

static long pb_owner_prepare(const u8 *buf,u64 sz,char fingerprint[17],int *trusted) {
    PB_GUARD_SCOPE_IF(1);
    if (!pb_dev_signer_enabled(g_cfg.flags)) return -13;
    long rc=pb_personal_check(buf,sz);
    if (rc) return rc;
    const u8 *key=buf+sz-32;
    *trusted=pb_owner_matches(key);
    if (!*trusted) {
        if (g_owner_valid) return -17;
        u64 now=pb_now_ns();
        if (g_offer.deadline>now && !pb_memeq(g_offer.key,key,32)) return -16;
        memcpy(g_offer.key,key,32);
        g_offer.deadline=now+120000000000ULL;
    }
    pb_owner_print(key,fingerprint);
    return 0;
}

static long pb_owner_snapshot(struct pb_owner_offer *out) {
    PB_GUARD_SCOPE_IF(1);
    if (g_owner_valid) {
        *out=(struct pb_owner_offer){.revoke=1};
        memcpy(out->key,g_owner.key,32);
    } else {
        if (!pb_dev_signer_enabled(g_cfg.flags) || g_offer.deadline<=pb_now_ns()) return -13;
        *out=g_offer;
    }
    return 0;
}

/* Only the native panel calls this function. Declining discards a pending offer. */
__attribute__((noinline))
static long pb_owner_decide(const struct pb_owner_offer *shown,int confirm) {
    PB_GUARD_SCOPE_IF(1);
    if (shown->revoke) {
        if (!confirm) return 0;
        if (!g_owner_valid || !pb_memeq(shown->key,g_owner.key,32)) return -13;
        long rc=pb_sc(35 /* unlinkat */,AT_FDCWD,(long)PB_OWNER_PATH,0,0,0,0);
        if (rc && rc!=-2) return rc;
        g_owner_valid=0;
        g_offer.deadline=0;
        return pb_sc(SYS_FACCESSAT,AT_FDCWD,(long)PB_OWNER_PATH,0,0,0,0)==-2 ? 0 : -5;
    }
    if (!pb_dev_signer_enabled(g_cfg.flags) || g_owner_valid ||
        g_offer.deadline!=shown->deadline || g_offer.deadline<=pb_now_ns() ||
        !pb_memeq(shown->key,g_offer.key,32)) return -13;
    g_offer.deadline=0;
    if (!confirm) return 0;
    struct pb_owner_record record;
    memcpy(record.key,shown->key,32);
    pb_sha256_calc(record.key,32,record.checksum);
    long rc=pb_write_sync(PB_OWNER_PATH,(const u8*)&record,sizeof(record));
    if (!rc) pb_owner_load();
    if (!rc && pb_owner_matches(record.key)) return 0;
    g_owner_valid=0;
    pb_sc(35 /* unlinkat */,AT_FDCWD,(long)PB_OWNER_PATH,0,0,0,0);
    return rc ? rc : -5;
}
#endif /* PB_DEVICE_DEV */
#endif
