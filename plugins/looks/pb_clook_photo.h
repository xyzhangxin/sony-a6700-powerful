/* ILCE-6700 2.00 still XMP adapter. No filesystem access or global selection.
 * The encoder owns the fresh packets. The caller must bind one immutable
 * snapshot to one exposure and supply both packets before a dual-file commit.
 * Never pass card files, preview frames or a snapshot of the current menu. */
#ifndef PB_CLOOK_PHOTO_H
#define PB_CLOOK_PHOTO_H
#include "pb_look_format.h"

struct pb_photo_look {
    uint64_t generation, exposure;
    uint8_t user, slot, version, cp_mode, preview;
    int8_t tunes[8];
    char name[64], label[8], tag[16];
    uint8_t asset_sha[32], color_sha[32], mask_sha[32], mask[PB_LOOK_ICON_BYTES];
};
struct pb_photo_packet { uint8_t *bytes; size_t len; };
struct pb_photo_text { uint8_t data[2048]; size_t used; };

int pb_photo_encode(const struct pb_photo_look *shot, uint64_t generation, uint64_t exposure,
                    struct pb_photo_packet jpg, struct pb_photo_packet arw, struct pb_photo_text *work);
int pb_photo_icon(const uint8_t *packet, size_t len, uint32_t available, uint32_t color_mode,
                  uint32_t resource, const uint8_t *original, size_t bytes, uint8_t *out, size_t capacity);

/* Event-owned prefixes (at most the first 128 KiB needed). The encoder
 * supplies a generation, an exposure ID and the EXIF timestamp for that ID.
 * The timestamp alone cannot identify a burst frame. 0 means pass through. */
int pb_photo_attach(const struct pb_photo_look *shot, uint64_t generation, uint64_t exposure,
                    const char taken[20], struct pb_photo_packet jpg, struct pb_photo_packet arw,
                    struct pb_photo_text *work);
int pb_photo_render(const uint8_t *file, size_t n, uint32_t available, uint32_t resource,
                    const uint8_t *original, size_t bytes, uint8_t *out, size_t capacity);

/* The capture owner supplies a fresh, zero-initialized job per exposure.
 * It retains both writable prefixes until finish returns, even during bursts.
 * A job is never reused for another exposure or retried after a refusal. */
#define PB_PHOTO_JPEG 1u
#define PB_PHOTO_ARW  2u
struct pb_photo_job {
    uint32_t state, formats;
    struct pb_photo_look shot;
    char taken[20];
};
struct pb_photo_part {
    uint64_t generation, exposure;
    struct pb_photo_packet prefix;
};
int pb_photo_begin(struct pb_photo_job *job, const struct pb_photo_look *s,
                   uint32_t formats, const char taken[20]);
int pb_photo_finish(struct pb_photo_job *job, uint64_t current_generation,
                    struct pb_photo_part jpg, struct pb_photo_part arw,
                    struct pb_photo_text *work);
int pb_photo_cancel(struct pb_photo_job *job);
/* A borrowed playback prefix and a private destination for this object only.
 * On a stale result the caller keeps the original image resource. */
int pb_photo_present(uint64_t selected, uint64_t loaded, const uint8_t *file, size_t n,
                     uint32_t available, uint32_t resource, const uint8_t *original,
                     size_t bytes, uint8_t *out, size_t capacity);
/* Use these for real ILCE-6700 originals. The event owner supplies the
 * original millisecond fraction independently from the delivery buffers. */
int pb_photo_finish_original(struct pb_photo_job *job, uint64_t current_generation,
                    struct pb_photo_part jpg, struct pb_photo_part arw,
                    struct pb_photo_text *work, uint32_t milliseconds);
int pb_photo_present_original(uint64_t selected, uint64_t loaded, const uint8_t *file, size_t n,
                     uint32_t available, uint32_t resource, const uint8_t *original,
                     size_t bytes, uint8_t *out, size_t capacity);
#endif
