#ifndef CUSTOM_SOUND_REAL_HOST_H
#define CUSTOM_SOUND_REAL_HOST_H

#include "custom_sound_runtime_host.h"

#define CSND_REAL_HOST_ABI 2u
#ifndef CSND_REAL_SLOT_COUNT
#define CSND_REAL_SLOT_COUNT 1u
#endif
_Static_assert(CSND_REAL_SLOT_COUNT == 1u || CSND_REAL_SLOT_COUNT == CSND_SLOT_COUNT, "slot build mode");
struct a1_boot_context;
struct CsndRealHostApi;
struct CsndA6700HostServices;

/* The injector supplies measured native services, or links a platform source
 * defining csnd_real_host_platform_bind into this same A1 image. No callback
 * may refer to the temporary flat stage or to stack storage. */
typedef struct {
    uint32_t abi, bytes;
    void *context;
    void *manager;
    void (*register_job)(void *, void *, uint32_t, uint32_t, uint32_t);
    const void *(*find_job)(void *, uint32_t);
    CsndDmmOps dmm;
    /* Independent observations use audio.context. Native gate and paused
     * observation may both be absent for a menu-only first test. */
    CsndPlaybackOps audio;
    CsndPlaybackCpReader reader;
    int (*read_paused)(void *, int *);
    int (*read_playing)(void *, uint32_t, int *);
    CsndPlaybackGuiQueue gui_queue;
    /* Retain covers native contexts AND this loaded A1 image. Release must
     * not unmap executing code. The FL23 wrapper keeps the image mapped for
     * this first test, including failures with an uncertain outcome. */
    void *(*retain)(void *, CsndRuntimeHost *);
    void (*release)(void *, void *);
    /* Publish the configured default/custom-slot range, and route native selection and GUI
     * events through api->confirm and api->gui_event. No reentry in publish. */
    int (*publish)(void *, const struct CsndRealHostApi *, const CsndCapabilityResult *);
    int (*read_menu_published)(void *, int *);
    int (*quiesce)(void *);
    void (*refresh)(void *, uint32_t committed_selection);
    /* Same completion observation contract as CsndRuntimeServices. */
    int (*read_startup_ready)(void *, int *);
} CsndRealHostBindings;

typedef struct {
    uint32_t abi, bytes;
    struct a1_boot_context *boot;
    const CsndRealHostBindings *bindings;
    /* Optional extension. Give either bindings or A6700 services. A pending
     * menu registration can be resumed on the same boot page with bind(). */
    const struct CsndA6700HostServices *a6700;
    /* Experimental A6700 ten-slot startup. Borrow the current App's aligned
     * FL23 readiness journal for the lifetime of the CP owner. */
    const uint64_t *pin_ready;
} CsndRealHostRequest;

#define CSND_REAL_HOST_REQUEST_V1_BYTES offsetof(CsndRealHostRequest, a6700)
#define CSND_REAL_HOST_REQUEST_V2_BYTES offsetof(CsndRealHostRequest, pin_ready)

/* This stage's optional inputs, written by its owning application before
 * dispatch. The service record must be readable for the duration of bind. */
#define CSND_A6700_BOOT_SERVICES_INDEX 11u
#define CSND_A6700_BOOT_SERVICES_TAG_INDEX 12u
#define CSND_A6700_BOOT_SERVICES_TAG UINT64_C(0x43534e4441373032)

typedef struct {
    int status;
    uint32_t state;
    uint32_t startup_ready;
    uint32_t reserved;
    uint32_t selection;
    uint32_t owned;
    uint32_t bindings_ready;
} CsndRealHostReport;

typedef struct CsndRealHostApi {
    uint32_t abi, bytes;
    const char *action_id;
    uint64_t earliest_boot_ms; /* 0: wait for the startup owner, not a timer. */
    const struct CsndRealHostApi *(*bind)(const CsndRealHostRequest *);
    int (*poll)(void);
    int (*confirm)(uint32_t);
    int (*gui_event)(const void *, size_t);
    int (*stop)(void);
    const CsndRealHostReport *report;
} CsndRealHostApi;

/* Load with the existing FL23 A1 loader. NULL means invalid input;
 * otherwise keep the image mapped and inspect report->status. Once
 * bindings_ready is set, BUSY permits poll on the same serialized worker.
 * Without bindings or A6700 services the unbound API reports INVALID.
 * With A6700 services, bind can wait for native startup and menu callbacks.
 * Pin startup waits for the current CP receipt and binds its own selection
 * executor before publishing the native menu callbacks.
 * The application can call api->bind(request) again on the same boot page.
 * Input structs are copied; boot must be the process-lifetime FL23 page.
 * The caller pins all borrowed bindings until successful stop. */
const CsndRealHostApi *csnd_real_host_entry(const CsndRealHostRequest *);

/* Optional co-linked platform source, enabled by --platform-source. Return
 * zero only after filling every mandatory native binding. */
int csnd_real_host_platform_bind(struct a1_boot_context *, CsndRealHostBindings *);

#endif
