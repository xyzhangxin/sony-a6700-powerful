#ifndef PB_CUSTOM_SOUND_ASSETS_H
#define PB_CUSTOM_SOUND_ASSETS_H
#include "pb_freestanding.h"
#include "pb_json.h"
#define SYS_MKDIRAT 34
#define SYS_UNLINKAT 35
#define PB_WAV_MAX_BYTES (44u + 48000u * 2u)
#define CSND_ASSET_APP_ID "com.powerbox.custom_sound"
static long pb_validate_wav_24k(const u8 *buf, u64 sz, u32 *out_dur_ms) {
    if (!buf || sz < 46u || sz > PB_WAV_MAX_BYTES) return -22;
    if (!pb_memeq(buf, (const u8 *)"RIFF", 4) || !pb_memeq(buf + 8, (const u8 *)"WAVE", 4)) return -22;
    u16 fmt = (u16)(buf[20] | ((u16)buf[21] << 8));
    u16 ch  = (u16)(buf[22] | ((u16)buf[23] << 8));
    u32 sr  = (u32)buf[24] | ((u32)buf[25] << 8) | ((u32)buf[26] << 16) | ((u32)buf[27] << 24);
    u16 bps = (u16)(buf[34] | ((u16)buf[35] << 8));
    if (fmt != 1u || ch != 1u || sr != 24000u || bps != 16u) return -22;
    u32 samples = (u32)((sz - 44u) / 2u);
    u32 dur = (samples * 1000u) / 24000u;
    if (dur < 10u || dur > 2000u) return -22;
    if (sz & 1u || !pb_memeq(buf + 36, (const u8 *)"data", 4u)) return -22;
    u32 riff = (u32)buf[4] | ((u32)buf[5] << 8) | ((u32)buf[6] << 16) | ((u32)buf[7] << 24);
    u32 frames = (u32)buf[40] | ((u32)buf[41] << 8) | ((u32)buf[42] << 16) | ((u32)buf[43] << 24);
    if ((u64)riff + 8u != sz || (u64)frames + 44u != sz) return -22;
    if (out_dur_ms) *out_dur_ms = dur;
    return 0;
}

static u32 pb_crc32_step(u32 crc, const u8 *p, u64 n) {
    u32 c = ~crc;
    for (u64 i = 0; i < n; ++i) {
        c ^= p[i];
        for (u32 b = 0; b < 8u; ++b) c = (c >> 1) ^ (0xedb88320u & -(c & 1u));
    }
    return ~c;
}

static void pb_csnd_put32(u8 *b, u32 off, u32 v) {
    b[off] = (u8)(v & 0xFFu); b[off + 1] = (u8)((v >> 8) & 0xFFu);
    b[off + 2] = (u8)((v >> 16) & 0xFFu); b[off + 3] = (u8)((v >> 24) & 0xFFu);
}

static u32 pb_csnd_get32(const u8 *b, u32 off) {
    return (u32)b[off] | ((u32)b[off + 1] << 8) | ((u32)b[off + 2] << 16) | ((u32)b[off + 3] << 24);
}

static long pb_read_head(const char *path, u8 *buf, u64 cap, u64 *out_len) {
    if (!path || !buf || !cap) return -22;
    long fd = pb_sc(SYS_OPENAT, AT_FDCWD, (long)path, O_RDONLY | O_CLOEXEC, 0, 0, 0);
    if (fd < 0) return fd;
    u64 got = 0;
    for (u32 tries = 0; got < cap && tries < 64u; ++tries) {
        long r = pb_sc(SYS_READ, fd, (long)(buf + got), (long)(cap - got), 0, 0, 0);
        if (r == -4) continue;
        if (r <= 0) break;
        got += (u64)r;
    }
    (void)pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
    if (out_len) *out_len = got;
    return 0;
}

