#ifndef CUSTOM_SOUND_A6700_UI_H
#define CUSTOM_SOUND_A6700_UI_H

#include "custom_sound_real_host.h"

typedef struct {
    uint32_t (*get)(void);
    void (*set)(uint32_t ordinal);
    void (*confirm)(uint32_t leaf);
    uint32_t (*inhibit)(void);
    uint32_t (*after_event)(void *);
} CsndA6700UiHooks;

typedef struct CsndA6700HostServices {
    uintptr_t app_bias;
    void *manager;
    CsndDmmVendorImages mapped;
    CsndDmmVendorImages reference;
    void *lifetime_context;
    void *(*retain)(void *, CsndRuntimeHost *);
    void (*release)(void *, void *);
    /* Return the startup owner's result for this boot. The host separately
     * checks the FL23 critical-thread census and live menu callbacks. */
    int (*read_startup_ready)(void *, int *);
} CsndA6700HostServices;

/* Loader-owned image lifetime, independent of the existing boot page.
 * Pass the exact base/extent returned by the verified A1 loader on its
 * serialized owner. The interval must contain this co-linked code, state,
 * token and embedded references. Repeating the same pin is allowed; changing
 * it is refused for the life of this image, including after release.
 * Pinning does not publish callbacks, start playback, or authorize unmapping.
 * The caller still pins the actual mapping until verified retirement/reboot. */
int csnd_a6700_platform_pin_owner(uintptr_t base, size_t bytes);
const CsndA6700HostServices *csnd_a6700_platform_services(struct a1_boot_context *);

/* The application supplies its live manager, measured executable mappings,
 * original library references and process-lifetime ownership callbacks.
 * Call once on the serialized host worker. This prepares request.bindings
 * without starting playback or changing firmware or menu descriptors. */
int csnd_a6700_prepare_host_bindings(const CsndA6700HostServices *,
                                    CsndRealHostBindings *);
int csnd_a6700_ui_ready(void);

/* Configure BEFORE injecting the descriptor pointers and GUI trampoline.
 * app_bias and osal_base are measured runtime mappings; manager is the real
 * native manager. This fills only UI/scheduler fields, preserving the caller's
 * audio, CP reader, DMM and lifetime callbacks and their contexts.
 * Exact hook locations/bytes are checked by publish, independently of binding.
 * quiesce refuses success until the injector restores the original hooks and
 * all active callbacks have returned. No code is written by this binder. */
int csnd_a6700_ui_bind(uintptr_t app_bias, uintptr_t osal_base, void *manager,
                       CsndRealHostBindings *bindings);
const CsndA6700UiHooks *csnd_a6700_ui_hooks(void);
int csnd_a6700_ui_validate_images(uintptr_t app_bias, uintptr_t osal_base);
int csnd_a6700_bind_audio_observer(CsndRealHostBindings *bindings);
int csnd_a6700_bind_cp_reader(CsndRealHostBindings *bindings);
int csnd_a6700_bind_table_transport(uintptr_t app_bias, CsndRealHostBindings *bindings);
/* Bind the independently owned slot allocator, DMA reader and correlated release before table
 * transport and audio observation. The native owner serializes these calls
 * and pins the image and mappings after any unconfirmed DMM operation. */
int csnd_a6700_bind_dmm(const CsndDmmVendorImages *mapped, const CsndDmmVendorImages *reference,
                       CsndRealHostBindings *bindings);

typedef struct {
    uint64_t boot_generation;
    uint32_t parent_handle;
    uint32_t slice_offset;
    uint32_t bytes;
    uint32_t reserved;
} CsndA6700PinOwner;

_Static_assert(sizeof(CsndA6700PinOwner) == 24, "Unexpected Pin owner layout");

/* Normalize a Pin publication from the serialized capability owner. This
 * only reads AP ownership. CP must resolve the handle in its live DMM pool
 * for the same boot before publishing a playback pointer. */
int csnd_a6700_dmm_pin_owner(const CsndPinSlot *, uint32_t token, CsndA6700PinOwner *);

/* Set once before the first ten-slot allocation, on the serialized startup
 * worker. The coordinator retains the readiness word for the host lifetime. */
int csnd_a6700_dmm_configure_pin_boot(const uint64_t *ready);
/* Serialized startup entry after the capability prepares its saved slot. */
int csnd_a6700_dmm_start_saved_pin(const CsndCapabilityResult *result);

#define CSND_A6700_GUI_CALL 0x190CCE4ull
#define CSND_A6700_GUI_ORIGINAL 0x190CA18ull
#define CSND_A6700_GUI_TRAMPOLINE 0x3783E00ull
#define CSND_A6700_TEXT_CALL 0x29EF67Cull
#define CSND_A6700_TEXT_ORIGINAL 0x22DC0A0ull
#define CSND_A6700_TEXT_TRAMPOLINE 0x3783E10ull

#define CSND_A6700_TEXT_COPY_CALL 0x1984E7Cull
#define CSND_A6700_TEXT_COPY_ORIGINAL 0x176A1C0ull
#define CSND_A6700_TEXT_COPY_TRAMPOLINE 0x3783E20ull

#define CSND_A6700_MAIN_TEXT_COPY_CALL 0x198348Cull
#define CSND_A6700_MAIN_TEXT_COPY_TRAMPOLINE 0x3783E30ull

#endif
