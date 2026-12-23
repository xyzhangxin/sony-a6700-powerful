#ifndef CUSTOM_SOUND_CAPABILITY_H
#define CUSTOM_SOUND_CAPABILITY_H

#include <stddef.h>
#include <stdint.h>
#include "custom_sound_dmm.h"
#include "custom_sound_menu.h"
#include "custom_sound_menu_worker.h"
#include "custom_sound_native_adapter.h"
#include "custom_sound_scheduler.h"
#include "custom_sound_storage.h"

#define CSND_CAPABILITY_MAGIC 0x43414e44u
#define CSND_CAPABILITY_SCHEMA 1u
#define CSND_CAPABILITY_PLAYBACK_SCHEMA 2u

struct CsndPlayback;
struct CsndPlaybackOps;
struct CsndPlaybackCpReader;
struct CsndPinSlot;

typedef struct {
    int (*allocate)(uint32_t queue, void **message, uint32_t bytes, uint32_t wait);
    void (*set_source)(void *message, uint32_t source);
    /* Zero transfers ownership. Failure must leave the message owned by the
     * caller so it can be freed. Bind only a backend with this contract. */
    int (*send)(uint32_t queue, void *message);
    int (*free_unsent)(uint32_t queue, void *message);
} CsndPlaybackGuiQueue;

typedef uint32_t (*CsndPlaybackGuiDispatch)(void *loop, void *envelope, void *screen);

typedef struct {
    uintptr_t controller_vtable;
    uintptr_t presenter_vtable;
    uint32_t (*current_parent)(void);
    void (*refresh)(void *presenter, unsigned int mode);
} CsndPlaybackPresenter;

typedef struct {
    uint32_t magic;
    uint32_t schema;
    uint32_t first_session;
    uint32_t cold_load_mode; /* Schema 2 opts into the single-slot first test. */
    void *manager;
    void (*register_job)(void *manager, void *job, uint32_t task,
                         uint32_t flags, uint32_t mode);
    CsndStorageOps storage;
    CsndDmmOps dmm;
} CsndCapabilityConfig;

