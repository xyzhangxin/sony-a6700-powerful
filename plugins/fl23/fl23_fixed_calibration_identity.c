/* Offline fixed-calibration challenge and response. Transport is external. */
#include "fl23_receipt_wire.h"
typedef unsigned char u8;

enum { FIXED_MAGIC = 0x464c3246, FIXED_QUERY = 1, FIXED_RESULT = 2 };
enum { FIXED_OSAL_OP = 0x46323349, CP_LOCAL_QUEUE = 0x3e0811, CP_REMOTE_QUEUE = 0x903e0811 };
enum { FIXED_QUEUE_GROUP = 0x3e, FIXED_OSAL_PAGE = 4096 };

typedef struct {
    u32 magic;
    u32 kind;
    u64 generation;
    u64 ticket;
    u8 digest[32];
} FixedFrame;

_Static_assert(sizeof(FixedFrame) == 56, "Invalid fixed-calibration frame");

/* The actual OSAL allocation is one page. Only this fixed prefix is parsed;
 * it gives the 64-bit inner fields their native alignment. */
typedef struct {
    u32 operation;
    u32 status;
    u32 destination;
    u32 reply_queue;
    u32 payload_bytes;
    u32 reserved[7];
    FixedFrame frame;
} FixedMessage;

_Static_assert(sizeof(FixedMessage) == 104, "Invalid fixed-calibration OSAL prefix");

static int reply_route(u32 queue) {
    return ((queue & 0x7fffffffu) >> 16) == FIXED_QUEUE_GROUP && !(queue & 0x8000u) && (queue & 0x7fffu);
}

static int valid_message(const FixedMessage *message, u32 bytes, u32 reply_queue) {
    if (bytes != sizeof(*message) || message->operation != FIXED_OSAL_OP ||
        message->destination != CP_REMOTE_QUEUE || !reply_route(reply_queue) || message->reply_queue != reply_queue ||
        message->payload_bytes != sizeof(message->frame)) return 0;
    for (u32 i = 0; i < 7; ++i) if (message->reserved[i]) return 0;
    return 1;
}

#include "fl23_fixed_calibration_profile.h"

static int equal(const u8 *left, const u8 *right) {
    u32 different = 0;
    for (u32 i = 0; i < 32; ++i) different |= left[i] ^ right[i];
    return different == 0;
}

#ifdef FL23_FIXED_CP
#include "fl23_sha256.h"

void __aeabi_memclr(void *destination, u32 bytes) {
    u8 *out = destination;
    while (bytes--) *out++ = 0;
}

int fl23_fixed_cp_reply(const FixedFrame *request, u32 bytes, FixedFrame *reply) {
    static const u8 zero[32];
    if (bytes != sizeof(*request) || request->magic != FIXED_MAGIC || request->kind != FIXED_QUERY ||
        !fl23_valid_generation(request->generation) || !request->ticket || !equal(request->digest, zero))
        return 0;
    SHA256 hash;
    u8 digest[32];
    sha_init(&hash);
    for (u32 i = 0; i < sizeof(spans) / sizeof(spans[0]); ++i)
        sha_add(&hash, (const u8 *)spans[i][0], spans[i][1]);
    sha_end(&hash, digest);
    if (!equal(digest, expected_digest)) return 0;
    reply->magic = FIXED_MAGIC;
    reply->kind = FIXED_RESULT;
    reply->generation = request->generation;
    reply->ticket = request->ticket;
    for (u32 i = 0; i < 32; ++i) reply->digest[i] = digest[i];
    return 1;
}

/* Invoked only after the worker classified FIXED_OSAL_OP. The worker owns
 * allocation, sender tagging, posting and release. A nonzero result means
 * that the worker drops this request without allocating a response. */
