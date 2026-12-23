#ifndef CUSTOM_SOUND_MENU_H
#define CUSTOM_SOUND_MENU_H

#include <stdint.h>
#include "custom_sound_native_abi.h"
#include "custom_sound_slots.h"

typedef enum {
    CSND_MENU_OP_NONE = 0,
    CSND_MENU_OP_ENABLE = 1,
    CSND_MENU_OP_VOLUME = 2,
    CSND_MENU_OP_IMPORT = 3,
    CSND_MENU_OP_SELECT = 4
} CsndMenuOperation;

enum {
    CSND_MENU_OK = 0,
    CSND_MENU_BUSY = 1,
    CSND_MENU_INVALID = 2,
    CSND_MENU_UNBOUND = 3
};

typedef struct {
    void *context;
    /* Enqueue only. Completion is reported later with the returned ticket. */
    int (*queue)(void *context, CsndMenuOperation operation,
                 uint32_t value, uint32_t *ticket);
} CsndMenuOps;

typedef struct {
    uint32_t magic;
    uint32_t ready;
    uint32_t enabled;
    uint32_t imported;
    uint32_t volume;
    uint32_t generation;
    uint32_t preview_enabled;
    uint32_t preview_volume;
    /* New Sound Options row: 0=factory, 1..CSND_SLOT_COUNT. */
    uint32_t selection;
    uint32_t preview_selection;
    uint32_t imported_mask;
    CsndMenuOperation pending;
    uint32_t pending_value;
    uint32_t ticket;
    uint32_t error;
    CsndMenuOps ops;
    uint32_t current_name_bytes;
    char current_name[256];
    uint32_t slot_name_bytes[CSND_SLOT_COUNT];
    char slot_names[CSND_SLOT_COUNT][256];
} CsndMenuState;

int csnd_menu_init(CsndMenuState *state, uint32_t ready, uint32_t enabled,
                   uint32_t imported, uint32_t volume, uint32_t generation);
int csnd_menu_bind(CsndMenuState *state, const CsndMenuOps *ops);
int csnd_menu_unbind(CsndMenuState *state);
int csnd_menu_complete(uint32_t ticket, int status, uint32_t generation);

uint32_t csnd_menu_enabled_get(void);
void csnd_menu_enabled_set(uint32_t ordinal);
void csnd_menu_enabled_commit(uint32_t leaf_id);
uint32_t csnd_menu_selection_get(void);
void csnd_menu_selection_set(uint32_t ordinal);
void csnd_menu_selection_commit(uint32_t leaf_id);
/* A text-list picker can confirm its focused leaf without sending a preview. */
void csnd_menu_selection_confirm(uint32_t leaf_id);
/* Queue default (0) or an imported slot (1..10); legacy ABI name retained.
 * Return the submission status. Playback completion is asynchronous. */
int csnd_menu_confirm_first_test(uint32_t selection);
uint32_t csnd_menu_selection_inhibit(void);
uint32_t csnd_menu_slot_inhibit(uint32_t slot);
uint32_t csnd_menu_active_selection(void);
uint32_t csnd_menu_route_selection(void);
int csnd_menu_slot_set_imported(uint32_t slot, uint32_t imported);
int csnd_menu_set_slot_name(CsndMenuState *state, uint32_t slot,
                            const char *name, uint32_t bytes);
int csnd_menu_commit_slot_name(uint32_t slot, const char *name, uint32_t bytes);
const char *csnd_menu_slot_name(uint32_t slot);
const char *csnd_menu_slot_text(uint32_t slot);
uint32_t csnd_menu_volume_get(void);
void csnd_menu_volume_set(uint32_t ordinal);
void csnd_menu_volume_commit(uint32_t leaf_id);
uint32_t csnd_menu_import_get(void);
void csnd_menu_import_set(uint32_t value);

uint32_t csnd_menu_enabled_inhibit(void);
uint32_t csnd_menu_volume_inhibit(void);
uint32_t csnd_menu_import_inhibit(void);
uint32_t csnd_menu_route_custom(void);
uint32_t csnd_menu_active_enabled(void);
uint32_t csnd_menu_active_volume(void);
uint32_t csnd_menu_active_generation(void);
uint32_t csnd_menu_pending(void);
uint32_t csnd_menu_error(void);

int csnd_menu_set_current_name(CsndMenuState *state, const char *name, uint32_t bytes);
int csnd_menu_commit_current_name(const char *name, uint32_t bytes);
const char *csnd_menu_current_name(void);
const char *csnd_menu_current_text(void);
uint32_t csnd_menu_current_get(void);
void csnd_menu_current_set(uint32_t ordinal);
void csnd_menu_current_commit(uint32_t leaf_id);
uint32_t csnd_menu_current_inhibit(void);
void csnd_menu_value_with_option(uint32_t value, uint32_t item, uint32_t option,
                                 uint32_t style, void *opaque, void *text);
void csnd_menu_value_option_trampoline(uint32_t value, uint32_t item,
                                       uint32_t option, uint32_t style, void *text);

#endif
