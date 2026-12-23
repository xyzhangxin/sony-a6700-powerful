"""Generate a separately qualified SHA header without changing frozen inputs."""
from pathlib import Path
from build_probe import replace_once

def accelerated_header(preparation):
    text=(Path(preparation)/'w1-bound-candidate/source/fl23_sha256.h').read_text(encoding='utf-8')
    text=replace_once(text,'static void sha_block(SHA256 *s,const u8 *p) {','static void sha_block_scalar(SHA256 *s,const u8 *p) {')
    marker='static void sha_init(SHA256 *s) {'
    wrapper='''extern unsigned int full_sha_use_ce;
extern void full_sha256_block_ce(unsigned int *state,const unsigned char *data);
extern unsigned long long full_sha_begin(void);
extern void full_sha_close(unsigned long long saved);
static void sha_block(SHA256 *s,const u8 *p) {
    if(full_sha_use_ce)full_sha256_block_ce(s->h,p);else sha_block_scalar(s,p);
}
'''
    text=replace_once(text,marker,wrapper+marker)
    text=replace_once(text,'    while(n) {\n        u32 count=64-s->used;',
        '    while(n) {\n        if(!s->used && n>=64) {sha_block(s,p);p+=64;n-=64;continue;}\n        u32 count=64-s->used;')
    return text
