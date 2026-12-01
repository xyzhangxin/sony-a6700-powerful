#ifndef CUSTOM_SOUND_WORKER_H
#define CUSTOM_SOUND_WORKER_H

#include "custom_sound_storage.h"
#include "custom_sound_volume.h"
#include "custom_sound_slots.h"

typedef enum {
    CSND_WORKER_COLD_LOAD = 1,
    CSND_WORKER_IMPORT = 2,
    CSND_WORKER_SET_ENABLED = 3,
    CSND_WORKER_SET_VOLUME = 4,
    CSND_WORKER_PREPARE_SLOT = 5
} CsndWorkerOperation;

enum {
    CSND_COLD_LOAD_ALL = 0,
    CSND_COLD_LOAD_FACTORY_SLOT1 = 1,
    CSND_COLD_LOAD_FACTORY_ALL = 2,
    CSND_COLD_LOAD_SELECTED_ONLY = 3,
};

typedef enum {
    CSND_WORKER_IDLE = 0,
    CSND_WORKER_QUEUED,
    CSND_WORKER_RUNNING,
    CSND_WORKER_COMPLETE,
    CSND_WORKER_CANCELED
} CsndWorkerPhase;

enum {
    CSND_WORKER_OK = 0,
    CSND_WORKER_BUSY = 1,
    CSND_WORKER_INVALID = 2,
    CSND_WORKER_IO = 3,
    CSND_WORKER_VALIDATION = 4,
    CSND_WORKER_STORAGE = 5,
    CSND_WORKER_PREPARE = 6,
    CSND_WORKER_ACTIVATE = 7,
    CSND_WORKER_STORAGE_UNRESOLVED = 8
};

typedef struct {
    CsndWorkerOperation operation;
    uint32_t session_generation;
    uint32_t candidate_generation;
    /* Cold load uses a CSND_COLD_LOAD_* mode. PREPARE_SLOT takes a slot
     * number and leaves selection, volume and persisted files alone. */
    uint32_t value;
} CsndWorkerRequest;

typedef struct {
    void *context;
    CsndStorageOps storage;
    int (*read_candidate)(void *context, const CsndWorkerRequest *request,
                          uint8_t *staging, size_t capacity, size_t *bytes);
    int (*validate)(void *context, const void *data, size_t bytes);
    int (*validate_selection)(void *context, const void *data, size_t bytes);
    uint32_t (*snapshot_generation)(void *context, const void *data, size_t bytes);
    int (*prepare)(void *context, uint32_t generation, const void *data, size_t bytes);
    int (*activate)(void *context, uint32_t generation);
    void (*discard)(void *context, uint32_t generation);
    int (*retire)(void *context, uint32_t generation);
    /* Settings/volume operations preserve the active DMM generation. */
    int (*snapshot_enabled)(void *context, uint32_t enabled, uint8_t *staging,
                            size_t capacity, size_t *bytes);
    int (*encode_volume)(void *context, uint32_t volume, uint8_t *staging,
                         size_t capacity, size_t *bytes);
    int (*validate_volume)(void *context, const void *data, size_t bytes);
    uint32_t (*volume_from_snapshot)(void *context, const void *data, size_t bytes);
    uint32_t (*enabled_from_snapshot)(void *context, const void *data, size_t bytes);
    void (*commit_snapshot)(void *context, const void *data, size_t bytes);
} CsndWorkerOps;

typedef struct {
    CsndWorkerPhase phase;
    CsndWorkerRequest request;
    /* selection is 0=factory, 1..CSND_SLOT_COUNT. enabled is retained as the
     * legacy name for existing native callers and always equals selection. */
    uint32_t selection;
    uint32_t slot_generation[CSND_SLOT_COUNT];
    uint32_t slot_active_generation[CSND_SLOT_COUNT];
    int slot_from_backup[CSND_SLOT_COUNT];
    int selection_from_backup;
    /* Selected-slot aliases retained for existing callers and tests. */
    uint32_t committed_generation;
    uint32_t active_generation;
    int status;
    uint32_t enabled;
    uint32_t volume;
    int volume_from_backup;
} CsndWorker;

void csnd_worker_init(CsndWorker *worker);

/* Submission only queues immutable identity. No callback or storage I/O is
 * allowed here. A new session is accepted only after the previous result was
 * acknowledged, and stale session/candidate generations are rejected. */
int csnd_worker_submit(CsndWorker *worker, const CsndWorkerRequest *request);

/* Execute exactly one queued operation in the native worker context. The
 * staging buffer belongs to that worker for the duration of this call. */
int csnd_worker_execute(CsndWorker *worker, const CsndWorkerOps *ops,
                        uint8_t *staging, size_t capacity);

/* Same execution guards, without changing phase or performing I/O. Used by
 * a playback transaction before it changes the CP table. */
int csnd_worker_can_execute(const CsndWorker *worker, const CsndWorkerOps *ops,
                            const uint8_t *staging, size_t capacity);

/* Queued cancellation is immediate and performs no I/O. RUNNING cannot be
 * reported canceled; it must reach COMPLETE with its actual status. */
int csnd_worker_cancel(CsndWorker *worker);
int csnd_worker_ack(CsndWorker *worker);

#endif
