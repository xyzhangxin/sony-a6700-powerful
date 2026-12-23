#ifndef CUSTOM_SOUND_STORAGE_H
#define CUSTOM_SOUND_STORAGE_H

#include <stddef.h>
#include <stdint.h>
#include "custom_sound_slots.h"

/* A6700 AArch64 Linux flag candidates, independently checked against its
 * libc/app binaries. Host tests use the semantic modes below instead. */
enum {
    CSND_A6700_READ_FLAGS = 0x88000,
    CSND_A6700_WRITE_FLAGS = 0x88241,
    CSND_A6700_DIR_FLAGS = 0x8c000,
    CSND_A6700_EINTR = 4,
    CSND_A6700_ENOENT = 2,
    CSND_A6700_EEXIST = 17,
    CSND_A6700_FILE_MODE = 0600,
    CSND_A6700_DIR_MODE = 0700,
    CSND_STORAGE_RETRIES = 16
};

typedef enum {
    CSND_OPEN_READ = 0,
    CSND_OPEN_WRITE = 1,
    CSND_OPEN_DIRECTORY = 2
} CsndOpenMode;

typedef struct {
    void *context;
    int (*open)(void *context, const char *path, CsndOpenMode mode);
    long (*read)(void *context, int fd, void *data, size_t bytes);
    long (*write)(void *context, int fd, const void *data, size_t bytes);
    int (*close)(void *context, int fd);
    int (*fsync)(void *context, int fd);
    int (*rename)(void *context, const char *from, const char *to);
    int (*remove)(void *context, const char *path);
    int (*mkdir)(void *context, const char *path, unsigned int mode);
    int (*error_code)(void *context);
} CsndStorageOps;

enum {
    CSND_STORAGE_OK = 0,
    CSND_STORAGE_NOT_FOUND = 1,
    CSND_STORAGE_INVALID = 2,
    CSND_STORAGE_IO = 3,
    CSND_STORAGE_LIMIT = 4
};

typedef struct {
    int from_backup;
    int rollback_failure;
    int load_status;
} CsndStorageResult;

typedef struct {
    const char *directory;
    const char *primary;
    const char *temporary;
    const char *backup;
} CsndStoragePaths;

CsndStoragePaths csnd_storage_settings_paths(void);
CsndStoragePaths csnd_storage_volume_paths(void);
CsndStoragePaths csnd_storage_slot_paths(uint32_t slot);

int csnd_storage_publish_named(const CsndStorageOps *ops, const CsndStoragePaths *paths,
                               const void *data, size_t bytes, int loaded_from_backup,
                               CsndStorageResult *result);
int csnd_storage_load_named(const CsndStorageOps *ops, const CsndStoragePaths *paths,
                            void *buffer, size_t capacity,
                            int (*validate)(void *context, const void *data, size_t bytes),
                            void *validate_context, size_t *loaded_bytes,
                            CsndStorageResult *result);

/* Publish a complete, already validated candidate. The previous committed
 * snapshot remains intact until the new primary is renamed and the directory
 * is synced. loaded_from_backup preserves that only valid backup generation. */
int csnd_storage_publish(const CsndStorageOps *ops, const void *data, size_t bytes,
                         int loaded_from_backup, CsndStorageResult *result);

/* Read at most capacity bytes. The caller owns a buffer of capacity+1 bytes so
 * oversized input is rejected. validate returns zero only for a valid snapshot.
 * Primary is attempted first, then backup. No valid record is reported absent
 * or corrupt; never expose partial data as a successful load. */
int csnd_storage_load(const CsndStorageOps *ops, void *buffer, size_t capacity,
                      int (*validate)(void *context, const void *data, size_t bytes),
                      void *validate_context, size_t *loaded_bytes,
                      CsndStorageResult *result);

#endif
