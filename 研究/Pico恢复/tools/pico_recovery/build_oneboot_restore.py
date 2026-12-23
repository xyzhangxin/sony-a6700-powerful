"""Prepare a separate whole-image, start-at-zero one-boot restore candidate.

Execution still requires a successful long read-only runtime qualification.
No MCU counter/config writes are added; only the reviewed fixed read query.
"""
import argparse,json
from pathlib import Path
from build_probe import replace_once
from compile_sha_payload import compile_image
from table_restore_session import validate
from prepare import ROOT,file_sha,save_json

HERE=Path(__file__).resolve().parent
PRODUCT='A6700-RAW-ONEBOOT-WRITE1'

def build(preparation,out):
    p,out=Path(preparation).resolve(),Path(out).resolve();m,_=validate(p,p/'table-restore-qualified-v2')
    if out.exists() or out.parent!=p:raise ValueError('Use a new private build directory')
    old=p/'table-restore-qualified-v2';out.mkdir();src=out/'source';src.mkdir()
    for path in (old/'source').iterdir():
        if path.is_file():(src/path.name).write_bytes(path.read_bytes())
    (out/'fixed-table.bin').write_bytes((old/'fixed-table.bin').read_bytes())
    header=(src/'private_full_batch.h').read_text(encoding='utf-8')
    (src/'private_full_batch.h').write_text(replace_once(header,'#define FULL_MIN_INDEX 259u','#define FULL_MIN_INDEX 0u'),encoding='utf-8',newline='\n')
    text=(src/'full_write_bridge.inc').read_text(encoding='utf-8')
    text=text.replace('135000','850000').replace('145000','880000').replace('150000','900000')
    text=replace_once(text,'static u32 full_age_ms(void) {return timer_ticks()/(TIMER0_HZ/1000u);}',
        '''static u32 one_expired;
void one_clock_poll(void) {if(timer_ticks()>=900000u*(TIMER0_HZ/1000u))one_expired=1;}
static u32 full_age_ms(void) {one_clock_poll();return one_expired?0xffffffffu:timer_ticks()/(TIMER0_HZ/1000u);}''')
    text=replace_once(text,'if(args[8] || value<FULL_MIN_INDEX || value>=FULL_CHUNK_COUNT || full_write_identity())',
        'if(args[8] || value!=0 || value>=FULL_CHUNK_COUNT || full_write_identity())')
    text=replace_once(text,'if(!full_resumed || full_stopped || full_staged || full_index>=FULL_CHUNK_COUNT ||',
        'if(!full_resumed || full_stopped || full_staged || full_writes!=full_index || full_index>=FULL_CHUNK_COUNT ||')
    text=replace_once(text,'if(!full_resumed || full_stopped || !full_staged || full_index>=FULL_CHUNK_COUNT ||',
        'if(!full_resumed || full_stopped || !full_staged || full_writes!=full_index || full_index>=FULL_CHUNK_COUNT ||')
    text=replace_once(text,'if(full_stopped || full_staged || !full_resumed) {fb_fail("full pause unavailable");return;}',
        'if(full_stopped || full_staged || !full_resumed || full_index!=FULL_CHUNK_COUNT || full_writes!=FULL_CHUNK_COUNT) {fb_fail("complete one-boot image required");return;}')
    (src/'full_write_bridge.inc').write_text(text,encoding='utf-8',newline='\n')
    main=(src/'main.c').read_text(encoding='utf-8')
    main='extern void one_clock_poll(void);\n'+replace_once(main,'void diag_tick(void) {','void diag_tick(void) {\n    one_clock_poll();')
    (src/'main.c').write_text(main,encoding='utf-8',newline='\n')
    text=(src/'fastboot.c').read_text(encoding='utf-8')
    text=replace_once(text,'fb_okay("A6700-RAW-TABLE-WRITE1");',f'fb_okay("{PRODUCT}");')
    text=replace_once(text,'    const char *rest;\n    if(str_eq(args,"full manifest"))',
        '''    const char *rest;
    if(str_eq(args,"darwin")) {
        u32 user,boot;if(full_geometry(&user,&boot)){fb_fail("fixed Darwin unit mismatch");return;}
        darwin_init();cmd_darwin_state();return;
    }
    if(str_eq(args,"full manifest"))''')
    (src/'fastboot.c').write_text(text,encoding='utf-8',newline='\n')
    ref=p/'pinned-upstream/payloads/fastboot'
    (src/'darwin.c').write_bytes((ref/'src/darwin.c').read_bytes())
    with (src/'no_cp.c').open('a',encoding='utf-8') as f:f.write('\n#include "darwin.c"\n')
    elf,binary,symbols=compile_image(p,out,'table-payload')
    forbidden=['cmd_flash','cmd_download','cmd_exec','cmd_poke','system_reset','cetus_bring_up','darwin_write_block','cmd_darwin_poke','cmd_darwin_peek']
    if set(forbidden)&symbols.keys():raise ValueError('Unexpected one-boot operation')
    bindings=[Path(__file__),ref/'src/darwin.c',ref/'include/darwin.h']
    save_json(out/'manifest.json',dict(schema='d6700/one-boot-fixed-full-restore/1',product=PRODUCT,storage_data_writes=True,
        fixed_table_sha256=m['fixed_table_sha256'],fixed_table_bytes=m['fixed_table_bytes'],rows=m['rows'],minimum_resume_index=0,
        snapshot_directory=m['snapshot_directory'],snapshot_manifest_sha256=m['snapshot_manifest_sha256'],unit_sha256=m['unit_sha256'],
        start_only_at_zero=True,maximum_storage_write_calls=3744,partial_pause_allowed=False,maximum_native_commit_age_ms=900000,
        native_deadline_latched_before_timer_wrap=True,watchdog_control_writes=False,Darwin_fixed_read_queries=True,
        requires_1000_second_hardware_runtime_before_execution=True,base_writer_manifest_sha256=file_sha(old/'manifest.json'),
        binary=dict(bytes=binary.stat().st_size,sha256=file_sha(binary)),ELF_sha256=file_sha(elf),symbols=symbols,absent_symbols=forbidden,
        source_bindings={str(v.relative_to(ROOT)):file_sha(v) for v in bindings},generated_source_bindings={v.name:file_sha(v) for v in src.iterdir()}))
    print(json.dumps(dict(product=PRODUCT,binary_bytes=binary.stat().st_size,first_index=0,rows=3744,hardware_execution_qualified=False)))

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--preparation',type=Path,required=True);a.add_argument('--out',type=Path,required=True);v=a.parse_args();build(v.preparation,v.out)
