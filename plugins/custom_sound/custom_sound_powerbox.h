#ifndef CUSTOM_SOUND_POWERBOX_H
#define CUSTOM_SOUND_POWERBOX_H
#include "pb_menu_hub.h"
#define CSND_PB_HUB_OFFSET 1408u
/* Shared only by the sound adapter and its own resident host. */
#define CSND_WAKE_REPORT_OFFSET 1440u
#define CSND_WAKE_REPORT_MAGIC 0x57414b31u
#define CSND_WAKE_REPORT_WORDS 12u
#define CSND_PB_HUB_MAGIC 0x314255484d425050ULL
#endif
