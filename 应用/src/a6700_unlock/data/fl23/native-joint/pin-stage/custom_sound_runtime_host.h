#ifndef CUSTOM_SOUND_RUNTIME_HOST_H
#define CUSTOM_SOUND_RUNTIME_HOST_H

#include "custom_sound_capability.h"
#include "custom_sound_playback.h"

#define CSND_BOOT_ACTION_ID "custom_shutter_sound"

typedef enum {
    CSND_HOST_WAITING,
    CSND_HOST_PREPARED,
    CSND_HOST_RUNNING,
    CSND_HOST_STOPPING,
    CSND_HOST_STOPPED,
    CSND_HOST_UNCERTAIN,
    CSND_HOST_AUDIO_READY,
    CSND_HOST_PIN_SLOTS_READY
} CsndHostState;

struct CsndRuntimeHost;

typedef struct {
    const CsndCapabilityResult *(*entry)(const CsndCapabilityConfig *);
    CsndCapabilityConfig capability;
    CsndPlaybackOps audio;
    CsndPlaybackCpReader reader;
    void *context;
    /* Observe the startup owner's completion signal for this boot. Return 0
     * and write 0 while pending or 1 after successful completion. A nonzero
     * return means the observation failed. */
    int (*read_startup_ready)(void *, int *);
    /* Acquire an ownership token covering the host, module and all callback
     * code and contexts. NULL means no ownership was acquired. The caller
     * must keep the host storage and executing host code alive until each
     * host call returns, including a stop that releases this token. */
    void *(*retain)(void *, struct CsndRuntimeHost *);
    void (*release)(void *, void *);
    /* Independent observations. On success write exactly 0 or 1.
     * Audio observations receive audio.context. Menu uses context. */
    int (*read_paused)(void *, int *);
    int (*read_playing)(void *, uint32_t, int *);
    int (*read_menu_published)(void *, int *);
    /* Optional retirement notification for a GUI that polls published tickets
     * from its own event loop. Queue-backed callers leave this NULL. */
    void (*notify_gui)(void *, uint32_t);
    /* Nonblocking model queue. The capability retains the ticket when a
     * post fails so the GUI can recover it through csnd_runtime_complete. */
    CsndPlaybackGuiQueue gui_queue;
    const void *(*find_job)(void *, uint32_t);
    /* 0 publishes menu and GUI event callbacks, 1 publishes none, otherwise
     * the outcome is uncertain.
     * Must not call back into the host before start returns. */
    int (*publish)(void *, const CsndCapabilityResult *);
    /* 0 withdraws all callbacks and drains users, 1 makes no change.
     * Must also succeed when publication was rejected or already withdrawn. */
    int (*quiesce)(void *);
    /* Optional pair for default and imported-slot menus. Use csnd_menu_confirm_first_test
     * from the same menu instance as entry. It only enqueues work.
     * Refresh receives the committed choice, after completion, on the GUI
     * thread. Both callbacks are covered by the ownership token. */
    int (*confirm_first_test)(uint32_t);
    void (*refresh_first_test)(void *, uint32_t);
    /* Optional GUI readiness separate from startup/audio readiness. */
    int (*read_menu_ready)(void *, int *);
    /* Opt-in Pin startup. Once the verified slots and native callbacks are
     * ready, the same menu serves the Pin selection executor. */
    int (*start_saved_pin)(const CsndCapabilityResult *);
} CsndRuntimeServices;

typedef struct CsndRuntimeHost {
    CsndHostState state;
    const CsndCapabilityResult *module;
    CsndPlayback playback;
    CsndRuntimeServices services;
    CsndPlaybackOps observed_audio;
    void *ownership;
} CsndRuntimeHost;

/* Zero-initialize the host. A retained owner keeps the host, module and
 * callback contexts alive from the first start attempt until STOPPED. Call on a
 * serialized worker after settings, audio and GUI services are ready.
 * Serialize calls to start/stop with delivery of menu and GUI callbacks.
 * If publication is rejected and cleanup is busy, retry stop. */
int csnd_runtime_start(CsndRuntimeHost *, const CsndRuntimeServices *);
int csnd_runtime_stop(CsndRuntimeHost *);

/* Poll on the serialized worker. Elapsed time is ignored and is retained for
 * callers using the existing action signature. Pass NULL until services are
 * available. BUSY allows a later poll
 * on the same host state. A STOPPING host needs an explicit stop retry
 * instead of another startup attempt. The worker must not block boot. */
int csnd_runtime_boot_poll(CsndRuntimeHost *, uint64_t boot_elapsed_ms,
                           const CsndRuntimeServices *);

typedef struct {
    const char *id;
    uint64_t earliest_boot_ms; /* 0: gated by startup completion. */
    int (*poll)(CsndRuntimeHost *, uint64_t, const CsndRuntimeServices *);
} CsndRuntimeBootAction;

/* The service owner keeps the host and module alive after this action returns. */
extern const CsndRuntimeBootAction csnd_runtime_boot_action;

/* GUI thread only, after the selection callback returns. A zero ticket means
 * the next GUI event should check for a pending completion. Refresh callbacks
 * must not reenter the host or stop it. */
int csnd_runtime_complete(CsndRuntimeHost *, uint32_t ticket, void (*refresh)(void *), void *);

/* GUI thread, after the selection callback returns. On other events this
 * also checks the pending ticket so a missed wake cannot strand a selection.
 * Return 1 for a private completion event, 0 to continue normal dispatch. */
int csnd_runtime_gui_event(CsndRuntimeHost *, const void *, size_t,
                           void (*refresh)(void *), void *);

/* GUI thread. Both use the existing host lifecycle and completion queue.
 * Confirmation accepts 0 (factory) and 1 (slot 1). */
int csnd_runtime_confirm_first_test(CsndRuntimeHost *, uint32_t selection);
int csnd_runtime_first_test_event(CsndRuntimeHost *, const void *, size_t);

#endif
