#ifndef PB_FORMAT_H
#define PB_FORMAT_H

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef unsigned long long u64;
typedef signed long long i64;

#define PB_FORMAT_VER           1u
#define PB_ABI_VER              1u
#ifndef PB_CORE_VERSION_STR
#define PB_CORE_VERSION_STR     "1.0.1"
#endif
#ifndef PB_CORE_VERSION_CODE
#define PB_CORE_VERSION_CODE    10001ULL
#endif

/* Unified PowerBox 1.0.0 native menu, model-lock cache, and panel capabilities */
#ifndef PB_NATIVE_MENU_V1
#define PB_NATIVE_MENU_V1            1
#endif
#ifndef PB_MENU_UPDATES
#define PB_MENU_UPDATES              1
#endif
#ifndef PB_NATIVE_CONNECTION_PICKER
#define PB_NATIVE_CONNECTION_PICKER  1
#endif
#ifndef PB_LEGACY_PICKER_ONLY
#ifndef PB_NATIVE_FULLSCREEN_MENU
#define PB_NATIVE_FULLSCREEN_MENU    1
#endif
#ifndef PB_NATIVE_A6700_PANEL
#define PB_NATIVE_A6700_PANEL        1
#endif
#ifndef PB_NATIVE_A6700_RESULT
#define PB_NATIVE_A6700_RESULT       1
#endif
#endif

#define PB_MAX_APPS             24u
#define PB_MAX_PHASES_PER_APP   8u
#define PB_MAX_DEPS_PER_APP     16u
#define PB_MAX_CLAIMS_PER_APP   32u
#define PB_MAX_TOTAL_PHASES     64u
#define PB_MAX_SCHED_ENTRIES    64u
#define PB_MAX_LOG_RECORDS      32u
#define PB_MAX_PKG_BYTES        (2u * 1024u * 1024u)
#define PB_MAX_ASSET_BYTES      (2u * 1024u * 1024u)

/* Package kinds (.pb) */
#define PB_KIND_PATCH           1u  /* Type A: declarative RAM patch table */
#define PB_KIND_NATIVE_PIC      2u  /* Type B: FL23A1L1 PIC module (+ optional aux blob) */
#define PB_KIND_ASSET           3u  /* Type C: pure data asset pack */
#define PB_KIND_CORE_UPDATE     4u  /* Atomic self-upgrade of PowerBox Core + embedded Web UI */
#define PB_KIND_WEBUI_UPDATE    5u  /* Signed standalone offline Web UI hot-reload (.html.gz) */
#define PB_KIND_MENU_UPDATE     6u  /* Signed native PowerBox menu data */

/* SD Card Safe-Boot Detection States */
#define PB_SD_NOT_MOUNTED       0u  /* SD card absent or timed out waiting for mount */
#define PB_SD_MOUNTED_NO_MARKER 1u  /* SD card mounted, no POWERBOX_SAFE file */
#define PB_SD_SAFE_TRIGGERED    2u  /* POWERBOX_SAFE found -> skip business modules */

/* Core Dual-Slot State Machine */
#define PB_CORE_PENDING_NONE        0u
#define PB_CORE_PENDING_STAGED      1u
#define PB_CORE_PENDING_ROLLED_BACK 2u

/* Package header flags */
#define PB_PKG_FLAG_HOT_STOP      (1u << 0)
#define PB_PKG_FLAG_DEV_SIGNED    (1u << 1)
#define PB_PKG_FLAG_DEFAULT_AUTO  (1u << 2)
#define PB_PKG_FLAG_HAS_WAV_SLOTS  (1u << 3)
#define PB_PKG_FLAG_HAS_FILE_LIST  (1u << 4)
#define PB_PKG_FLAG_HAS_FLASH_TX   (1u << 5) /* Maintainer-signed declarative nflasha sector transaction */
#define PB_PKG_FLAG_RESOURCE_OPS (1u << 7) /* Package-owned resource callbacks */
#define PB_PKG_FLAG_HAS_LOOK_SLOTS (1u << 6) /* 10-slot .pblook custom Creative Look pure-data assets */

