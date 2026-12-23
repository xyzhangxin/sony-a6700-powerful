#ifndef TEST_CUSTOM_SOUND_HOST_H
#define TEST_CUSTOM_SOUND_HOST_H

#include "custom_sound_storage.h"

#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>

typedef enum {
    FAIL_NONE = 0,
    FAIL_WRITE_ONCE,
    FAIL_FSYNC_FILE_ONCE,
    FAIL_FSYNC_DIR_ONCE,
    FAIL_CLOSE_ONCE,
    FAIL_RENAME_TEMP_ONCE,
    FAIL_RENAME_RESTORE_ONCE,
    FAIL_EINTR_WRITE_ONCE,
    FAIL_RENAME_TEMP_AND_RESTORE_ONCE
} FailureMode;

typedef struct {
    char root[256];
    FailureMode failure;
    size_t short_write;
} Host;

static const char *translate(Host *host, const char *path) {
    static char outputs[4][512];
    static unsigned int slot;
    char *output = outputs[slot++ % 4];
    const char *name = strrchr(path, '/');
    if (strcmp(path, "/setting/csnd") == 0) {
        snprintf(output, 512, "%s/csnd", host->root);
    } else {
        snprintf(output, 512, "%s/csnd/%s", host->root, name ? name + 1 : path);
    }
    return output;
}

static int host_open(void *context, const char *path, CsndOpenMode mode) {
    Host *host = context;
    int flags = mode == CSND_OPEN_WRITE ? O_WRONLY | O_CREAT | O_TRUNC : O_RDONLY;
#ifdef O_CLOEXEC
    flags |= O_CLOEXEC;
#endif
#ifdef O_DIRECTORY
    if (mode == CSND_OPEN_DIRECTORY) flags |= O_DIRECTORY;
#endif
    {
        int fd = open(translate(host, path), flags, 0600);
        if (getenv("CSND_DEBUG")) fprintf(stderr, "open %s mode %d = %d errno %d\n", translate(host, path), mode, fd, errno);
        return fd;
    }
}

static long host_read(void *context, int fd, void *data, size_t bytes) {
    (void)context;
    return read(fd, data, bytes);
}

static long host_write(void *context, int fd, const void *data, size_t bytes) {
    Host *host = context;
    if (host->failure == FAIL_WRITE_ONCE) {
        host->failure = FAIL_NONE;
        errno = EIO;
        return -1;
    }
    if (host->failure == FAIL_EINTR_WRITE_ONCE) {
        host->failure = FAIL_NONE;
        errno = EINTR;
        return -1;
    }
    if (host->short_write && bytes > host->short_write) bytes = host->short_write;
    {
        long result = write(fd, data, bytes);
        if (getenv("CSND_DEBUG")) fprintf(stderr, "write = %ld errno %d\n", result, errno);
        return result;
    }
}

static int host_close(void *context, int fd) {
    Host *host = context;
    int status = close(fd);
    if (getenv("CSND_DEBUG")) fprintf(stderr, "close = %d errno %d\n", status, errno);
    if (host->failure == FAIL_CLOSE_ONCE) {
        host->failure = FAIL_NONE;
        errno = EIO;
        return -1;
    }
    return status;
}

static int host_fsync(void *context, int fd) {
    Host *host = context;
    struct stat info;
    int is_directory = fstat(fd, &info) == 0 && S_ISDIR(info.st_mode);
    if ((is_directory && host->failure == FAIL_FSYNC_DIR_ONCE) ||
        (!is_directory && host->failure == FAIL_FSYNC_FILE_ONCE)) {
        host->failure = FAIL_NONE;
        errno = EIO;
        return -1;
    }
    /* macOS does not provide Linux directory-fsync semantics on every local FS.
     * Model the successful directory barrier here; failure paths remain injected. */
    if (getenv("CSND_DEBUG")) fprintf(stderr, "fsync dir=%d\n", is_directory);
    return is_directory ? 0 : fsync(fd);
}