int fl23_fixed_cp_osal(FixedMessage *message, u32 local_queue, u32 trusted_reply_queue) {
    if (local_queue != CP_LOCAL_QUEUE || !valid_message(message, sizeof(*message), trusted_reply_queue) ||
        message->status) return 1;
    if (!fl23_fixed_cp_reply(&message->frame, sizeof(message->frame), &message->frame)) return 1;
#ifdef FL23_PIN_WITNESS
    ((void (*)(u32, u32))FL23_PIN_WITNESS)((u32)message->frame.generation,
                                          (u32)(message->frame.generation >> 32));
#endif
    message->status = sizeof(message->frame);
    return 0;
}
#else
typedef struct {
    u64 generation;
    u64 ticket;
    u64 deadline;
    u32 pending;
} FixedRequest;

int fl23_fixed_ap_request(FixedRequest *state, u64 generation, u64 ticket, u64 deadline,
                          FixedFrame *request) {
    if (!fl23_valid_generation(generation) || generation < state->generation || !ticket || !deadline ||
        (generation == state->generation && ticket <= state->ticket)) return 0;
    *state = (FixedRequest){generation, ticket, deadline, 1};
    *request = (FixedFrame){FIXED_MAGIC, FIXED_QUERY, generation, ticket, {0}};
    return 1;
}

static int proof_matches(const FixedRequest *state, const FixedFrame *reply, u32 bytes) {
    return bytes == sizeof(*reply) && reply->magic == FIXED_MAGIC && reply->kind == FIXED_RESULT &&
           reply->generation == state->generation && reply->ticket == state->ticket &&
           equal(reply->digest, expected_digest);
}

int fl23_fixed_ap_receive(FixedRequest *state, u64 now, const FixedFrame *reply, u32 bytes,
                          int (*publish)(u64, u32)) {
    if (!state->pending) return 0;
    if (now >= state->deadline) {
        state->pending = 0;
        return 0;
    }
    if (!proof_matches(state, reply, bytes)) return 0;
    int result = publish(reply->generation, 2);
    if (result == 2) return 2; /* Retryable contention in the original gate. */
    state->pending = 0;
    return result == 0;
}

int fl23_fixed_ap_pack(const FixedFrame *request, u32 owned_reply_queue, FixedMessage *message) {
    if (!reply_route(owned_reply_queue) || request->magic != FIXED_MAGIC || request->kind != FIXED_QUERY) return 0;
    message->operation = FIXED_OSAL_OP;
    message->status = 0;
    message->destination = CP_REMOTE_QUEUE;
    message->reply_queue = owned_reply_queue;
    message->payload_bytes = sizeof(message->frame);
    for (u32 i = 0; i < 7; ++i) message->reserved[i] = 0;
    message->frame = *request;
    return 1;
}

typedef struct {
    int (*allocate)(u32 queue, FixedMessage **message, u32 bytes, u32 flags);
    void (*tag)(FixedMessage *message, u32 source);
    int (*send)(u32 queue, FixedMessage *message);
    int (*release)(u32 queue, FixedMessage *message);
    int (*size)(const FixedMessage *message);
    u32 (*source)(const FixedMessage *message);
    int (*dynamic_id)(u32 type, u32 group, unsigned long argument);
    int (*receive)(u32 queue, FixedMessage **message, u32 timeout);
} FixedOsal;

/* Background sender only. The original CP worker copies one whole page. */
int fl23_fixed_ap_enqueue(const FixedFrame *request, u32 owned_reply_queue, const FixedOsal *osal,
                          FixedMessage **unconfirmed) {
    FixedMessage *message = 0;
    *unconfirmed = 0;
    if (!reply_route(owned_reply_queue)) return 0;
    if (osal->allocate(CP_REMOTE_QUEUE, &message, FIXED_OSAL_PAGE, 1) || !message) {
        *unconfirmed = message;
        return message ? -1 : 0;
    }
    if (osal->size(message) == FIXED_OSAL_PAGE) {
        volatile u8 *payload = (volatile u8 *)message;
        for (u32 i = 0; i < FIXED_OSAL_PAGE; ++i) payload[i] = 0;
        if (fl23_fixed_ap_pack(request, owned_reply_queue, message)) {
            osal->tag(message, owned_reply_queue);
            if (!osal->send(CP_REMOTE_QUEUE, message)) return 1;
        }
    }
    if (osal->release(CP_REMOTE_QUEUE, message)) {
        *unconfirmed = message;
        return -1;
    }
    return 0;
}

