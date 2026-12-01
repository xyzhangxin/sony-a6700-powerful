#ifndef CUSTOM_SOUND_SETTINGS_H
#define CUSTOM_SOUND_SETTINGS_H

#include <stddef.h>
#include <stdint.h>
#include "custom_sound_slots.h"

#define CSND_SETTINGS_HEADER_BYTES 128u
#define CSND_SETTINGS_MAX_NAME 255u
#define CSND_SETTINGS_MAX_WAV (1024u * 1024u)
#define CSND_SETTINGS_MAX_BYTES (CSND_SETTINGS_HEADER_BYTES + CSND_SETTINGS_MAX_NAME + CSND_SETTINGS_MAX_WAV)

typedef struct {
    uint32_t enabled;
    /* 0 for the selection record; 1 or 2 for a full slot record. */
    uint32_t slot;
    uint32_t generation;
    const char *name;
    const uint8_t *wav;
    size_t wav_bytes;
} CsndSettingsInput;

typedef struct {
    const uint8_t *committed;
    size_t committed_bytes;
    uint8_t *committed_storage;
    size_t committed_capacity;
} CsndSettingsContext;

int csnd_settings_encode(const CsndSettingsInput *input, uint8_t *output,
                         size_t capacity, size_t *bytes);
int csnd_settings_validate(void *context, const void *data, size_t bytes);
int csnd_settings_validate_selection(const void *data, size_t bytes);
int csnd_settings_validate_slot(const void *data, size_t bytes);
uint32_t csnd_settings_generation(void *context, const void *data, size_t bytes);
uint32_t csnd_settings_enabled(void *context, const void *data, size_t bytes);
uint32_t csnd_settings_slot(const void *data, size_t bytes);
int csnd_settings_name(const void *data, size_t bytes, char *output, size_t capacity);
const uint8_t *csnd_settings_wav(const void *data, size_t bytes);
size_t csnd_settings_wav_bytes(const void *data, size_t bytes);
int csnd_settings_with_enabled(const void *source, size_t source_bytes, uint32_t enabled,
                               uint8_t *output, size_t capacity, size_t *bytes);
int csnd_settings_snapshot_enabled(void *context, uint32_t enabled, uint8_t *staging,
                                   size_t capacity, size_t *bytes);
void csnd_settings_commit(void *context, const void *data, size_t bytes);

#endif
