#ifndef CUSTOM_SOUND_NATIVE_ADAPTER_H
#define CUSTOM_SOUND_NATIVE_ADAPTER_H

#include "custom_sound_native_abi.h"
#include "custom_sound_worker.h"


typedef struct CsndNativeJob CsndNativeJob;

typedef struct {
    /* The object points at the native vtable address point. C++ metadata
     * precedes that address, outside these callable slots. */
    void (*destroy)(CsndNativeJob *job);
    void (*delete)(CsndNativeJob *job);
    int (*execute)(CsndNativeJob *job);
    int (*cancel)(CsndNativeJob *job);
    int (*abandon)(CsndNativeJob *job);
} CsndNativeVtable;

typedef struct CsndNativeSession CsndNativeSession;

struct CsndNativeSession {
    CsndWorker worker;
    CsndWorkerOps ops;
    uint8_t staging[CSND_NATIVE_STAGING_BYTES];
    /* Retire the session and the 0x378 job exactly once. */
    void (*release)(CsndNativeJob *job);
    int abandoned;
    uint32_t initialized;
    /* Optional controller, bound while idle before publication. */
    int (*execute_bound)(void *context, CsndNativeSession *session);
    void *execution_context;
    uint32_t allowed_operations;
    int executing_bound;
};

struct CsndNativeJob {
    const CsndNativeVtable *vtable;
    uint32_t task_id;
    uint32_t reserved04;
    uintptr_t context;
    uintptr_t task_name;
    uintptr_t manager;
    uint8_t native_reserved[CSND_NATIVE_PRIVATE_OFFSET - 0x28];
    uint32_t magic;
    uint32_t schema;
    uint32_t generation;
    uint32_t operation;
    CsndNativeSession *session;
    uint8_t private_reserved[CSND_NATIVE_OBJECT_BYTES - CSND_NATIVE_PRIVATE_OFFSET - 24];
};

int csnd_native_job_init(CsndNativeJob *job, CsndNativeSession *session,
                         uint32_t operation, uint32_t generation);
int csnd_native_job_submit(CsndNativeJob *job, const CsndWorkerRequest *request);
int csnd_native_job_execute(CsndNativeJob *job);
int csnd_native_job_cancel(CsndNativeJob *job);
int csnd_native_job_abandon(CsndNativeJob *job);
void csnd_native_job_destroy(CsndNativeJob *job);
void csnd_native_job_delete(CsndNativeJob *job);

#endif