int fl23_fixed_ap_osal(FixedRequest *state, u64 now, const FixedMessage *message, u32 bytes,
                       u32 owned_reply_queue, u32 source_queue, int (*publish)(u64, u32)) {
    if (source_queue != CP_LOCAL_QUEUE) return 0;
    if (!valid_message(message, bytes, owned_reply_queue) || message->status != sizeof(message->frame)) return 0;
    return fl23_fixed_ap_receive(state, now, &message->frame, sizeof(message->frame), publish);
}

typedef struct {
    FixedRequest request;
    FixedMessage *unconfirmed;
    u32 queue;
    u32 ready_to_publish;
    u32 uncertain;
} FixedQueue;

static int close_queue(FixedQueue *state, const FixedOsal *osal) {
    if (osal->dynamic_id(0x4a, 0, state->queue)) {
        state->uncertain = 1;
        return -1;
    }
    state->queue = 0;
    return 0;
}

/* One background owner calls open/poll. A failure with uncertain ownership
 * keeps the exact queue/packet identities and disallows automatic reuse. */
int fl23_fixed_ap_open(FixedQueue *state, u64 generation, u64 ticket, u64 deadline, const FixedOsal *osal) {
    if (state->uncertain) return -1;
    if (state->queue || state->ready_to_publish) return 0;
    FixedFrame frame;
    if (!fl23_fixed_ap_request(&state->request, generation, ticket, deadline, &frame)) return 0;
    int result = osal->dynamic_id(0x2a, FIXED_QUEUE_GROUP, (unsigned long)&state->queue);
    if (result || !state->queue) {
        state->request.pending = 0;
        state->uncertain = state->queue != 0;
        return state->uncertain ? -1 : 0;
    }
    result = fl23_fixed_ap_enqueue(&frame, state->queue, osal, &state->unconfirmed);
    if (result == 1) return 1;
    state->request.pending = 0;
    if (result < 0) {
        state->uncertain = 1;
        return -1;
    }
    return close_queue(state, osal);
}

int fl23_fixed_ap_open_current(FixedQueue *state, const u64 *ready, u64 ticket, u64 deadline,
                               const FixedOsal *osal) {
    u64 generation = __atomic_load_n(ready, __ATOMIC_ACQUIRE) >> 2;
    if (!generation) return 0;
    return fl23_fixed_ap_open(state, generation, ticket, deadline, osal);
}

int fl23_fixed_ap_poll(FixedQueue *state, u64 now, const FixedOsal *osal, int (*publish)(u64, u32)) {
    if (state->uncertain) return -1;
    if (now >= state->request.deadline) {
        state->request.pending = 0;
        state->ready_to_publish = 0;
        return state->queue ? close_queue(state, osal) : 0;
    }
    if (!state->ready_to_publish) {
        if (!state->queue) return 0;
        FixedMessage *reply = 0;
        int rc = osal->receive(state->queue, &reply, 0);
        if (!reply) return 0;
        if (rc) {
            state->unconfirmed = reply;
            state->uncertain = 1;
            return -1;
        }
        int matches = osal->size(reply) == FIXED_OSAL_PAGE && osal->source(reply) == CP_LOCAL_QUEUE &&
                      valid_message(reply, sizeof(*reply), state->queue) && reply->status == sizeof(reply->frame) &&
                      proof_matches(&state->request, &reply->frame, sizeof(reply->frame));
        if (osal->release(state->queue, reply)) {
            state->unconfirmed = reply;
            state->uncertain = 1;
            return -1;
        }
        if (!matches) return 0;
        if (close_queue(state, osal)) return -1;
        state->ready_to_publish = 1;
        return 2; /* Recheck a fresh clock sample after queue cleanup. */
    }
    int result = publish(state->request.generation, 2);
    if (result == 2) return 2;
    state->ready_to_publish = state->request.pending = 0;
    return result == 0;
}
#endif
