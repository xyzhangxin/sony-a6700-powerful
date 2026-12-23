#ifndef PB_PERSISTENT_STRUCTURE_H
#define PB_PERSISTENT_STRUCTURE_H
/* Bound to the core. Packages cannot supply guard offsets, compatibility
 * digests, or normalization rules. No ownership of these read-only sectors. */
struct pb_native_guard {
    u64 offset;
    u32 dev, start, size, stride, first, count;
};
#include "pb_native_guards.inc"
_Static_assert(sizeof(pb_native_guards)/sizeof(*pb_native_guards)==120, "Structural guard inventory");
_Static_assert(sizeof(pb_native_digests)/sizeof(*pb_native_digests)==140, "Compatibility inventory");

static int pb_persistent_structure(void) {
    long fd[PB_FLASH_DEV_COUNT]={-1,-1,-1};
    u8 sector[512], hash[32];
    int ok=0;
    for(u32 i=0;i<120;++i) {
        const struct pb_native_guard *g=pb_native_guards+i;
        if(g->dev>=PB_FLASH_DEV_COUNT || g->first>=140 || g->count>140-g->first ||
           !g->stride || g->stride>512 || 512%g->stride || g->start+g->size>g->stride) goto close_all;
        if(fd[g->dev]<0)
            fd[g->dev]=pb_sc(SYS_OPENAT,AT_FDCWD,(long)pb_flash_devices[g->dev],O_RDONLY|O_CLOEXEC,0,0,0);
        if(fd[g->dev]<0 || !pb_pread_exact(fd[g->dev],sector,512,g->offset)) goto close_all;
        if(g->size) for(u32 base=0;base<512;base+=g->stride)
            memset(sector+base+g->start,0,g->size);
        pb_sha256_calc(sector,512,hash);
        u32 k=0;
        for(;k<g->count;k++) if(pb_memeq(hash,pb_native_digests[g->first+k],32)) break;
        if(k==g->count) goto close_all;
    }
    ok=1;
close_all:
    for(u32 d=0;d<PB_FLASH_DEV_COUNT;++d)
        if(fd[d]>=0 && pb_sc(SYS_CLOSE,fd[d],0,0,0,0,0)) ok=0;
    return ok;
}
#endif
