"""Build a read-only full reader plus fixed-size volatile hash timing probe."""
import argparse,json
from pathlib import Path
from build_probe import replace_once
from full_backup_session import validate_reader
from compile_sha_payload import compile_image
from sha256_accel import accelerated_header
from prepare import ROOT,save_json,file_sha
HERE=Path(__file__).resolve().parent
PRODUCT='A6700-RAW-FULL-HASH1'
def build(preparation,out):
    preparation,out=Path(preparation).resolve(),Path(out).resolve()
    reader,identity,_=validate_reader(preparation,preparation/'full-read-candidate')
    if out.exists() or out.parent!=preparation:raise ValueError('Use new private benchmark directory')
    out.mkdir();src=out/'source';src.mkdir();base=preparation/'full-read-candidate/source'
    for name in ('main.c','no_cp.c','sdhci.c','usb.c','private_full_identity.h'):(src/name).write_bytes((base/name).read_bytes())
    for name in ('sha256_runtime.c','sha256_armv8.c','hash_benchmark_bridge.inc'):(src/name).write_bytes((HERE/name).read_bytes())
    (src/'fl23_sha256.h').write_text(accelerated_header(preparation),encoding='ascii',newline='\n')
    text=(base/'fastboot.c').read_text(encoding='utf-8');at=text.index('static void cmd_oem(')
    text=text[:at]+'#include "hash_benchmark_bridge.inc"\n'+text[at:]
    text=replace_once(text,'    const char *rest;\n    if (str_eq(args,"partition"))',
        '    const char *rest;\n    if(str_eq(args,"benchmark hash")){benchmark_hash();return;}\n    if (str_eq(args,"partition"))')
    text=replace_once(text,'fb_okay("A6700-RAW-FULL-READ1");',f'fb_okay("{PRODUCT}");')
    (src/'fastboot.c').write_text(text,encoding='utf-8',newline='\n')
    elf,binary,symbols=compile_image(preparation,out,'hash-probe')
    forbidden=('mmc_write_blocks','cmd_flash','cmd_download','cmd_exec','cmd_poke','system_reset','cetus_bring_up','darwin_write_block')
    if set(forbidden)&symbols.keys():raise ValueError('Benchmark includes storage or execution command')
    source=[Path(__file__),HERE/'compile_sha_payload.py',HERE/'sha256_accel.py',HERE/'sha256_armv8.c',HERE/'sha256_runtime.c',HERE/'hash_benchmark_bridge.inc']
    m=dict(product=PRODUCT,storage_data_writes=False,unit_sha256=identity['cid_sha256'],
        binary=dict(bytes=binary.stat().st_size,sha256=file_sha(binary)),ELF_sha256=file_sha(elf),symbols=symbols,
        source_bindings={str(p.relative_to(ROOT)):file_sha(p) for p in source},
        generated_source_bindings={p.name:file_sha(p) for p in src.iterdir()},
        absent_symbols=list(forbidden),only_fixed_RAM_receive_bytes=512*1024,watchdog_register_access=False)
    save_json(out/'manifest.json',m);print(json.dumps({k:m[k] for k in ('product','storage_data_writes','binary')},ensure_ascii=False))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();build(a.preparation,a.out)