/* Execution bands */
#define PB_BAND_SYSTEM          0u
#define PB_BAND_EARLY           1u
#define PB_BAND_MAIN            2u
#define PB_BAND_LATE            3u
#define PB_BAND_KEEP            0xFFu

/* Phase trigger masks */
#define PB_TRIG_COLD_BOOT       (1u << 0)
#define PB_TRIG_WBI2_WAKE       (1u << 1)
#define PB_TRIG_MANUAL          (1u << 2)

/* Built-in wait_for readiness masks */
#define PB_WAIT_CP_READY        (1u << 0)
#define PB_WAIT_MENU_READY      (1u << 1)

#define PB_BASE_FL23_CP_CAL     (1ULL << 0)
#define PB_BASE_CLOOK_CP_ROUTER (1ULL << 1) /* Shared CP 4-stage Creative Look router base */
#define PB_BASE_NATIVE_MENU_READY (1ULL << 3) /* Runtime-owned native page row publication */
#define PB_BASE_RESOURCE_OPS (1ULL << 5) /* Bounded dispatch; domain formats stay in packages */
#define PB_BASE_GUARDED_LIFECYCLE (1ULL << 6) /* Opt-in core contract for removable runtime plugins */
#define PB_BASE_MENU_HUB_V2       (1ULL << 4) /* Shared text dispatch with foreign-menu cleanup */

/* Dependency kinds */
#define PB_DEP_REQUIRES         1u
#define PB_DEP_AFTER            2u
#define PB_DEP_BEFORE           3u

/* Capabilities bitmask */
#define PB_CAP_RAM_PATCH        (1ULL << 0)
#define PB_CAP_CP_DMM           (1ULL << 1)
#define PB_CAP_UI_MENU          (1ULL << 2)
#define PB_CAP_FS_DATA          (1ULL << 3)
#define PB_CAP_NET_HTTP         (1ULL << 4)
#define PB_CAP_FLASH_TX         (1ULL << 5) /* Declarative guarded nflasha sector apply/revert */

/* Address claim flags */
#define PB_CLAIM_CODE           (1u << 0)
#define PB_CLAIM_DATA           (1u << 1)
#define PB_CLAIM_SHARED_OK      (1u << 2)
#define PB_CLAIM_NATIVE_READY   (1u << 3) /* DATA claim: final row appears only after owner starts */

/* User config app modes */
#define PB_MODE_DISABLED        0u
#define PB_MODE_AUTO            1u
#define PB_MODE_MANUAL          2u

/* User config global flags */
#define PB_CFG_DEV_MODE          (1u << 0)
#define PB_CFG_SAFE_NEXT_BOOT    (1u << 1) /* One-shot: skip business .pb plugins, keep :6700 console */
#define PB_CFG_WIFI_ON_BOOT      (1u << 2) /* Auto-start wireless console on boot */
#define PB_CFG_MENU_QUARANTINED  (1u << 4) /* Auto-set if PowerBox menu mount crashed */
#define PB_CFG_WIFI_AUTO_EXPLICIT (1u << 5) /* Explicit mode overrides legacy boot defaults */
#define PB_CFG_WIFI_NO_IDLE       (1u << 6)

/* Pending watchdog states (L2) */
#define PB_PND_IDLE             0u
#define PB_PND_CORE_BOOTING     1u
#define PB_PND_PHASE_RUNNING    2u
#define PB_PND_MENU_MOUNTING    3u
#define PB_PND_WIFI_SPAWNING    4u

/* Log event kinds */
#define PB_EVT_PHASE_OK         1u
#define PB_EVT_PHASE_ALREADY    2u
#define PB_EVT_PHASE_TIMEOUT    3u
#define PB_EVT_PHASE_FATAL      4u
#define PB_EVT_PHASE_UNCERTAIN  5u
#define PB_EVT_PHASE_BLOCKED    6u
#define PB_EVT_APP_QUARANTINED  7u
#define PB_EVT_APP_REJECTED     8u
#define PB_EVT_SAFE_MODE        9u
#define PB_EVT_MANUAL_OK        10u
#define PB_EVT_MANUAL_STOP      11u
#define PB_EVT_MENU_QUARANTINED 12u
#define PB_EVT_CORE_UPGRADE     13u
#define PB_EVT_ASSET_OP         14u
#define PB_EVT_DEP_MISSING      15u
#define PB_EVT_DEP_FAILED       16u
#define PB_EVT_DEP_CYCLE        17u
#define PB_EVT_CORE_ROLLBACK    18u
#define PB_EVT_SD_CHECK         19u
#define PB_EVT_FLASH_TX         20u