static long pb_csnd_write_all(long fd, const u8 *buf, u64 sz) {
    u64 done = 0;
    for (u32 tries = 0; done < sz && tries < 2048u; ++tries) {
        long w = pb_sc(SYS_WRITE, fd, (long)(buf + done), (long)(sz - done), 0, 0, 0);
        if (w == -4) continue;
        if (w <= 0 || (u64)w > sz - done) return -5;
        done += (u64)w;
    }
    return done == sz ? 0 : -5;
}

static void pb_csnd_make_path(char out[48], u32 slot, const char *ext) {
    struct pb_buf b;
    jb_init(&b, out, 48u);
    jb_str(&b, "/setting/csnd/slot");
    jb_u64(&b, slot);
    jb_str(&b, ext);
}

/* Atomically mirror a validated 24kHz WAV slot into /setting/csnd/slot<N>.bin (CSND v2). */
static long pb_csnd_write_slot(u32 slot, const char *raw_label, const u8 *wav, u64 wav_len) {
    if (slot < 1u || slot > 10u || !wav || wav_len < 46u || wav_len > 512u * 1024u) return -22;
    (void)pb_sc(SYS_MKDIRAT, AT_FDCWD, (long)"/setting/csnd", 0755, 0, 0, 0);

    char label[64];
    memset(label, 0, sizeof(label));
    if (raw_label && raw_label[0] && raw_label[0] != '.' && raw_label[0] != ' ') {
        u32 k = 0;
        for (u32 i = 0; raw_label[i] && k + 1u < sizeof(label); ++i) {
            u8 c = (u8)raw_label[i];
            if (c < 0x20u || c == '/' || c == '\\' || c == 0x7Fu) continue;
            if (c == '.' && raw_label[i + 1] == '.') continue;
            label[k++] = (char)c;
        }
        label[k] = 0;
    }
    if (!label[0]) {
        struct pb_buf lb;
        jb_init(&lb, label, sizeof(label));
        jb_str(&lb, "slot"); jb_u64(&lb, slot);
    }
    u32 nlen = pb_strlen(label, sizeof(label) - 1u);
    if (!nlen) return -22;

    char p_bin[48], p_tmp[48];
    pb_csnd_make_path(p_bin, slot, ".bin");
    pb_csnd_make_path(p_tmp, slot, ".tmp");

    u32 seq = 1u;
    {
        u8 prev_hdr[128];
        u64 plen = 0;
        if (pb_read_head(p_bin, prev_hdr, sizeof(prev_hdr), &plen) == 0 && plen >= 32u &&
            pb_memeq(prev_hdr, (const u8 *)"CSND", 4u) && pb_csnd_get32(prev_hdr, 4u) == 2u &&
            pb_csnd_get32(prev_hdr, 8u) == slot && pb_csnd_get32(prev_hdr, 28u) == 2u) {
            u32 old_seq = pb_csnd_get32(prev_hdr, 12u) & 0x0FFFFFFFu;
            if (old_seq > 0u && old_seq < 0x0FFFFFFEu) seq = old_seq + 1u;
        }
    }
    u32 gen = (slot << 28) | seq;
    u32 total = 128u + nlen + (u32)wav_len;

    u8 hdr[128];
    memset(hdr, 0, sizeof(hdr));
    memcpy(hdr, "CSND", 4u);
    pb_csnd_put32(hdr, 4u, 2u);
    pb_csnd_put32(hdr, 8u, slot);
    pb_csnd_put32(hdr, 12u, gen);
    pb_csnd_put32(hdr, 16u, (u32)wav_len);
    pb_csnd_put32(hdr, 20u, nlen);
    pb_csnd_put32(hdr, 24u, total);
    pb_csnd_put32(hdr, 28u, 2u);
    pb_sha256_calc(wav, (u32)wav_len, hdr + 32u);

    u32 crc = pb_crc32_step(0u, hdr, 64u);
    crc = pb_crc32_step(crc, hdr + 68u, 60u);
    crc = pb_crc32_step(crc, (const u8 *)label, nlen);
    crc = pb_crc32_step(crc, wav, wav_len);
    pb_csnd_put32(hdr, 64u, crc);

    long fd = pb_sc(SYS_OPENAT, AT_FDCWD, (long)p_tmp, 0x80241 /* O_WRONLY|O_CREAT|O_TRUNC|O_CLOEXEC */, 0600, 0, 0);
    if (fd < 0) return fd;
    long wrc = pb_csnd_write_all(fd, hdr, 128u);
    if (!wrc) wrc = pb_csnd_write_all(fd, (const u8 *)label, nlen);
    if (!wrc) wrc = pb_csnd_write_all(fd, wav, wav_len);
    if (!wrc && pb_sc(SYS_FSYNC, fd, 0, 0, 0, 0, 0) < 0) wrc = -5;
    (void)pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
    if (wrc != 0) {
        (void)pb_sc(SYS_UNLINKAT, AT_FDCWD, (long)p_tmp, 0, 0, 0, 0);
        return wrc;
    }
    long rrc = pb_sc(SYS_RENAMEAT, AT_FDCWD, (long)p_tmp, AT_FDCWD, (long)p_bin, 0, 0);
    if (rrc != 0) {
        (void)pb_sc(SYS_UNLINKAT, AT_FDCWD, (long)p_tmp, 0, 0, 0, 0);
        return rrc;
    }
    long dfd = pb_sc(SYS_OPENAT, AT_FDCWD, (long)"/setting/csnd", O_RDONLY | O_DIRECTORY | O_CLOEXEC, 0, 0, 0);
    if (dfd >= 0) {
        (void)pb_sc(SYS_FSYNC, dfd, 0, 0, 0, 0, 0);
        (void)pb_sc(SYS_CLOSE, dfd, 0, 0, 0, 0, 0);
    }
    return 0;
}

