"""Compare legacy versus aligned SHA compression in one read-only payload."""
import argparse,json
from pathlib import Path
from build_probe import replace_once
from full_backup_session import validate_reader
from compile_sha_payload import compile_image
from sha256_aligned import header,vector_source
from prepare import ROOT,save_json,file_sha
HERE=Path(__file__).resolve().parent
PRODUCT='A6700-RAW-ALIGNED-PROBE1'
def build(preparation,out):
    p,out=Path(preparation).resolve(),Path(out).resolve();_,identity,_=validate_reader(p,p/'full-read-candidate')
    if out.exists() or out.parent!=p:raise ValueError('Use new private output')
    out.mkdir();src=out/'source';src.mkdir();base=p/'full-read-candidate/source'
    for name in ('main.c','no_cp.c','sdhci.c','usb.c','private_full_identity.h'):(src/name).write_bytes((base/name).read_bytes())
    for name in ('sha256_runtime.c','cache_runtime.inc'):(src/name).write_bytes((HERE/name).read_bytes())
    legacy=(HERE/'sha256_armv8.c').read_text(encoding='utf-8').replace('constants','legacy_constants').replace('full_sha256_block_ce','full_sha256_block_ce_legacy')
    (src/'sha256_armv8.c').write_text(legacy+'\n'+vector_source(),encoding='ascii',newline='\n')
    sha=header(p);sha=replace_once(sha,'extern unsigned int full_sha_use_ce;',
        'extern unsigned int full_sha_use_ce,aligned_force_legacy;\nextern void full_sha256_block_ce_legacy(unsigned int*,const unsigned char*);')
    sha=replace_once(sha,'if(full_sha_use_ce)full_sha256_block_ce(s->h,p);else sha_block_scalar(s,p);',
        'if(full_sha_use_ce){if(aligned_force_legacy)full_sha256_block_ce_legacy(s->h,p);else full_sha256_block_ce(s->h,p);}else sha_block_scalar(s,p);')
    (src/'fl23_sha256.h').write_text(sha,encoding='ascii',newline='\n')
    bridge=(HERE/'cache_benchmark_bridge.inc').read_text(encoding='utf-8')
    bridge=replace_once(bridge,'static u32 cache_benchmark_done;','static u32 cache_benchmark_done;\nu32 aligned_force_legacy;')
    bridge=replace_once(bridge,'rx=timer_ticks()-start;start=timer_ticks();cache_hash',
        'rx=timer_ticks()-start;aligned_force_legacy=1;start=timer_ticks();cache_hash')
    bridge=replace_once(bridge,'entered=1;active=cache_control();','aligned_force_legacy=0;entered=1;active=cache_control();')
    (src/'cache_benchmark_bridge.inc').write_text(bridge,encoding='ascii',newline='\n')
    text=(base/'fastboot.c').read_text(encoding='utf-8');at=text.index('static void cmd_oem(')
    text=text[:at]+'#include "cache_benchmark_bridge.inc"\n'+text[at:]
    text=replace_once(text,'    const char *rest;\n    if (str_eq(args,"partition"))',
        '    const char *rest;\n    if(str_eq(args,"benchmark cache")){cache_benchmark();return;}\n    if (str_eq(args,"partition"))')
    text=replace_once(text,'fb_okay("A6700-RAW-FULL-READ1");',f'fb_okay("{PRODUCT}");')
    (src/'fastboot.c').write_text(text,encoding='ascii',newline='\n');elf,binary,symbols=compile_image(p,out,'cache-probe')
    forbidden=('mmc_write_blocks','cmd_flash','cmd_download','cmd_exec','cmd_poke','system_reset','cetus_bring_up','darwin_write_block')
    if set(forbidden)&symbols.keys():raise ValueError('Aligned benchmark contains writer')
    files=[Path(__file__),HERE/'compile_sha_payload.py',HERE/'sha256_aligned.py',HERE/'sha256_accel.py',HERE/'sha256_runtime.c',HERE/'sha256_armv8.c',HERE/'cache_runtime.inc',HERE/'cache_benchmark_bridge.inc']
    m=dict(product=PRODUCT,storage_data_writes=False,watchdog_register_access=False,legacy_then_aligned_SHA=True,
        unit_sha256=identity['cid_sha256'],binary=dict(bytes=binary.stat().st_size,sha256=file_sha(binary)),ELF_sha256=file_sha(elf),symbols=symbols,
        source_bindings={str(s.relative_to(ROOT)):file_sha(s) for s in files},generated_source_bindings={s.name:file_sha(s) for s in src.iterdir()},absent_symbols=list(forbidden))
    save_json(out/'manifest.json',m);print(json.dumps({k:m[k] for k in ('product','storage_data_writes','binary')}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();build(a.preparation,a.out)
