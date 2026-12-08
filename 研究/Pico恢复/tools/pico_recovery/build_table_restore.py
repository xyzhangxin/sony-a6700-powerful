"""One authenticated RAM catalog for all remaining fixed snapshot chunks."""
import argparse,hashlib,json,struct
from pathlib import Path
from build_probe import replace_once
from prefix259 import validate as completed_prefix
from compile_sha_payload import compile_image
from sha256_aligned import header,vector_source
from prepare import ROOT,file_sha,save_json
HERE=Path(__file__).resolve().parent

def bridge():
    text=(HERE/'full_write_bridge.inc').read_text(encoding='utf-8')
    text=replace_once(text,'#include "private_full_batch.h"',
        '#include "private_full_batch.h"\nextern u32 full_sha_ce_supported;\nextern void full_sha_probe(void);\nstatic u32 full_manifest_loaded;\nstatic struct full_chunk full_cached_chunk;')
    text=replace_once(text,'SHA256 s;u8 digest[32];sha_init(&s);sha_add(&s,data,bytes);sha_end(&s,digest);',
        'u64 saved=full_sha_begin();SHA256 s;u8 digest[32];sha_init(&s);sha_add(&s,data,bytes);sha_end(&s,digest);full_sha_close(saved);')
    text=replace_once(text,'    u8 cid[16],ext[512];','    full_sha_probe();if(!full_manifest_loaded || !full_sha_ce_supported)return -11;\n    u8 cid[16],ext[512];')
    text=replace_once(text,'if(args[8] || value>=FULL_CHUNK_COUNT || full_write_identity())',
        'if(args[8] || value<FULL_MIN_INDEX || value>=FULL_CHUNK_COUNT || full_write_identity())')
    text=text.replace('75000','135000').replace('85000','145000').replace('90000','150000')
    text=replace_once(text,'    want=full_chunks[full_index].sectors*512;',
        '''    const struct full_chunk *source=full_chunks+full_index;
    u32 expected_dev=full_index<3728?0:(full_index<3736?2:1);
    u32 expected_start=(full_index<3728?3727-full_index:(full_index<3736?3735-full_index:3743-full_index))*1024u;
    if(source->dev!=expected_dev || source->start!=expected_start || source->sectors!=1024){full_stopped=1;fb_fail("fixed catalog row differs");return;}
    full_cached_chunk.dev=source->dev;full_cached_chunk.start=source->start;full_cached_chunk.sectors=source->sectors;
    for(u32 i=0;i<32;i++)full_cached_chunk.digest[i]=source->digest[i];
    want=full_cached_chunk.sectors*512;''')
    text=replace_once(text,'full_chunks[full_index].digest','full_cached_chunk.digest')
    text=replace_once(text,'SHA256 s;u8 digest[32];u32 done=0;sha_init(&s);',
        'u64 saved=full_sha_begin();SHA256 s;u8 digest[32];u32 done=0;sha_init(&s);')
    text=replace_once(text,'if(mmc_read_blocks(c->start+done,full_verify_buf,count)!=MMC_OK)return -7;',
        'if(mmc_read_blocks(c->start+done,full_verify_buf,count)!=MMC_OK){full_sha_close(saved);return -7;}')
    text=replace_once(text,'sha_end(&s,digest);return full_same(digest,c->digest,32)?0:-8;',
        'sha_end(&s,digest);full_sha_close(saved);return full_same(digest,c->digest,32)?0:-8;')
    text=replace_once(text,'const struct full_chunk *c=full_chunks+full_index;','const struct full_chunk *c=&full_cached_chunk;')
    text+='''
static void full_manifest(void) {
    u32 user,boot,got=0,want=sizeof(full_chunks);char line[16];
    if(full_manifest_loaded || full_stopped || full_resumed || full_age_ms()>=135000 || full_geometry(&user,&boot)) {
        fb_fail("fixed manifest unavailable");return;
    }
    hex_format(line,want,8);line[8]=0;fb_reply("DATA",line);
    while(got<want){u32 n=want-got;if(n>4096)n=4096;u32 amount=usb_bulk_recv((u8 *)full_chunks+got,n);
        if(!amount || amount>n || full_age_ms()>=145000){full_stopped=1;fb_fail("fixed manifest receive failed");return;}got+=amount;
    }
    full_manifest_loaded=1;
    if(full_write_identity()){full_stopped=1;fb_fail("fixed manifest unit/hash invalid");return;}
    full_index=FULL_MIN_INDEX;full_receipt(0);fb_okay("fixed full catalog authenticated");
}
static void full_stats(void) {
    if(!full_manifest_loaded || full_stopped){fb_fail("fixed catalog not authenticated");return;}
    char line[40];u32 n=str_append(line,0,sizeof(line),"FULLAGE ");n+=hex_format(line+n,full_age_ms(),8);line[n]=0;
    fb_info(line);full_receipt(0);fb_okay("fixed full catalog alive");
}
'''
    return text

