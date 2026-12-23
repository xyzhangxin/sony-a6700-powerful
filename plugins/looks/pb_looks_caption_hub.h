/* Presentation-only adapter for the ten Looks 2.0.1 slots. */
#include "pb_look_asset_caption.h"

static struct pb_look_caption looks_captions[PB_CLOOK_CUSTOM_SLOTS];
static const struct pb_host_api *looks_caption_host;

static void looks_record_caption(const struct pb_host_api *host,u32 index,
                                 const struct pb_look_meta *meta,const u8 *file,u32 size) {
    u8 digest[32];
    pb_sha256_calc(file,size,digest);
    pb_look_caption_init(&looks_captions[index],meta,digest,index+1);
    looks_caption_host=host;
}

static const char *looks_hub_text(u32 value,u32 first,void *ctx) {
    u32 sel=value;
    if (value>=first && value<first+PB_CLOOK_CUSTOM_SLOTS)
        sel=PB_CLOOK_CUSTOM_FIRST+(value-first);
    if (!ctx || sel<PB_CLOOK_CUSTOM_FIRST || sel>PB_CLOOK_EXT_LAST) return 0;
    const struct pb_clook_reg_entry *e=pb_clook_reg_lookup(ctx,sel);
    if (!e || e->owner_kind!=PB_CLOOK_OWNER_CUSTOM) return 0;
    const struct pb_look_caption *caption=looks_captions+(sel-PB_CLOOK_CUSTOM_FIRST);
    return caption->short_label[0] ? pb_look_caption_text(looks_caption_host,caption) : 0;
}

static const char *looks_radio_text(u32 value,void *ctx) {
    return looks_hub_text(value,PB_CLOOK_TITLE_RES_BASE,ctx);
}

static const char *looks_main_text(u32 title,u32 value,void *ctx) {
    /* v2 dispatches the resource title. The original callback also accepted the row ID. */
    if (title!=PB_CLOOK_TITLE_RES_BASE && title!=PB_CLOOK_MENU_ROW_ID) return 0;
    return looks_hub_text(value,PB_CLOOK_VALUE_RES_BASE,ctx);
}
