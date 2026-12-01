#ifndef CUSTOM_SOUND_A6700_DMM_PROBE_H
#define CUSTOM_SOUND_A6700_DMM_PROBE_H
#include "custom_sound_dmm_preflight.h"

/* Fixed diagnostic ABI, used only on a fresh, independently loaded A1.
 * words: version, phase, status, uncertain, unload_safe, bind_status,
 * target handle/bus, staging handle/bus, DMA calls/status, release calls,
 * confirmed-release mask, readback bytes, matched, remaining handles,
 * Version 2 words[18..23]: allocation calls, last allocation raw return,
 * mmap calls, first failed syscall number/return, last allocation handle.
 * Version 3: target belongs to remote CP service 0x9061003c, staging to
 * local AP 0x61003c; two DMA calls (AP->CP, CP->AP) precede comparison.
 * Receipts preserve the actual correlated OSAL data. ABI size unchanged. */
typedef struct {
    uint64_t words[24];
    CsndDmmReleaseReceipt receipts[2];
    CsndDmmOsalReleaseResult releases[2];
    uint8_t readback[CSND_SLOT1_KIND3_BYTES];
} CsndA6700DmmProbeReport;

/* No menu, CP table or playback publication. Return -1 on any incomplete
 * operation. Caller MUST retain the A1 if words[4] is zero, even on failure.
 * Source must be disjoint from report. Not a runtime reinitialization API. */
int csnd_a6700_dmm_probe(const CsndDmmVendorImages *, const CsndDmmVendorImages *,
                         const uint8_t *, size_t, CsndA6700DmmProbeReport *);
/* Version 4: only remote allocation/release. words[14] is allocation reply
 * size, words[15] is allocation accepted, readback holds up to 40 raw bytes. */
int csnd_a6700_dmm_allocation_probe(const CsndDmmVendorImages *, const CsndDmmVendorImages *,
                         const uint8_t *, size_t, CsndA6700DmmProbeReport *);
#endif
