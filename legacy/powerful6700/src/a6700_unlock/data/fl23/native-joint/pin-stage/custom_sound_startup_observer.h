#ifndef CUSTOM_SOUND_STARTUP_OBSERVER_H
#define CUSTOM_SOUND_STARTUP_OBSERVER_H

#include <stdint.h>

typedef struct {
    uint64_t sampled_ns;
    uint64_t task_hash;
    uint32_t task_count;
    uint32_t streak;
    int previous_quiet;
} CsndStartupObserver;

/* Poll on the same serialized Linux worker. The startup owner's successful
 * completion and a stable census must both be observed for this boot. */
int csnd_startup_observe(CsndStartupObserver *, int (*completed)(void *, int *),
                         void *, int *ready, const void *combined_boot_page);

#endif
