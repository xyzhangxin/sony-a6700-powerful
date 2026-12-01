#ifndef CUSTOM_SOUND_PLAYBACK_H
#define CUSTOM_SOUND_PLAYBACK_H

#include "custom_sound_dmm_preflight.h"
#include "custom_sound_slots.h"
#include "custom_sound_worker.h"
#include "custom_sound_native_adapter.h"
#include "custom_sound_scheduler.h"
#include "custom_sound_menu_worker.h"

#define CSND_PLAYBACK_TABLE_BYTES 40u
#define CSND_PLAYBACK_ADF_COMMAND UINT32_C(0x92840747)
#define CSND_PLAYBACK_CP_TABLE_BYTES (8u + 20u * 40u)
#define CSND_PLAYBACK_CP_TABLE_VA UINT32_C(0x11fe6d8)

/* The FL23 startup journal stores the boot generation above its two flags. */
#define CSND_PIN_CP_READY UINT64_C(2)

static inline uint64_t csnd_pin_boot_epoch(const uint64_t *ready) {
    uint64_t journal = __atomic_load_n(ready, __ATOMIC_ACQUIRE);
    return (journal & CSND_PIN_CP_READY) ? journal >> 2 : 0;
}

/* CONFIRMED requires a request-correlated native completion. REJECTED means
 * the operation definitely did not take effect and no request is outstanding.
 * A nonzero native status alone does not establish that nothing changed.
 * An ACK timeout, ambiguous send, stale reply or cleanup failure is UNKNOWN.
 * The transport must serialize this controller with all other kind-3 writers. */
typedef enum {
    CSND_PLAYBACK_IO_CONFIRMED,
    CSND_PLAYBACK_IO_REJECTED,
    CSND_PLAYBACK_IO_UNKNOWN,
    /* Only for a completed verification read that still shows an active
     * descriptor after the disable ACK. A follow-up read is safe. */
    CSND_PLAYBACK_IO_CLEAR_PENDING
} CsndPlaybackIo;

typedef enum {
    CSND_PLAYBACK_FACTORY,
    CSND_PLAYBACK_CUSTOM,
    CSND_PLAYBACK_SILENT
} CsndPlaybackSelection;

typedef struct {
    uint64_t bus_address;
    uint32_t bytes;
    uint32_t generation;
    uint32_t handle;
    int referenced;
} CsndPlaybackBuffer;

typedef struct CsndPlaybackOps {
    void *context;
    /* Optional native exclusion for menu-only, single-shot testing.
     * Without it drain still reads live state before each table change. */
    CsndPlaybackIo (*gate)(void *context, int blocked);
    /* Confirm that previously accepted kind-3 requests have finished while
     * their table entry still exists. Disabling the table is NOT a stop ACK. */
    CsndPlaybackIo (*drain)(void *context, uint32_t generation);
    CsndPlaybackIo (*set_table)(void *context, uint32_t command,
                                const uint8_t packet[CSND_PLAYBACK_TABLE_BYTES]);
    CsndPlaybackIo (*release)(void *context, uint32_t handle);
    /* Independently observe the effective table after the command reply.
     * Confirm only the requested address and extent, or a cleared entry.
     * CLEAR_PENDING permits bounded readback after a disable command. */
    CsndPlaybackIo (*verify_table)(void *context, uint64_t address, uint32_t bytes);
} CsndPlaybackOps;

typedef struct CsndPlayback {
    CsndPlaybackOps ops;
    CsndPlaybackBuffer factory;
    CsndPlaybackBuffer slots[CSND_SLOT_COUNT];
    CsndPlaybackSelection route;
    uint32_t slot;
    int initialized;
    int gate_held; /* A serialized switch is open, with a native gate if supplied. */
    /* Pins all resources after an uncertain side effect. No implicit retry,
     * rollback, reinitialization or free is allowed to erase this state. */
    int unresolved;
} CsndPlayback;

/* The runtime supplies the measured A6700 2.00 appFw transport entry. The
 * binder checks its complete 672-byte body before constructing a call target. */
typedef struct {
    void (*exchange)(uint32_t, const uint8_t *, uint32_t, uint8_t *, uint32_t);
    int unresolved;
    uint8_t reply[12];
} CsndPlaybackAdf;

