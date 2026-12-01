#ifndef CUSTOM_SOUND_VOLUME_H
#define CUSTOM_SOUND_VOLUME_H

#include <stddef.h>
#include <stdint.h>

#define CSND_VOLUME_RECORD_BYTES 16u
#define CSND_VOLUME_DEFAULT 5u

int csnd_volume_encode(void *context, uint32_t volume, uint8_t *staging,
                       size_t capacity, size_t *bytes);
int csnd_volume_validate(void *context, const void *data, size_t bytes);
uint32_t csnd_volume_decode(void *context, const void *data, size_t bytes);
uint32_t csnd_volume_crc32(const uint8_t *data, size_t bytes);
uint32_t csnd_volume_crc32_update(uint32_t crc, const uint8_t *data, size_t bytes);

#endif
