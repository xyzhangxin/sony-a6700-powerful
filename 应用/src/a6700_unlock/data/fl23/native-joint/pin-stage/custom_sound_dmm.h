#ifndef CUSTOM_SOUND_DMM_H
#define CUSTOM_SOUND_DMM_H

#include <stddef.h>
#include <stdint.h>

typedef struct {
    void *context;
    uintptr_t (*alloc)(void *context, size_t bytes, uint32_t *dmm_id);
    void (*free)(void *context, uint32_t dmm_id);
    void (*copy)(void *context, uintptr_t destination, const void *source, size_t bytes);
    int (*register_sound)(void *context, uintptr_t offset, size_t bytes, uint32_t generation);
    int (*final_check)(void *context, uint32_t generation);
} CsndDmmOps;

typedef void (*CsndDmmFill)(const CsndDmmOps *, uintptr_t, const void *, size_t);

typedef struct {
    uint32_t id;
    uintptr_t address;
    uint32_t generation;
    size_t bytes;
    int prepared;
    int active;
} CsndDmmOwner;

enum {
    CSND_DMM_OK = 0,
    CSND_DMM_INVALID = 1,
    CSND_DMM_ALLOC_FAILED = 2,
    CSND_DMM_REGISTER_FAILED = 3,
    CSND_DMM_NOT_READY = 4,
    CSND_DMM_BUSY = 5
};

int csnd_dmm_prepare(CsndDmmOwner *owner, const CsndDmmOps *ops,
                     const void *data, size_t bytes, uint32_t generation);
int csnd_dmm_prepare_filled(CsndDmmOwner *owner, const CsndDmmOps *ops,
                           CsndDmmFill fill, const void *input, size_t bytes,
                           uint32_t generation);
int csnd_dmm_activate(CsndDmmOwner *owner, const CsndDmmOps *ops);
void csnd_dmm_discard(CsndDmmOwner *owner, const CsndDmmOps *ops);
int csnd_dmm_retire(CsndDmmOwner *owner, const CsndDmmOps *ops, int stopped);

#endif