int csnd_playback_adf_bind(CsndPlaybackAdf *adf, CsndDmmExecutable transport);
/* Use only from the serialized native worker. The vendor exchange receives on
 * its private queue and copies the configured length without reporting actual
 * message size or cleanup. CONFIRMED means the copied bytes match the expected
 * completion. The controller still verifies the table independently. */
CsndPlaybackIo csnd_playback_adf_set_table(void *context, uint32_t command,
                         const uint8_t packet[CSND_PLAYBACK_TABLE_BYTES]);

/* Serialized worker adapter with bounded receive and exact message length.
 * The owner supplies verified OSAL functions and its native subsystem ID.
 * A nonzero retained_queue is quarantined after an uncertain send or receive
 * and must not be reused until the outstanding request is reconciled. */
typedef struct {
    const CsndDmmOsal *osal;
    uint16_t subsystem_id;
    uint32_t retained_queue;
    int unresolved;
} CsndPlaybackAdfQueue;

CsndPlaybackIo csnd_playback_adf_queue_set_table(void *context, uint32_t command,
                         const uint8_t packet[CSND_PLAYBACK_TABLE_BYTES]);

enum {
    CSND_PLAYBACK_OK,
    CSND_PLAYBACK_INVALID,
    CSND_PLAYBACK_BUSY,
    CSND_PLAYBACK_REJECTED,
    CSND_PLAYBACK_UNRESOLVED
};

/* Zero-initialize once. The factory descriptor must come from the matched
 * running firmware, not a host fixture or a guessed AP virtual address. */
int csnd_playback_init(CsndPlayback *playback, CsndPlaybackOps ops,
                        uint64_t factory_bus_address, uint32_t factory_bytes);
/* Admit a buffer owned by the current runtime session after its encoded
 * bytes have been written successfully. Does not register or select it. */
int csnd_playback_stage(CsndPlayback *playback, uint32_t slot,
                         const CsndDmmAllocation *allocation, uint32_t bytes,
                         uint32_t generation);
int csnd_playback_select(CsndPlayback *playback, CsndPlaybackSelection route,
                          uint32_t slot, uint32_t generation);
/* Also verify the live table when the requested route equals the cached one. */
int csnd_playback_select_verified(CsndPlayback *playback, CsndPlaybackSelection route,
                                   uint32_t slot, uint32_t generation);
/* For cold startup: verify the controller's initial route under the gate
 * before applying the saved selection. This does not rewrite settings. */
int csnd_playback_restore_saved(CsndPlayback *playback, uint32_t slot, uint32_t generation);
int csnd_playback_retire(CsndPlayback *playback, uint32_t slot, uint32_t generation);
/* Exact A6700 2.00 AP table serializer wire format. Address ownership and
 * complete CP range checks belong to init/stage, not this pure encoder. */
int csnd_playback_encode_table(uint64_t bus_address, uint32_t bytes, int enabled,
                                uint8_t packet[CSND_PLAYBACK_TABLE_BYTES]);
/* Validate a fresh, coherent A6700 2.00 CP table snapshot from independent
 * readback while kind-3 starts and other table writers are excluded.
 * Address and bytes both zero require no effective kind-3 descriptor. */
CsndPlaybackIo csnd_playback_check_cp_table(const uint8_t *snapshot, size_t snapshot_bytes,
                                             uint64_t address, uint32_t bytes);

typedef struct CsndPlaybackCpReader {
    void *context;
    /* Read the given CP virtual address from the running A6700 2.00. A
     * confirmed result requires fresh bytes and a completed transfer. */
    CsndPlaybackIo (*read)(void *context, uint32_t cp_va, uint8_t *data,
                           size_t capacity, size_t *actual);
} CsndPlaybackCpReader;

/* CsndPlaybackOps.verify_table adapter. Call with the playback gate held
 * and all other table writers excluded. A partial read or malformed table
 * leaves the switch unresolved. */
CsndPlaybackIo csnd_playback_verify_cp_table(void *context, uint64_t address, uint32_t bytes);
/* Discover the genuine factory descriptor and verify its complete audio.
 * The runtime must hold the gate and exclude table and buffer writers for
 * both reads. No memory is written and no ownership is transferred. */