/* 1. Package Header (.pb) - 168 bytes */
struct pb_pkg_header {
    u8  magic[8];           /* "PBPKG01\0" */
    u32 format_ver;
    u32 abi_ver;
    u32 kind;
    u32 flags;
    u64 version_code;
    u64 total_bytes;
    u32 manifest_off;
    u32 manifest_bytes;
    u32 payload_off;
    u32 payload_bytes;
    u32 aux_off;
    u32 aux_bytes;
    u8  content_sha256[32]; /* SHA-256 of bytes [manifest_off .. total_bytes) */
    u8  key_id[8];          /* "PBMAIN01" or "PBDEV001" */
    u8  ed25519_sig[64];    /* Ed25519 signature over bytes [0 .. 104) */
};
_Static_assert(sizeof(struct pb_pkg_header) == 168, "pb_pkg_header size");

/* 2. Manifest Header - 176 bytes */
struct pb_manifest_hdr {
    char app_id[32];
    char display_name[48];
    char target_model[16];
    char target_fw[16];
    u8   appfw_fp[32];
    u64  requires_base_mask;
    u64  capabilities_mask;
    u32  phase_count;
    u32  dep_count;
    u32  claim_count;
    u32  flash_tx_bytes;    /* 0 for RAM/asset pkgs; >0 when PB_PKG_FLAG_HAS_FLASH_TX */
};
_Static_assert(sizeof(struct pb_manifest_hdr) == 176, "pb_manifest_hdr size");

/* 3. Phase Descriptor - 64 bytes */
struct pb_phase_desc {
    char phase_id[24];
    u8   band;
    u8   triggers;
    u16  wait_for_mask;
    u32  entry_index;
    u32  max_attempts;
    u32  backoff_ms;
    u32  deadline_ms;
    u32  reserved;
    char batch_group[16];
};
_Static_assert(sizeof(struct pb_phase_desc) == 64, "pb_phase_desc size");

/* 4. Dependency Descriptor - 72 bytes */
struct pb_dep_desc {
    u32  from_phase_idx;
    u32  kind;
    char target_app_id[32];
    char target_phase_id[24];
    u64  min_version_code;
};
_Static_assert(sizeof(struct pb_dep_desc) == 72, "pb_dep_desc size");

/* 5. Address Claim Descriptor - 24 bytes */
struct pb_addr_claim {
    u64 rva_start;
    u32 rva_len;
    u32 flags;
    u64 value_hash_lo;
};
_Static_assert(sizeof(struct pb_addr_claim) == 24, "pb_addr_claim size");

/* 5b. Generic Maintainer-Signed Declarative Flash Sector Transaction (PBFTX01)
 * Stored inside manifest immediately after addr_claims[] (covered by content_sha256 + Ed25519).
 * Uses a 512-bit byte mask per 512B sector so both single-edit and dense multi-edit sectors
 * (e.g., FL23 cp_fl23 with up to 174 sparse edits/sector) share one O(512) guarded verifier.
 */
#define PB_BASE_PERSISTENT_NATIVE (1ULL << 7)
#define PB_FLASH_TX_MAX_SECTORS 256u
#define PB_FLASH_TX_MAX_BYTES   (320u * 1024u)
#define PB_FLASH_DEV_NFLASHA15  0u
#define PB_FLASH_DEV_NFLASHA5   1u
#define PB_FLASH_DEV_NFLASHA8   2u
#define PB_FLASH_DEV_COUNT      3u
#define PB_FLASH_TX_F_REBOOT    (1u << 0)
#define PB_FLASH_SEC_F_GATE     (1u << 0) /* Written LAST on apply, restored FIRST on revert */
#define PB_FLASH_SEC_F_SHARED   (1u << 1) /* Co-owned sector with identical guard/before/after */
#define PB_FLASH_SEC_F_VOLATILE (1u << 2) /* Volatile stride in reserved: off(8)|len(8)|stride(16) */

