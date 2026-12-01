#ifndef CUSTOM_SOUND_STORAGE_LINUX_H
#define CUSTOM_SOUND_STORAGE_LINUX_H

#include "custom_sound_storage.h"

/* One adapter belongs to one serialized worker. Raw Linux syscalls return
 * negative errno; CsndStorageOps exposes -1 plus a per-worker error code. */
typedef long (*CsndLinuxCall)(void *, long, long, long, long, long, long, long);
typedef struct {
    CsndLinuxCall call;
    void *context;
    int error;
} CsndStorageLinux;

int csnd_storage_linux_init(CsndStorageLinux *state, CsndStorageOps *ops,
                            CsndLinuxCall call, void *context);
/* Available only in the AArch64 build; no libc/TLS dependency. */
#if defined(__aarch64__)
long csnd_storage_linux_syscall(void *, long, long, long, long, long, long, long);
#endif

#endif