def build(preparation,out,writer=False):
    p,out=Path(preparation).resolve(),Path(out).resolve();old,snapshot,rows,audit=completed_prefix(p)
    if out.exists() or out.parent!=p:raise ValueError('Use new private output')
    packed=b''.join(struct.pack('<III',r['dev'],r['start'],r['sectors'])+bytes.fromhex(r['sha256']) for r in rows)
    assert len(rows)==3744 and len(packed)==164736
    out.mkdir();(out/'fixed-table.bin').write_bytes(packed);src=out/'source';src.mkdir();base=p/'full-read-candidate/source'
    for name in ('main.c','no_cp.c','sdhci.c','usb.c','private_full_identity.h'):(src/name).write_bytes((base/name).read_bytes())
    (src/'sha256_runtime.c').write_bytes((HERE/'sha256_runtime.c').read_bytes());(src/'sha256_armv8.c').write_text(vector_source(),encoding='ascii',newline='\n')
    (src/'fl23_sha256.h').write_text(header(p),encoding='ascii',newline='\n');(src/'full_write_bridge.inc').write_text(bridge(),encoding='ascii',newline='\n')
    digest=hashlib.sha256(packed).digest()
    (src/'private_full_batch.h').write_text('''#define FULL_BATCH_NUMBER 0u
#define FULL_CHUNK_COUNT 3744u
#define FULL_MIN_INDEX 259u
#define FULL_BOOT_CONFIG 8u
struct full_chunk { unsigned dev,start,sectors;unsigned char digest[32]; };
static struct {struct full_chunk chunks[FULL_CHUNK_COUNT];unsigned char cushion[512];} full_table DMA_SECTION;
#define full_chunks full_table.chunks
static const unsigned char full_table_digest[32]={'''+','.join(f'0x{b:02x}' for b in digest)+'};\n',encoding='ascii',newline='\n')
    text=(base/'fastboot.c').read_text(encoding='utf-8');at=text.index('static void cmd_oem(');text=text[:at]+'#include "full_write_bridge.inc"\n'+text[at:]
    commands='    if(str_eq(args,"full manifest")){full_manifest();return;}\n    if(str_eq(args,"full stats")){full_stats();return;}\n'
    if writer:commands+='    if((rest=str_after(args,"full resume "))!=0){full_resume(rest);return;}\n    if(str_eq(args,"full stage")){full_stage();return;}\n    if(str_eq(args,"full commit")){full_commit();return;}\n    if(str_eq(args,"full pause")){full_pause();return;}\n'
    text=replace_once(text,'    const char *rest;\n    if (str_eq(args,"partition"))','    const char *rest;\n'+commands+'    if (str_eq(args,"partition"))')
    product='A6700-RAW-TABLE-WRITE1' if writer else 'A6700-RAW-TABLE-READ1'
    text=replace_once(text,'fb_okay("A6700-RAW-FULL-READ1");',f'fb_okay("{product}");');(src/'fastboot.c').write_text(text,encoding='ascii',newline='\n')
    elf,binary,symbols=compile_image(p,out,'table-payload')
    forbidden=['cmd_flash','cmd_download','cmd_exec','cmd_poke','system_reset','cetus_bring_up','darwin_write_block']+([] if writer else ['mmc_write_blocks'])
    if set(forbidden)&symbols.keys():raise ValueError('Unexpected table payload operation')
    sources=[Path(__file__),HERE/'full_write_bridge.inc',HERE/'sha256_aligned.py',HERE/'sha256_accel.py',HERE/'sha256_armv8.c',HERE/'sha256_runtime.c',HERE/'compile_sha_payload.py']
    m=dict(product=product,storage_data_writes=writer,fixed_table_sha256=hashlib.sha256(packed).hexdigest(),fixed_table_bytes=len(packed),
        minimum_resume_index=259,rows=rows,snapshot_directory=snapshot.name,snapshot_manifest_sha256=old['snapshot_manifest_sha256'],unit_sha256=old['unit_sha256'],
        prefix_audit_sha256=file_sha(p/'full-prefix259-audit.json'),maximum_native_commit_age_ms=150000,watchdog_register_access=False,
        binary=dict(bytes=binary.stat().st_size,sha256=file_sha(binary)),ELF_sha256=file_sha(elf),symbols=symbols,absent_symbols=forbidden,
        source_bindings={str(s.relative_to(ROOT)):file_sha(s) for s in sources},generated_source_bindings={s.name:file_sha(s) for s in src.iterdir()})
    save_json(out/'manifest.json',m);print(json.dumps({k:m[k] for k in ('product','storage_data_writes','fixed_table_bytes','binary')}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--writer',action='store_true')
    a=p.parse_args();build(a.preparation,a.out,a.writer)
