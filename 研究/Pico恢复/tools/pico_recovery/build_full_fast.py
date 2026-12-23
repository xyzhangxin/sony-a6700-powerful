"""Compile accelerated continuation of the frozen same-unit full raw plan."""
import argparse,hashlib,json,struct
from pathlib import Path
from build_probe import replace_once
from prepare import ROOT,save_json,file_sha
from prefix99 import validate_prefix
from compile_sha_payload import compile_image
from sha256_accel import accelerated_header
HERE=Path(__file__).resolve().parent

def bridge(preparation):
    text=(HERE/'full_write_bridge.inc').read_text(encoding='utf-8')
    text=replace_once(text,'#include "private_full_batch.h"','#include "private_full_batch.h"\nextern unsigned int full_sha_ce_supported;\nextern void full_sha_probe(void);')
    text=replace_once(text,'SHA256 s;u8 digest[32];sha_init(&s);sha_add(&s,data,bytes);sha_end(&s,digest);',
        'u64 saved=full_sha_begin();SHA256 s;u8 digest[32];sha_init(&s);sha_add(&s,data,bytes);sha_end(&s,digest);full_sha_close(saved);')
    text=replace_once(text,'    u8 cid[16],ext[512];','    full_sha_probe();if(!full_sha_ce_supported)return -11;\n    u8 cid[16],ext[512];')
    text=replace_once(text,'if(args[8] || value>=FULL_CHUNK_COUNT || full_write_identity())',
        'if(args[8] || value<FULL_MIN_INDEX || value>=FULL_CHUNK_COUNT || full_write_identity())')
    text=replace_once(text,'SHA256 s;u8 digest[32];u32 done=0;sha_init(&s);',
        'u64 saved=full_sha_begin();SHA256 s;u8 digest[32];u32 done=0;sha_init(&s);')
    text=replace_once(text,'if(mmc_read_blocks(c->start+done,full_verify_buf,count)!=MMC_OK)return -7;',
        'if(mmc_read_blocks(c->start+done,full_verify_buf,count)!=MMC_OK){full_sha_close(saved);return -7;}')
    text=replace_once(text,'sha_end(&s,digest);return full_same(digest,c->digest,32)?0:-8;',
        'sha_end(&s,digest);full_sha_close(saved);return full_same(digest,c->digest,32)?0:-8;')
    return text

def build(preparation,out):
    p,out=Path(preparation).resolve(),Path(out).resolve();old,snapshot,prefix,audit=validate_prefix(p)
    if out.parent!=p or out.exists():raise ValueError('Use new private continuation output')
    source=p/audit['plan_directory'];out.mkdir();batches=[]
    for record in old['batches']:
        n=record['number'];old_m=json.loads((source/record['directory']/'manifest.json').read_text(encoding='utf-8'))
        d=out/record['directory'];d.mkdir();src=d/'source';src.mkdir();base=source/record['directory']/'source'
        for name in ('main.c','no_cp.c','sdhci.c','usb.c','private_full_identity.h'):(src/name).write_bytes((base/name).read_bytes())
        min_index=99 if n==0 else 0
        (src/'private_full_batch.h').write_bytes((base/'private_full_batch.h').read_bytes()+f'\n#define FULL_MIN_INDEX {min_index}u\n'.encode())
        for name in ('sha256_runtime.c','sha256_armv8.c'):(src/name).write_bytes((HERE/name).read_bytes())
        (src/'fl23_sha256.h').write_text(accelerated_header(p),encoding='ascii',newline='\n')
        (src/'full_write_bridge.inc').write_text(bridge(p),encoding='utf-8',newline='\n')
        product=f'A6700-RAW-FULL-F{n:02d}'
        text=replace_once((base/'fastboot.c').read_text(encoding='utf-8'),f'fb_okay("{old_m["product"]}");',f'fb_okay("{product}");')
        (src/'fastboot.c').write_text(text,encoding='utf-8',newline='\n')
        elf,binary,symbols=compile_image(p,d,'full-write')
        forbidden=old_m['absent_symbols']
        if set(forbidden)&symbols.keys() or 'full_commit' not in symbols:raise ValueError('Unexpected continuation command surface')
        sources=[Path(__file__),HERE/'full_write_bridge.inc',HERE/'compile_sha_payload.py',HERE/'sha256_accel.py',HERE/'sha256_runtime.c',HERE/'sha256_armv8.c']
        m=dict(old_m,product=product,schema='d6700/fixed-full-fast-batch/1',minimum_resume_index=min_index,
            inherited_prefix_rows=99,hardware_SHA2_required=True,binary=dict(file=binary.name,bytes=binary.stat().st_size,sha256=file_sha(binary)),
            ELF=dict(file=elf.name,sha256=file_sha(elf)),symbols=symbols,
            source_bindings={str(path.relative_to(ROOT)):file_sha(path) for path in sources},
            generated_source_bindings={path.name:file_sha(path) for path in src.iterdir()})
        save_json(d/'manifest.json',m);batches.append(dict(record,manifest_sha256=file_sha(d/'manifest.json'),binary_sha256=m['binary']['sha256']))
        print(f'FAST_BUILD_BATCH {n+1}/{len(old["batches"])}',flush=True)
    plan=dict(old,schema='d6700/fixed-full-fast-plan/1',status='OFFLINE_CONTINUATION_BUILT',batches=batches,
        inherited_prefix_rows=99,inherited_prefix_bytes=99*512*1024,remaining_rows=3744-99,
        old_plan_directory=source.name,old_plan_sha256=file_sha(source/'plan.json'),
        prefix_audit_sha256=file_sha(p/'full-slow-prefix-audit.json'),already_completed_rows_replayed=False,hardware_SHA2_required=True,
        requires_read_only_benchmark_and_independent_prefix_cold_read=True)
    save_json(out/'plan.json',plan);print(json.dumps({k:plan[k] for k in ('status','inherited_prefix_rows','remaining_rows')}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();build(a.preparation,a.out)
