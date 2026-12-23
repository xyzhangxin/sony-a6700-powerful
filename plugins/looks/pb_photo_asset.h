#ifndef PB_PHOTO_ASSET_H
#define PB_PHOTO_ASSET_H
#include "pb_clook_photo.h"
#include "pb_look_asset_caption.h"
#include "pb_clook_legacy_icons.h"

/* Run once per validated asset change, outside capture and drawing. The
 * consumer supplies the digest of the asset that actually reached the bank. */
static int pb_photo_prepare(struct pb_photo_look *out,const u8 *file,u32 n,
                            const u8 bank_sha[32],u32 slot) {
    const struct pb_look_file_hdr *hdr=0;
    const struct pb_look_meta *meta=0;
    const struct pb_look_payload *payload=0;
    const u8 *icon=0;
    if (!out || !bank_sha || !slot || slot>PB_CLOOK_CUSTOM_SLOTS ||
        pb_look_validate(file,n,&hdr,&meta,&icon,&payload) || !icon || !payload ||
        !meta->short_label[0] || !meta->makernote_tag[0]) return 0;
    struct pb_photo_look prepared={0};
    pb_sha256_calc(file,n,prepared.asset_sha);
    if (!pb_memeq(bank_sha,prepared.asset_sha,32)) return 0;
    const char *name=meta->name_utf8;
    for (u32 i=0;i<sizeof(pb_look_builtins)/sizeof(*pb_look_builtins);++i)
        if (pb_memeq(prepared.asset_sha,pb_look_builtins[i].sha,32)) {
            name=pb_look_builtins[i].name;
            break;
        }
    if (hdr->version==PB_LOOK_CATALOG_VER) {
        memcpy(prepared.mask,icon,PB_LOOK_ICON_BYTES);
    } else {
        const u8 *ink=0;
        for (u32 k=0;k<sizeof(c6_legacy)/sizeof(*c6_legacy);++k)
            if (pb_memeq(prepared.asset_sha,c6_legacy[k].digest,32)) ink=c6_legacy[k].ink;
        if (!ink) return 0;
        for (u32 j=0;j<PB_LOOK_ICON_BYTES;++j)
            prepared.mask[j]=((ink[j>>3]>>(j&7))&1u)?255:0;
    }
    for (u32 i=0;i<5 && meta->short_label[i];++i) {
        u8 c=meta->short_label[i];
        if (i>=4 || !((c>='A'&&c<='Z') || (c>='0'&&c<='9') ||
                        (i && (c=='+'||c=='='||c=='-')))) return 0;
    }
    u32 len=0;
    while (len<sizeof prepared.tag && meta->makernote_tag[len]) ++len;
    if (len==sizeof prepared.tag) return 0;
    pb_strcopy(prepared.name,name,sizeof prepared.name);
    pb_strcopy(prepared.label,meta->short_label,sizeof prepared.label);
    pb_strcopy(prepared.tag,meta->makernote_tag,sizeof prepared.tag);
    pb_sha256_calc((const u8 *)payload,sizeof *payload,prepared.color_sha);
    pb_sha256_calc(prepared.mask,PB_LOOK_ICON_BYTES,prepared.mask_sha);
    prepared.version=(u8)hdr->version;
    prepared.slot=(u8)slot;
    *out=prepared;
    return 1;
}

/* The owner must provide an immutable per-exposure record. Never substitute
 * the current menu item, the latest preview or a time-based estimate. */
struct pb_photo_event {
    u64 generation, exposure;
    u32 formats, user, cp_mode, preview;
    u8 asset_sha[32];
    int8_t tunes[8];
    char taken[20];
};
static int pb_photo_capture(struct pb_photo_job *job,const struct pb_photo_look *asset,
                            const struct pb_photo_event *event) {
    if (!event || !asset || event->preview || !event->user || event->user>6 ||
        event->cp_mode!=PB_CLOOK_CP_MODE_BASE+asset->slot-1 ||
        !pb_memeq(asset->asset_sha,event->asset_sha,32)) return 0;
    struct pb_photo_look shot=*asset;
    shot.generation=event->generation;
    shot.exposure=event->exposure;
    shot.user=(u8)event->user;
    shot.cp_mode=(u8)event->cp_mode;
    memcpy(shot.tunes,event->tunes,8);
    return pb_photo_begin(job,&shot,event->formats,event->taken);
}
#endif