static void jb_append_wav_assets(struct pb_buf *j, const char *app_id) {
    char adir[96], wpath[160], npath[160], nbuf[72];
    pb_strcopy(adir, "/setting/pb/assets/" CSND_ASSET_APP_ID, sizeof(adir));
    (void)app_id;
    u32 first = 1;
    int check_csnd = 1;
    for (u32 sl = 1u; sl <= 10u; ++sl) {
        struct pb_buf bw, bn;
        jb_init(&bw, wpath, sizeof(wpath));
        jb_str(&bw, adir); jb_str(&bw, "/slot"); if (sl < 10u) jb_raw(&bw, "0", 1); jb_u64(&bw, sl); jb_str(&bw, ".wav");
        long sz = -1;
        memset(nbuf, 0, sizeof(nbuf));
        long fd = pb_sc(SYS_OPENAT, AT_FDCWD, (long)wpath, O_RDONLY | O_CLOEXEC, 0, 0, 0);
        if (fd >= 0) {
            sz = pb_sc(SYS_LSEEK, fd, 0, 2, 0, 0, 0);
            pb_sc(SYS_CLOSE, fd, 0, 0, 0, 0, 0);
            if (sz >= 46) {
                jb_init(&bn, npath, sizeof(npath));
                jb_str(&bn, adir); jb_str(&bn, "/slot"); if (sl < 10u) jb_raw(&bn, "0", 1); jb_u64(&bn, sl); jb_str(&bn, ".name");
                u64 nlen = 0;
                if (pb_read_all(npath, (u8 *)nbuf, sizeof(nbuf) - 1u, &nlen) != 0 || !nlen) {
                    jb_init(&bn, nbuf, sizeof(nbuf));
                    jb_str(&bn, "slot"); if (sl < 10u) jb_raw(&bn, "0", 1); jb_u64(&bn, sl); jb_str(&bn, ".wav");
                }
            }
        } else if (check_csnd) {
            /* Fallback: read pre-existing /setting/csnd/slot<N>.bin (CSND v2) */
            char cpath[48];
            pb_csnd_make_path(cpath, sl, ".bin");
            u8 chdr[200];
            u64 clen = 0;
            if (pb_read_head(cpath, chdr, sizeof(chdr), &clen) == 0 && clen > 128u &&
                pb_memeq(chdr, (const u8 *)"CSND", 4u) && pb_csnd_get32(chdr, 4u) == 2u &&
                pb_csnd_get32(chdr, 8u) == sl && pb_csnd_get32(chdr, 28u) == 2u) {
                u32 wbytes = pb_csnd_get32(chdr, 16u);
                u32 nbytes = pb_csnd_get32(chdr, 20u);
                if (wbytes >= 46u && nbytes > 0u) {
                    sz = (long)wbytes;
                    u32 copy_n = nbytes < sizeof(nbuf) - 1u ? nbytes : (u32)(sizeof(nbuf) - 1u);
                    if (128u + copy_n <= clen) memcpy(nbuf, chdr + 128u, copy_n);
                }
            }
        }
        if (sz < 46) continue;
        u32 dur_ms = (u32)(((u64)(sz - 44) / 2u) * 1000u / 24000u);
        if (!first) jb_raw(j, ",", 1);
        first = 0;
        jb_str(j, "{\"slot\":"); jb_u64(j, sl);
        jb_str(j, ",\"name\":"); jb_qstr(j, nbuf);
        jb_str(j, ",\"bytes\":"); jb_u64(j, (u64)sz);
        jb_str(j, ",\"duration_ms\":"); jb_u64(j, dur_ms);
        jb_str(j, "}");
    }
}


