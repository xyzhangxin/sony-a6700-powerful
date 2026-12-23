#ifndef CUSTOM_SOUND_KIND3_H
#define CUSTOM_SOUND_KIND3_H

#include <stddef.h>
#include <stdint.h>

#define CSND_KIND3_FRAME_BYTES 32u
#define CSND_KIND3_FRAME_SAMPLES 31u

typedef struct {
    const uint8_t *pcm;
    uint32_t input_frames, sample_rate, channels, sample_bytes, samples;
    uint64_t peak;
} CsndKind3Audio;

int csnd_kind3_parse(const uint8_t *wav, size_t bytes, CsndKind3Audio *audio);
void csnd_kind3_frame(const CsndKind3Audio *audio, uint32_t first,
                      uint8_t frame[CSND_KIND3_FRAME_BYTES]);

#endif