typedef struct CsndCapabilityResult {
    uint32_t magic;
    uint32_t schema;
    uint32_t status;
    uint32_t phase;
    uint32_t ready;
    uint32_t selection;
    uint32_t volume;
    uint32_t imported_mask;
    uint32_t active_generation;
    uint32_t names_published;
    uintptr_t menu;
    uintptr_t queue;
    uintptr_t worker;
    uintptr_t bridge;
    uintptr_t scheduler;
    uintptr_t session;
    /* Present only when config/result schema is PLAYBACK_SCHEMA. Schema 1
     * callers consume the original 88-byte result. */
    int (*bind_playback)(const struct CsndCapabilityResult *, struct CsndPlayback *);
    int (*finish_playback)(const struct CsndCapabilityResult *, uint32_t);
    /* quiesce returns 0 after withdrawing all published callbacks and waiting
     * for their users, 1 if it made no change, any other value if uncertain. */
    int (*stop_playback)(const struct CsndCapabilityResult *, int (*quiesce)(void *), void *);
    uint32_t playback_quiesced;
    uint32_t playback_stopped;
    /* Addresses of csnd_playback_adf_bind / csnd_playback_adf_set_table.
     * Their signatures are declared in custom_sound_playback.h. */
    uintptr_t adf_bind;
    uintptr_t adf_set_table;
    /* csnd_playback_verify_cp_table, declared in custom_sound_playback.h. */
    uintptr_t verify_cp_table;
    /* csnd_playback_adf_queue_set_table, declared in custom_sound_playback.h. */
    uintptr_t adf_queue_set_table;
    /* csnd_playback_read_factory, declared in custom_sound_playback.h. */
    uintptr_t read_factory;
    /* Verify factory audio and the encoded bytes of this session's slots,
     * then restore the saved route under one exclusion interval. The caller
     * owns playback. */
    int (*start_playback)(const struct CsndCapabilityResult *, struct CsndPlayback *,
                          const struct CsndPlaybackOps *, struct CsndPlaybackCpReader *);
    /* The serialized dispatcher publishes once after its last use of the job.
     * The host posts the ticket to the GUI queue after publication succeeds.
     * The host serializes startup and shutdown with both dispatchers. */
    int (*publish_playback_completion)(const struct CsndCapabilityResult *, uint32_t);
    /* Only the GUI thread consumes, after the selection callback returns.
     * Refresh runs after applying the result, including on rejection or
     * cancellation. A failed post can be retried with the same ticket. */
    int (*consume_playback_completion)(const struct CsndCapabilityResult *, uint32_t,
                                       void (*refresh)(void *), void *);
    /* Optional native job handoff. Bind once before starting playback.
     * The notifier may run under native manager locks. It must only enqueue
     * asynchronously, with no reentry, blocking, or access to the job.
     * The GUI consumes after the original selection callback returns.
     * find_job is the manager's synchronized lookup of active and queued
     * tasks. Consumption defers while it still finds this private job. */
    int (*bind_playback_notifier)(const struct CsndCapabilityResult *,
                                   void (*notify)(void *, uint32_t), void *,
                                   const void *(*find_job)(void *, uint32_t));
    /* Allows the GUI host to recover a missed notification without replaying
     * the selection. The returned ticket has the same consumption rules. */
    uint32_t (*pending_playback_completion)(const struct CsndCapabilityResult *);
    /* Binds the same notifier to the model queue. Callbacks must be safe
     * under the manager lock. The GUI intercepts this private event before
     * native dispatch. */
    int (*bind_playback_gui_queue)(const struct CsndCapabilityResult *, const CsndPlaybackGuiQueue *,
                                    const void *(*find_job)(void *, uint32_t));
    /* Returns 1 for a recognized event, including stale or early tickets,
     * and 0 so unrelated events can continue through native dispatch. */
    int (*handle_playback_gui_event)(const struct CsndCapabilityResult *, const void *, size_t,
                                      void (*refresh)(void *), void *);
    /* Bind before startup. Refresh resolves the currently live sound options
     * presenter on the GUI thread, and may do nothing if it is not visible.
     * The host withdraws this dispatch callback before stopping playback. */
    int (*bind_playback_gui_dispatch)(const struct CsndCapabilityResult *, CsndPlaybackGuiDispatch,
                                       void (*refresh)(void *), void *);
    CsndPlaybackGuiDispatch dispatch_playback_gui_event;
    /* Use the matched firmware's live GUI objects. The parent callback reads
     * the current native menu model under its own read synchronization. */
    int (*bind_playback_presenter)(const struct CsndCapabilityResult *, CsndPlaybackGuiDispatch,
                                    const CsndPlaybackPresenter *);
    /* Serialized startup worker, before the menu is published. BUSY means
     * one slot was handled and the caller should yield before the next. */
    int (*prepare_remaining_slots)(const struct CsndCapabilityResult *, struct CsndPlaybackCpReader *);
} CsndCapabilityResult;

/* Schema 2 is invoked by the caller's serialized native worker. It cold-loads
 * inline before menu publication. Subsequent selections use register_job. */
const CsndCapabilityResult *csnd_capability_entry(
    const CsndCapabilityConfig *config);

/* Bind the same session's playback controller after cold-load and before
 * publishing callbacks. The call verifies the initial table and restores the
 * saved route. Only success enables selection. A CSND_WORKER_ACTIVATE result
 * pins the module, controller and allocations for reconciliation. */
int csnd_capability_bind_playback(const CsndCapabilityResult *result,
                                  struct CsndPlayback *playback);
int csnd_capability_start_playback(const CsndCapabilityResult *result,
                                   struct CsndPlayback *playback,
                                   const struct CsndPlaybackOps *ops,
                                   struct CsndPlaybackCpReader *reader);
/* Serialized boot worker entry. The publisher must copy the record, bind
 * its allocation handle, and confirm this boot's CP activation. The handle
 * is zero for original sound. It returns a CsndPlaybackIo value.
 * An accepted or uncertain custom publication retains the DMM owner until
 * a later verified CP/AIP ownership handoff. */
int csnd_capability_publish_boot_pin(const CsndCapabilityResult *, struct CsndPlaybackCpReader *,
                                    const uint64_t *ready,
                                    int (*publish)(void *, const struct CsndPinSlot *, uint32_t handle),
                                    void *context);
/* Legacy single-threaded completion. Do not mix with the GUI handoff API. */
int csnd_capability_finish_playback(const CsndCapabilityResult *result, uint32_t ticket);
/* The runtime owner calls this from its serialized worker. Success permits
 * unloading this module after the function returns. Saved selection persists. */
int csnd_capability_stop_playback(const CsndCapabilityResult *result,
                                  int (*quiesce)(void *), void *context);

#endif
