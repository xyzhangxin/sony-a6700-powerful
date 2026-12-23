#ifndef CUSTOM_SOUND_DMM_PREFLIGHT_H
#define CUSTOM_SOUND_DMM_PREFLIGHT_H

#include <stddef.h>
#include <stdint.h>

#define CSND_SLOT1_KIND3_BYTES 8672u
#ifndef CSND_KIND3_MIN_BYTES
#define CSND_KIND3_MIN_BYTES 32u
#endif
#ifndef CSND_KIND3_MAX_BYTES
#define CSND_KIND3_MAX_BYTES 49568u
#endif

static inline int csnd_kind3_valid_bytes(size_t bytes) {
    return bytes >= CSND_KIND3_MIN_BYTES && bytes <= CSND_KIND3_MAX_BYTES &&
           (bytes % 32u) == 0u;
}

/* Validate the complete span, not only the address accepted by the native
 * CP translator. Zero means that the span is not usable as an audio buffer. */
uint32_t csnd_dmm_cp_address_for_span(uint64_t bus_address, size_t bytes);
/* Exact native CP audio table ranges, excluding DMA-only address aliases. */
uint32_t csnd_dmm_cp_table_address_for_span(uint64_t bus_address, size_t bytes);
uint64_t csnd_dmm_bus_address_for_cp_span(uint32_t cp_address, size_t bytes);

typedef struct {
    uint32_t handle;
    uint64_t bus_address;
    size_t capacity;
} CsndDmmAllocation;

typedef struct {
    void *context;
    int (*allocate)(void *context, size_t bytes, CsndDmmAllocation *allocation);
    int (*write)(void *context, const CsndDmmAllocation *allocation,
                 const uint8_t *source, size_t bytes);
    int (*read_cp)(void *context, const CsndDmmAllocation *allocation,
                   uint32_t cp_address, uint8_t *destination, size_t bytes, size_t *actual);
    int (*release)(void *context, uint32_t handle);
} CsndDmmPreflightOps;

typedef enum {
    CSND_DMM_PREFLIGHT_OK,
    CSND_DMM_PREFLIGHT_INVALID,
    CSND_DMM_PREFLIGHT_ALLOC_FAILED,
    CSND_DMM_PREFLIGHT_CAPACITY,
    CSND_DMM_PREFLIGHT_RANGE,
    CSND_DMM_PREFLIGHT_WRITE_FAILED,
    CSND_DMM_PREFLIGHT_READ_FAILED,
    CSND_DMM_PREFLIGHT_MISMATCH,
    CSND_DMM_PREFLIGHT_RELEASE_FAILED
} CsndDmmPreflightStatus;

typedef struct {
    CsndDmmAllocation allocation;
    uint32_t cp_address;
    size_t bytes_read;
    CsndDmmPreflightStatus check_status;
    int release_attempted;
    int release_status;
} CsndDmmPreflightResult;

/* A6700 2.00 only. The caller supplies the matched firmware backend.
 * A nonzero returned handle transfers ownership even on allocation failure.
 * The CP reader must observe the allocated buffer from the CP side.
 * Release success requires a CP completion correlated to this allocation.
 * The caller provides disjoint input, readback, and result storage.
 */
CsndDmmPreflightStatus csnd_dmm_preflight_slot1(
    const CsndDmmPreflightOps *ops, const uint8_t *encoded, size_t bytes,
    uint8_t *readback, size_t readback_capacity, CsndDmmPreflightResult *result);

typedef enum {
    CSND_DMM_IO_OK,
    CSND_DMM_IO_FAILED_IDLE,
    CSND_DMM_IO_UNCONFIRMED
} CsndDmmIoState;

#define CSND_DMM_RELEASE_PREFIX_BYTES 16u

typedef struct {
    uint16_t request_sequence;
    uint32_t request_queue;
    uint32_t received_queue;
    size_t reply_bytes;
    uint8_t reply[CSND_DMM_RELEASE_PREFIX_BYTES];
} CsndDmmReleaseReceipt;

/* A6700 2.00 OSAL functions. Bind these only after verifying the loaded
 * vendor library and serialize this operation with other DMM traffic. */
typedef struct {
    int (*dynamic_id)(uint32_t operation, uint32_t kind, uintptr_t argument);
    int (*allocate_message)(uint32_t destination, void **message, uint32_t bytes, uint32_t wait);
    void (*set_reply_queue)(void *message, uint32_t queue);
    int (*send_message)(uint32_t destination, void *message);
    int (*receive_message)(uint32_t queue, void **message, uint32_t timeout);
    int (*message_size)(const void *message);
    int (*free_message)(uint32_t queue, void *message);
} CsndDmmOsal;

typedef struct {
    const uint8_t *start;
    size_t bytes;
} CsndDmmExecutable;