struct pb_flash_tx_hdr {
    u8  magic[8];           /* "PBFTX01\0" */
    u32 version;            /* 1 */
    u32 sector_count;       /* 1..PB_FLASH_TX_MAX_SECTORS */
    u32 data_off;           /* offset from pb_flash_tx_hdr to byte pool */
    u32 data_bytes;         /* byte pool length */
    u64 grants_base_mask;   /* base_caps_mask bit(s) granted once all sectors are enabled */
    u32 flags;              /* PB_FLASH_TX_F_* */
    u32 reserved;
};
_Static_assert(sizeof(struct pb_flash_tx_hdr) == 40, "pb_flash_tx_hdr size");

struct pb_flash_sec_rec {
    u64 dev_offset;             /* 512B-aligned byte offset on device */
    u8  device;                 /* 0=/dev/nflasha15, 1=/dev/nflasha5, 2=/dev/nflasha8 */
    u8  flags;                  /* PB_FLASH_SEC_F_* */
    u16 managed_len;            /* 1..512, MUST equal popcount(mask) */
    u32 before_off;             /* offset into byte pool (length = managed_len) */
    u32 after_off;              /* offset into byte pool (length = managed_len) */
    u32 reserved;
    u8  mask[64];               /* 512-bit mask of managed bytes within the 512B sector */
    u8  unmanaged_sha256[32];   /* SHA-256 of 512B sector with all masked bytes zeroed */
};
_Static_assert(sizeof(struct pb_flash_sec_rec) == 120, "pb_flash_sec_rec size");

/* 6. Type A Declarative Patch Table */
struct pb_patch_table_hdr {
    u32 count;
    u32 reserved;
};
_Static_assert(sizeof(struct pb_patch_table_hdr) == 8, "pb_patch_table_hdr size");

struct pb_patch_record {
    u64 rva;
    u32 len;      /* 1..16 bytes */
    u32 flags;    /* bit0=CODE */
    u8  before[16];
    u8  after[16];
};
_Static_assert(sizeof(struct pb_patch_record) == 48, "pb_patch_record size");

/* 7. Boot Schedule Policy (.pbs) */
struct pb_sched_header {
    u8  magic[8];           /* "PBSCH01\0" */
    u32 format_ver;
    u32 abi_ver;
    u64 schedule_version;
    u32 total_bytes;
    u32 entry_count;
    u8  content_sha256[32]; /* SHA-256 of entries[] */
    u8  key_id[8];
    u8  ed25519_sig[64];    /* Ed25519 signature over bytes [0 .. 72) */
};
_Static_assert(sizeof(struct pb_sched_header) == 136, "pb_sched_header size");

struct pb_sched_entry {
    char app_id[32];
    char phase_id[24];
    u32  priority_rank;
    u8   band_override;
    u8   flags;
    u16  reserved;
    u32  max_attempts_override;
    u32  backoff_ms_override;
    u32  deadline_ms_override;
    u32  reserved2;
    char batch_group[16];
};
_Static_assert(sizeof(struct pb_sched_entry) == 96, "pb_sched_entry size");

/* 8. A/B Persistent User Config (/setting/pb/config.a & config.b) */
struct pb_config_entry {
    char app_id[32];
    u8   mode;              /* PB_MODE_DISABLED / AUTO / MANUAL */
    u8   quarantined;       /* 0 or 1 */
    u8   fail_count;
    u8   pad0;
    u16  user_priority;     /* 0=default, 1..999=user custom startup rank */
    u16  pad1;
    u64  quarantine_sha_lo;
};
_Static_assert(sizeof(struct pb_config_entry) == 48, "pb_config_entry size");

struct pb_config_file {
    u8   magic[8];          /* "PBCFG01\0" */
    u32  format_ver;
    u32  flags;
    u64  seq;
    u32  entry_count;
    u32  reserved;
    char fixed_pin[8];      /* Persistent 4-digit ASCII PIN (default "6700") */
    char remote_ui_base[128]; /* Optional remote static CDN base URL */
    struct pb_config_entry entries[PB_MAX_APPS];
    u32  crc32;
    u32  pad;
};
_Static_assert(sizeof(struct pb_config_file) == 1328, "pb_config_file size");

