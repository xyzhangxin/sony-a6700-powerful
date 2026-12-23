"""Full raw reader plus fixed, read-only Darwin counter/reload diagnostics."""
import argparse,json,subprocess
from pathlib import Path
from elftools.elf.elffile import ELFFile
from prepare import ROOT,PIN,file_sha,save_json
from build_probe import BIN_TOOLS,replace_once
from full_backup_session import validate_reader

HERE=Path(__file__).resolve().parent
PRODUCT='A6700-RAW-DARWIN-READ1'

def build(preparation,out):
    p,out=Path(preparation).resolve(),Path(out).resolve();old,identity,_=validate_reader(p,p/'full-read-candidate')
    if out.exists() or out.parent!=p:raise ValueError('Use a new private build directory')
    for name,digest in json.loads(PIN.read_text(encoding='utf-8'))['files'].items():
        if file_sha(p/'pinned-upstream'/name)!=digest:raise ValueError('Pinned source changed')
    ref=p/'pinned-upstream/payloads/fastboot';base=p/'full-read-candidate/source';out.mkdir();src=out/'source';src.mkdir()
    for name in ('main.c','no_cp.c','sdhci.c','usb.c','private_full_identity.h'):(src/name).write_bytes((base/name).read_bytes())
    text=(base/'fastboot.c').read_text(encoding='utf-8')
    text=replace_once(text,'    if (str_eq(args,"partition")) { full_report(); cmd_partition(); return; }',
        '''    if(str_eq(args,"darwin")) {
        u32 user,boot;
        if(full_geometry(&user,&boot)){fb_fail("fixed Darwin query unit/geometry mismatch");return;}
        darwin_init();cmd_darwin_state();return;
    }
    if (str_eq(args,"partition")) { full_report(); cmd_partition(); return; }''')
    text=replace_once(text,'fb_okay("A6700-RAW-FULL-READ1");',f'fb_okay("{PRODUCT}");')
    (src/'fastboot.c').write_text(text,encoding='utf-8',newline='\n')
    flags=['-target','aarch64-none-elf','-march=armv8-a','-mgeneral-regs-only','-mstrict-align','-ffreestanding','-fno-builtin',
        '-fno-stack-protector','-fno-pic','-fno-common','-ffunction-sections','-fdata-sections','-O2','-g','-I'+str(ref/'include'),'-I'+str(src)]
    sources=[src/n for n in ('main.c','no_cp.c','fastboot.c','sdhci.c','usb.c')]
    sources += [ref/'src'/n for n in ('start.S','delay.c','led.c','usb_phy.c','dwc3.c','spacc.c','darwin.c')]
    objects=[]
    for source in sources:
        obj=out/(source.stem+'.o');objects.append(obj)
        result=subprocess.run([str(BIN_TOOLS/'clang.exe'),*flags,'-c',str(source),'-o',str(obj)],capture_output=True,text=True)
        if result.returncode:raise RuntimeError(result.stderr)
    elf,binary=out/'full-read.elf',out/'full-read.bin'
    result=subprocess.run([str(BIN_TOOLS/'ld.lld.exe'),'-T',str(ref/'fastboot.ld'),'--gc-sections','--build-id=none','-o',str(elf),*map(str,objects)],capture_output=True,text=True)
    if result.returncode:raise RuntimeError(result.stderr)
    subprocess.run([str(BIN_TOOLS/'llvm-objcopy.exe'),'-O','binary',str(elf),str(binary)],check=True,capture_output=True)
    with elf.open('rb') as f:
        e=ELFFile(f);symbols={s.name:int(s['st_value']) for s in e.get_section_by_name('.symtab').iter_symbols() if s['st_shndx']!='SHN_UNDEF'}
        if e.header['e_entry']!=0xfe020000:raise ValueError('Wrong fixed entry')
    forbidden=['mmc_write_blocks','cmd_flash','cmd_download','cmd_exec','cmd_poke','system_reset','darwin_write_block','cmd_darwin_poke','cmd_darwin_peek','cetus_bring_up']
    if set(forbidden)&symbols.keys() or binary.stat().st_size>65536:raise ValueError('Diagnostic writer present or image too large')
    bindings=[Path(__file__),ref/'src/darwin.c',ref/'include/darwin.h']
    save_json(out/'manifest.json',dict(schema='d6700/darwin-counter-reader/1',product=PRODUCT,unit_sha256=identity['cid_sha256'],
        base_reader_manifest_sha256=file_sha(p/'full-read-candidate/manifest.json'),storage_data_writes=False,watchdog_control_writes=False,
        Darwin_commands=[dict(opcode=22,address=0x200026fc,bytes=4,write_flag=False),dict(opcode=22,address=0x2000003c,bytes=3,write_flag=False)],
        binary=dict(bytes=binary.stat().st_size,sha256=file_sha(binary)),ELF_sha256=file_sha(elf),symbols=symbols,absent_symbols=forbidden,
        source_bindings={str(v.relative_to(ROOT)):file_sha(v) for v in bindings},generated_source_bindings={v.name:file_sha(v) for v in src.iterdir()}))
    print(json.dumps(dict(product=PRODUCT,binary_bytes=binary.stat().st_size,storage_data_writes=0,watchdog_control_writes=0)))

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--preparation',type=Path,required=True);a.add_argument('--out',type=Path,required=True);v=a.parse_args();build(v.preparation,v.out)