static int host_rename(void *context, const char *from, const char *to) {
    Host *host = context;
    if ((host->failure == FAIL_RENAME_TEMP_ONCE ||
         host->failure == FAIL_RENAME_TEMP_AND_RESTORE_ONCE) && strstr(from, ".tmp")) {
        host->failure = host->failure == FAIL_RENAME_TEMP_AND_RESTORE_ONCE ?
                        FAIL_RENAME_RESTORE_ONCE : FAIL_NONE;
        errno = EIO;
        return -1;
    }
    if (host->failure == FAIL_RENAME_RESTORE_ONCE && strstr(from, ".bak")) {
        host->failure = FAIL_NONE;
        errno = EIO;
        return -1;
    }
    {
        int result = rename(translate(host, from), translate(host, to));
        if (getenv("CSND_DEBUG")) fprintf(stderr, "rename %s -> %s = %d errno %d\n", translate(host, from), translate(host, to), result, errno);
        return result;
    }
}

static int host_remove(void *context, const char *path) {
    {
        int result = unlink(translate((Host *)context, path));
        if (getenv("CSND_DEBUG")) fprintf(stderr, "unlink %s = %d errno %d\n", translate((Host *)context, path), result, errno);
        return result;
    }
}

static int host_mkdir(void *context, const char *path, unsigned int mode) {
    {
        int result = mkdir(translate((Host *)context, path), mode);
        if (getenv("CSND_DEBUG")) fprintf(stderr, "mkdir %s = %d errno %d\n", translate((Host *)context, path), result, errno);
        return result;
    }
}

static int host_error(void *context) {
    (void)context;
    return errno;
}

static CsndStorageOps make_ops(Host *host) {
    CsndStorageOps ops = {
        host, host_open, host_read, host_write, host_close, host_fsync,
        host_rename, host_remove, host_mkdir, host_error
    };
    return ops;
}

static int prepare(Host *host) {
    char template[] = "/tmp/csnd-storage-XXXXXX";
    memset(host, 0, sizeof(*host));
    if (!mkdtemp(template)) return -1;
    snprintf(host->root, sizeof(host->root), "%s", template);
    return 0;
}

static void cleanup(Host *host) {
    const char *names[] = {"selection.bin", "selection.tmp", "selection.bak",
                           "volume.bin", "volume.tmp", "volume.bak",
                           "slot1.bin", "slot1.tmp", "slot1.bak",
                           "slot2.bin", "slot2.tmp", "slot2.bak"};
    char path[512];
    for (size_t i = 0; i < 12; ++i) {
        snprintf(path, sizeof(path), "%s/csnd/%s", host->root, names[i]);
        unlink(path);
    }
    snprintf(path, sizeof(path), "%s/csnd", host->root);
    rmdir(path);
    rmdir(host->root);
}

static int put_file(Host *host, const char *name, const void *data, size_t bytes) {
    char path[512];
    int fd;
    snprintf(path, sizeof(path), "%s/csnd", host->root);
    if (mkdir(path, 0700) < 0 && errno != EEXIST) return -1;
    snprintf(path, sizeof(path), "%s/csnd/%s", host->root, name);
    fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0600);
    if (fd < 0) return -1;
    if (write(fd, data, bytes) != (ssize_t)bytes) {
        close(fd);
        return -1;
    }
    return close(fd);
}

static int file_equals(Host *host, const char *name, const char *expected) {
    char path[512], buffer[128];
    int fd;
    ssize_t count;
    size_t length = strlen(expected);
    snprintf(path, sizeof(path), "%s/csnd/%s", host->root, name);
    fd = open(path, O_RDONLY);
    if (fd < 0) return 0;
    count = read(fd, buffer, sizeof(buffer));
    close(fd);
    return count == (ssize_t)length && memcmp(buffer, expected, length) == 0;
}

static int validate_text(void *context, const void *data, size_t bytes) {
    const char *expected = context;
    return bytes == strlen(expected) && memcmp(data, expected, bytes) == 0 ? 0 : -1;
}

#define CHECK(condition) do { if (!(condition)) { \
    fprintf(stderr, "%s:%d: check failed: %s\n", __func__, __LINE__, #condition); \
    return 1; } } while (0)


#endif