static void csnd_asset_path(char path[160], u32 slot, const char *ext) {
    struct pb_buf b; jb_init(&b,path,160u);
    jb_str(&b,"/setting/pb/assets/" CSND_ASSET_APP_ID "/slot");
    if(slot<10u)jb_raw(&b,"0",1u);jb_u64(&b,slot);jb_str(&b,ext);
}
static long csnd_remove(const char *path) {
    long rc=pb_sc(SYS_UNLINKAT,AT_FDCWD,(long)path,0,0,0,0);
    return rc==-2 ? 0:rc;
}
static long csnd_asset_delete(u32 slot) {
    char path[160];
    const char *exts[]={".wav",".wav.tmp",".name"};
    for(u32 i=0;i<3u;i++){csnd_asset_path(path,slot,exts[i]);long rc=csnd_remove(path);if(rc)return rc;}
    char legacy[48];pb_csnd_make_path(legacy,slot,".tmp");long rc=csnd_remove(legacy);if(rc)return rc;
    pb_csnd_make_path(legacy,slot,".bin");rc=csnd_remove(legacy);if(rc)return rc;
    pb_csnd_make_path(legacy,slot,".bak");return csnd_remove(legacy);
}
static long csnd_asset_write(struct pb_resource_request *r) {
    long rc=pb_validate_wav_24k(r->input,r->input_bytes,&r->duration_ms);if(rc)return rc;
    const char *dirs[]={"/setting/pb","/setting/pb/assets","/setting/pb/assets/" CSND_ASSET_APP_ID};
    for(u32 i=0;i<3u;i++)(void)pb_sc(SYS_MKDIRAT,AT_FDCWD,(long)dirs[i],0755,0,0,0);
    char stage[160],dest[160];csnd_asset_path(stage,r->slot,".wav.tmp");csnd_asset_path(dest,r->slot,".wav");
    rc=pb_write_sync(stage,r->input,r->input_bytes);if(rc)return rc;
    rc=pb_sc(SYS_RENAMEAT,AT_FDCWD,(long)stage,AT_FDCWD,(long)dest,0,0);if(rc)return rc;
    csnd_asset_path(dest,r->slot,".name");const char *label=(r->name&&r->name[0])?r->name:"custom.wav";
    rc=pb_write_sync(dest,(const u8*)label,pb_strlen(label,63u));if(rc)return rc;
    return pb_csnd_write_slot(r->slot,label,r->input,r->input_bytes);
}
static long csnd_asset_read(struct pb_resource_request *r) {
    if(!r->output||r->output_cap<PB_WAV_MAX_BYTES+256u)return -27;
    char path[160];csnd_asset_path(path,r->slot,".wav");u64 len=0;
    long rc=pb_read_all(path,r->output,r->output_cap,&len);
    if(rc==-2){
        char legacy[48];pb_csnd_make_path(legacy,r->slot,".bin");
        rc=pb_read_all(legacy,r->output,r->output_cap,&len);if(rc)return rc;
        const u8 *bytes=r->output;
        if(len<128u||!pb_memeq(bytes,(const u8*)"CSND",4u)||pb_csnd_get32(bytes,4u)!=2u||pb_csnd_get32(bytes,8u)!=r->slot||pb_csnd_get32(bytes,28u)!=2u)return -22;
        u32 names=pb_csnd_get32(bytes,20u),size=pb_csnd_get32(bytes,16u);
        if(!names||names>72u||size>PB_WAV_MAX_BYTES||len!=128u+(u64)names+size||pb_csnd_get32(bytes,24u)!=len)return -22;
        u8 sha[32];pb_sha256_calc(bytes+128u+names,size,sha);
        u32 crc=pb_crc32_step(0u,bytes,64u);crc=pb_crc32_step(crc,bytes+68u,len-68u);
        if(!pb_memeq(sha,bytes+32u,32u)||crc!=pb_csnd_get32(bytes,64u))return -74;
        for(u32 i=0;i<size;i++)r->output[i]=r->output[128u+names+i];len=size;
    }else if(rc)return rc;
    rc=pb_validate_wav_24k(r->output,len,&r->duration_ms);if(rc)return rc;
    r->output_bytes=len;pb_strcopy(r->content_type,"audio/wav",sizeof(r->content_type));return 0;
}
static long csnd_resources(struct pb_resource_request *r) {
    if(!r||r->version!=PB_RESOURCE_ABI)return -95;
    r->output_bytes=0;
    if(r->action==PB_RESOURCE_DESCRIBE||r->action==PB_RESOURCE_LIST){
        if(!r->output||r->output_cap<4096u)return -27;
        struct pb_buf j;jb_init(&j,(char*)r->output,r->output_cap);
        if(r->action==PB_RESOURCE_DESCRIBE)jb_str(&j,"{\"kind\":\"wav_slots\",\"slots\":10,\"accept\":\".wav,audio/wav\",\"hint\":\"24kHz / 16-bit 单声道 PCM WAV, 10-2000ms\"}");
        else {jb_str(&j,"[");jb_append_wav_assets(&j,CSND_ASSET_APP_ID);jb_str(&j,"]");}
        r->output_bytes=j.len;pb_strcopy(r->content_type,"application/json",sizeof(r->content_type));return 0;
    }
    if(r->action==PB_RESOURCE_CLEANUP){
        for(u32 i=1u;i<=10u;i++){long rc=csnd_asset_delete(i);if(rc)return rc;}
        const char *extra[]={"/setting/csnd/selection.bin","/setting/csnd/selection.tmp","/setting/csnd/selection.bak","/setting/csnd/.shutter-autoload-pending","/setting/csnd/.shutter-autoload-quarantine"};
        for(u32 i=0;i<5u;i++){long rc=csnd_remove(extra[i]);if(rc)return rc;}
        (void)pb_sc(SYS_UNLINKAT,AT_FDCWD,(long)"/setting/csnd",0x200,0,0,0);return 0;
    }
    if(r->slot<1u||r->slot>10u)return -22;
    if(r->action==PB_RESOURCE_READ)return csnd_asset_read(r);
    if(r->action==PB_RESOURCE_WRITE)return csnd_asset_write(r);
    if(r->action==PB_RESOURCE_DELETE)return csnd_asset_delete(r->slot);
    return -95;
}
#endif