/* 9. Crash Watchdog Pending Record (/setting/pb/pending.log) */
struct pb_pending_file {
    u8   magic[8];          /* "PBPND01\0" */
    u32  format_ver;
    u32  state;
    u64  boot_gen;
    u32  core_crash_streak;
    u32  checkpoint;       /* Last app-defined checkpoint, zero for older producers */
    char app_id[32];
    char phase_id[24];
    u64  pkg_sha_lo;
    u8   reserved2[24];
    u32  crc32;
    u32  pad;
};
_Static_assert(sizeof(struct pb_pending_file) == 128, "pb_pending_file size");

/* 10. L1 Stage 1 Hardware Watchdog Record (/setting/pb/l1_streak) */
struct pb_l1_watchdog {
    u8  magic[8];           /* "PBL1WD01" */
    u32 streak;
    u32 active_core_tries;
    u64 last_boot_gen;
    u32 crc32;
    u32 pad;
};
_Static_assert(sizeof(struct pb_l1_watchdog) == 32, "pb_l1_watchdog size");

/* 11. Dual-Slot Self-Updatable Core State (/setting/pb/core/state.bin) */
struct pb_core_slot_state {
    u8   magic[8];          /* "PBCST01\0" */
    u32  version;           /* 1 */
    u32  pending_status;    /* 0=NONE, 1=STAGED, 2=FAILED_ROLLED_BACK */
    u32  pending_tries;     /* incremented to 1 BEFORE jumping to pending.a1 */
    u32  active_source;     /* 0=builtin, 1=confirmed.a1, 2=pending.a1 (trial) */
    u64  confirmed_ver;
    u32  confirmed_bytes;
    u32  pending_bytes;
    u64  pending_ver;
    u64  failed_ver;
    u8   confirmed_sha256[32];
    u8   pending_sha256[32];
    u32  crc32;
    u32  pad;
};
_Static_assert(sizeof(struct pb_core_slot_state) == 128, "pb_core_slot_state size");

/* Legacy single-slot metadata & hot-reload offline Web UI metadata (64 bytes) */
struct pb_core_slot_meta {
    u8  magic[8];           /* "PBCORE01" or "PBSHEL01" */
    u64 version_code;
    u32 bytes;
    u32 reserved;
    u8  sha256[32];
    u32 crc32;
    u32 pad;
};
_Static_assert(sizeof(struct pb_core_slot_meta) == 64, "pb_core_slot_meta size");

/* 12. Structured Boot Log (/setting/pb/boot.log & a1_boot_context + 416) */
struct pb_log_record {
    char app_id[32];
    char phase_id[24];
    u32  order_seq;
    u32  attempts;
    i64  status;
    u64  detail;
    u64  elapsed_ns;
    u32  event_kind;
    u32  band;
};
_Static_assert(sizeof(struct pb_log_record) == 96, "pb_log_record size");

struct pb_boot_log {
    u8  magic[8];           /* "PBLOG01\0" */
    u32 version;
    u32 safe_mode;
    u64 boot_gen;
    u64 schedule_version;
    u32 boot_kind;
    u32 config_flags;
    u32 apps_discovered;
    u32 apps_rejected;
    u32 apps_quarantined;
    u32 phases_planned;
    u32 phases_ok;
    u32 phases_retried;
    u32 phases_failed;
    u32 phases_blocked;
    u32 record_count;
    u32 manual_ops;
    u64 t_entry_ns;
    u64 t_done_ns;
    u64 base_caps_mask;
    i64 last_error;
    u64 sched_source;
    u64 interrupted_checkpoint; /* Recovered from the previous pending phase */
    struct pb_log_record records[PB_MAX_LOG_RECORDS];
};
_Static_assert(sizeof(struct pb_boot_log) == 3200, "pb_boot_log size");

#define PB_CTX_LOG_OFFSET   416u
_Static_assert(PB_CTX_LOG_OFFSET + sizeof(struct pb_boot_log) <= 4032u,
               "pb_boot_log must not overlap APROOFW1 diag at +4032");

#endif /* PB_FORMAT_H */
