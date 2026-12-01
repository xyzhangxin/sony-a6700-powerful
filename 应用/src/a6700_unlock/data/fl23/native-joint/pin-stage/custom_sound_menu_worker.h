#ifndef CUSTOM_SOUND_MENU_WORKER_H
#define CUSTOM_SOUND_MENU_WORKER_H

#include "custom_sound_menu.h"
#include "custom_sound_worker.h"

int csnd_menu_worker_request(CsndMenuOperation operation, uint32_t value,
                             uint32_t session_generation, uint32_t current_generation,
                             uint32_t import_generation, CsndWorkerRequest *request);
uint32_t csnd_menu_worker_ticket(const CsndWorkerRequest *request);

typedef struct {
    void *submit_context;
    int (*submit)(void *context, const CsndWorkerRequest *request);
    uint32_t next_session;
    uint32_t selection;
    uint32_t slot_generation[CSND_SLOT_COUNT];
    uint32_t import_generation[CSND_SLOT_COUNT];
    uint32_t last_ticket;
    CsndMenuOperation last_operation;
    uint32_t last_value;
    uint32_t committed_name_bytes[CSND_SLOT_COUNT];
    char committed_names[CSND_SLOT_COUNT][256];
} CsndMenuWorkerQueue;

int csnd_menu_worker_queue_init(CsndMenuWorkerQueue *queue, void *submit_context,
                                int (*submit)(void *context, const CsndWorkerRequest *request),
                                uint32_t first_session, uint32_t selection,
                                const uint32_t slot_generation[CSND_SLOT_COUNT]);
int csnd_menu_worker_seed_slot(CsndMenuWorkerQueue *, uint32_t slot, uint32_t generation);
int csnd_menu_worker_queue(void *context, CsndMenuOperation operation,
                           uint32_t value, uint32_t *ticket);
int csnd_menu_worker_finish(CsndMenuWorkerQueue *queue, uint32_t ticket,
                            int status, uint32_t generation);
int csnd_menu_worker_publish_name(CsndMenuWorkerQueue *queue,
                                  uint32_t slot, const char *name, uint32_t bytes);

#endif
