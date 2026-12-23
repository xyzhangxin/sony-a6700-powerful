#ifndef PB_CUSTOM_SOUND_DIAGNOSTIC_H
#define PB_CUSTOM_SOUND_DIAGNOSTIC_H
#define PB_CSND_DIAGNOSTIC_SERVICE "pb.csnd.diagnostics"
struct pb_csnd_diagnostics {
    u32 version, word_count;
    u64 boot_generation;
    const u64 *words;
};
#endif