typedef struct {
    CsndDmmExecutable osal, getlog;
} CsndDmmVendorImages;

typedef struct {
    CsndDmmOsal osal;
    long (*allocate)(uint32_t bytes, uint32_t *handle);
    long (*transfer)(int direction, uint64_t source, uint64_t destination, uint32_t bytes);
} CsndDmmVendor;

/* The caller must supply the uniquely matched r-xp mappings at file offset
 * zero and the pinned original 2.00 reference bytes. Check every function's
 * complete text before making any callable pointers available. */
int csnd_dmm_bind_vendor(const CsndDmmVendorImages *mapped,
                         const CsndDmmVendorImages *reference, CsndDmmVendor *vendor);

/* The native allocator hides several failures behind a zero return. Treat
 * an incomplete allocation as unconfirmed. Capacity is a verified minimum. */
CsndDmmIoState csnd_dmm_vendor_allocate(void *context, size_t bytes, CsndDmmAllocation *allocation);

typedef struct {
    int queue_opened;
    int request_sent;
    int reply_received;
    int release_confirmed;
    int queue_close_status;
    int message_free_status;
} CsndDmmOsalReleaseResult;

/* The handle must belong to the caller's current allocation. Success requires
 * a matching CP receipt plus message and queue cleanup. On failure, consult
 * release_confirmed before deciding whether ownership is still unresolved.
 * Never resend a release whose request was sent and whose receipt is unknown. */
int csnd_dmm_osal_release(const CsndDmmOsal *osal, uint32_t handle, uint16_t sequence,
                          CsndDmmReleaseReceipt *receipt, CsndDmmOsalReleaseResult *result);
/* Exact local AP or remote CP DMM service, with the same correlated receipt. */
int csnd_dmm_osal_release_to(const CsndDmmOsal *osal, uint32_t service,
                            uint32_t handle, uint16_t sequence,
                            CsndDmmReleaseReceipt *receipt, CsndDmmOsalReleaseResult *result);

typedef struct {
    void *context;
    CsndDmmIoState (*allocate)(void *context, size_t bytes, CsndDmmAllocation *allocation);
    CsndDmmIoState (*write_ap)(void *context, const CsndDmmAllocation *target,
                              const uint8_t *source, size_t bytes);
    CsndDmmIoState (*copy_cp_to_ap)(void *context, uint32_t cp_address,
                                   const CsndDmmAllocation *readback, size_t bytes);
    CsndDmmIoState (*read_ap)(void *context, const CsndDmmAllocation *readback,
                             uint8_t *destination, size_t bytes, size_t *actual);
    int (*release)(void *context, uint32_t handle, CsndDmmReleaseReceipt *receipt);
} CsndDmmDmaOps;

typedef struct {
    CsndDmmPreflightResult target;
    CsndDmmAllocation readback;
    int readback_aliases_target;
    int target_release_deferred;
    int readback_release_deferred;
    int readback_release_attempted;
    int readback_release_status;
    CsndDmmReleaseReceipt target_receipt;
    CsndDmmReleaseReceipt readback_receipt;
} CsndDmmDmaResult;

/* Bind the native DMA service only in a matched firmware context.
 * FAILED_IDLE means no request or mapping is outstanding. An allocation
 * may still return a confirmed owned handle that needs release.
 * UNCONFIRMED leaves affected allocations in the result for the caller to
 * resolve, including a possible allocation whose handle is still unknown.
 * The release callback supplies the actual reply length and its first 16 bytes,
 * the request sequence, and the IDs of the request's dedicated queue and the
 * queue where it observed the reply. If readback release does not close
 * cleanly, the target release is deferred for the caller to resolve.
 */
CsndDmmPreflightStatus csnd_dmm_preflight_slot1_dma(
    const CsndDmmDmaOps *ops, const uint8_t *encoded, size_t bytes,
    uint8_t *readback, size_t readback_capacity, CsndDmmDmaResult *result);

#define CSND_SLOT1_CAPTURE_HEADER_BYTES 272u
#define CSND_SLOT1_CAPTURE_BYTES (CSND_SLOT1_CAPTURE_HEADER_BYTES + CSND_SLOT1_KIND3_BYTES)

typedef struct {
    uint8_t nonce[16];
    uint8_t identity_sha256[32];
    uint8_t cp_sha256[32];
    uint8_t slot_record_sha256[32];
    uint8_t encoded_sha256[32];
} CsndDmmCaptureIdentity;

/* Encode a completed preflight for the host verifier. The caller supplies the
 * session identity and disjoint buffers, then exports the returned bytes.
 */
int csnd_dmm_encode_slot1_capture(const CsndDmmCaptureIdentity *identity,
                                  const CsndDmmDmaResult *result,
                                  const uint8_t *readback, size_t bytes,
                                  uint8_t *capture, size_t capacity);

#endif