CsndPlaybackIo csnd_playback_read_factory(CsndPlaybackCpReader *reader, CsndPlaybackBuffer *factory);
typedef struct {
    CsndPlaybackBuffer buffer;
    uint8_t encoded_sha256[32];
} CsndPlaybackSlotInput;

/* Inline record copied into CP-owned, immutable storage before publication.
 * A zero buffer denotes the original sound for this startup generation. */
typedef struct CsndPinSlot {
    uint64_t boot_generation;
    uint64_t bus_address;
    uint32_t bytes;
    uint32_t cp_address;
} CsndPinSlot;

_Static_assert(sizeof(CsndPinSlot) == 24, "Unexpected native Pin record layout");

typedef struct {
    CsndPinSlot record;
    uint32_t handle;
    uint32_t generation;
} CsndVerifiedPinSlot;

/* Every published slice remains owned for the life of this CP instance. */
typedef struct {
    const uint64_t *ready;
    uint64_t epoch;
    CsndVerifiedPinSlot slots[CSND_SLOT_COUNT];
    int (*publish)(void *, const CsndPinSlot *, uint32_t);
    void *context;
    int unresolved;
} CsndPinPlayback;

CsndPlaybackIo csnd_playback_prepare_pin_slot(CsndPlaybackCpReader *, const CsndPlaybackSlotInput *,
                                             uint64_t, uint8_t *, size_t, CsndPinSlot *);

/* Verify and stage an unselected slot without touching the current route. */
int csnd_playback_stage_verified(CsndPlayback *, CsndPlaybackCpReader *,
                                  const CsndPlaybackSlotInput *, uint8_t *, size_t);

/* scratch is disjoint from the slot descriptors and used for independent
 * CP readback before a staged slot can become selectable. A custom startup
 * route requires a gate covering new sound requests and competing writers. */
int csnd_playback_start_verified(CsndPlayback *playback, const CsndPlaybackOps *ops,
                                  CsndPlaybackCpReader *reader,
                                  const CsndPlaybackSlotInput slots[CSND_SLOT_COUNT],
                                  uint8_t *scratch, size_t scratch_capacity,
                                  uint32_t slot, uint32_t generation);

typedef struct {
    int playback_status;
    int worker_status;
    int rollback_attempted;
    int rollback_status;
    int committed;
} CsndPlaybackSelectionResult;

/* Private worker transaction. A successful begin leaves the gate held.
 * Rollback uses that same gate, and end permits new playback requests. */
int csnd_playback_begin_selection(CsndPlayback *playback, CsndPlaybackSelection route,
                                  uint32_t slot, uint32_t generation);
int csnd_playback_rollback_selection(CsndPlayback *playback, CsndPlaybackSelection route,
                                     uint32_t slot, uint32_t generation);
int csnd_playback_end_selection(CsndPlayback *playback);

/* Execute one queued selection in the same serialized native worker context.
 * Runtime selection is acknowledged before publishing selection.bin. The
 * gate stays held through publication and any rollback. An unknown resume
 * can leave the new selection saved while the menu reports a failure.
 * The caller must have staged the same session's successfully written DMM
 * allocations and prepared worker generations. This entry is for the normal
 * electronic-shutter sound route; global mute/native shutter policy remains
 * the caller's responsibility. It does not install itself in the old stage. */
int csnd_playback_worker_select(CsndPlayback *playback, CsndWorker *worker,
                                 const CsndWorkerOps *ops, uint8_t *staging,
                                 size_t capacity, CsndPlaybackSelectionResult *result);

/* Opt-in selection-only session. Bind after cold-load with reconciled
 * controller and worker selections. Ownership stays with the caller;
 * other operation types cannot use legacy callbacks after this binding. */
int csnd_playback_bind_selection(CsndNativeSession *session, CsndPlayback *playback);
int csnd_playback_bind_pin_selection(CsndNativeSession *session, CsndPinPlayback *playback);

/* Consume a completed bound selection only on its original menu ticket.
 * This is called by the serialized dispatcher after execute has returned. */
int csnd_playback_finish_selection(CsndNativeScheduler *scheduler,
                                    CsndMenuWorkerQueue *queue, uint32_t ticket);

#endif
