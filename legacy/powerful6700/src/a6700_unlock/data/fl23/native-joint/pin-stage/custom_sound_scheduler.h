#ifndef CUSTOM_SOUND_SCHEDULER_H
#define CUSTOM_SOUND_SCHEDULER_H

#include "custom_sound_native_adapter.h"

typedef struct {
    void *manager;
    void (*register_job)(void *manager, void *job, uint32_t task,
                         uint32_t flags, uint32_t mode);
    CsndNativeSession *session;
    CsndNativeJob job;
    int active;
    int last_status;
} CsndNativeScheduler;

int csnd_native_scheduler_init(CsndNativeScheduler *scheduler, void *manager,
                               void (*register_job)(void *, void *, uint32_t, uint32_t, uint32_t),
                               CsndNativeSession *session);
int csnd_native_scheduler_submit(CsndNativeScheduler *scheduler,
                                 const CsndWorkerRequest *request);
int csnd_native_scheduler_execute(CsndNativeScheduler *scheduler);
int csnd_native_scheduler_ack(CsndNativeScheduler *scheduler);
int csnd_native_scheduler_abandon(CsndNativeScheduler *scheduler);

#endif
