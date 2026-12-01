#ifndef CUSTOM_SOUND_FREESTANDING_STRING_H
#define CUSTOM_SOUND_FREESTANDING_STRING_H

#include <stddef.h>

void *memset(void *destination, int value, size_t count);
void *memcpy(void *destination, const void *source, size_t count);
int memcmp(const void *left, const void *right, size_t count);

#endif
