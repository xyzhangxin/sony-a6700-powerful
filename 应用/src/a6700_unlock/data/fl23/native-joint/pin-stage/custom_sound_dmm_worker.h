#ifndef CUSTOM_SOUND_DMM_WORKER_H
#define CUSTOM_SOUND_DMM_WORKER_H

#include "custom_sound_dmm.h"
#include "custom_sound_worker.h"
#include "custom_sound_slots.h"

typedef enum {
    CSND_AUDIO_OFF = 0,
    CSND_AUDIO_OTHER = 1,
    CSND_AUDIO_SHUTTER = 2
} CsndNativeAudio;

typedef enum {
    CSND_SHUTTER_MECHANICAL = 0,
    CSND_SHUTTER_EFCS = 1,
    CSND_SHUTTER_ELECTRONIC = 2
} CsndShutterType;

typedef enum {
    CSND_ROUTE_SILENT = 0,
    CSND_ROUTE_NATIVE = 1,
    CSND_ROUTE_STOCK = 2,
    CSND_ROUTE_CUSTOM = 3
} CsndPlaybackRoute;

typedef struct {
    CsndDmmOwner owner[CSND_SLOT_COUNT];
    CsndDmmOps dmm;
    CsndWorkerOps original;
    uint8_t encoded_sha256[CSND_SLOT_COUNT][32];
} CsndDmmWorkerBridge;

/* Preserve original storage and callback contexts while replacing only the
 * resource lifecycle callbacks with the DMM owner implementation. */
int csnd_dmm_worker_bridge_init(CsndDmmWorkerBridge *bridge,
                                CsndWorkerOps *worker_ops, CsndDmmOps dmm_ops);
int csnd_dmm_worker_bridge_retire(CsndDmmWorkerBridge *bridge, int stopped);
int csnd_dmm_worker_bridge_retire_generation(CsndDmmWorkerBridge *bridge,
                                             uint32_t generation);
CsndPlaybackRoute csnd_dmm_worker_route(const CsndDmmWorkerBridge *bridge,
                                        const CsndWorker *worker,
                                        int custom_enabled, int silent,
                                        CsndNativeAudio audio,
                                        CsndShutterType shutter);

#endif
