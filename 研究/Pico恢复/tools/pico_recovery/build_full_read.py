"""Build a separate full-geometry raw reader from the qualified Q1 sources."""
import argparse,json,subprocess
from pathlib import Path
from elftools.elf.elffile import ELFFile
from prepare import ROOT,PIN,file_sha,save_json
from build_probe import BIN_TOOLS,original_fragments,replace_once
from w2_session import validate_w2,validate_execution_freeze

HERE=Path(__file__).resolve().parent
PRODUCT='A6700-RAW-FULL-READ1'
USER_SECTORS=0x3a4000
BOOT_SECTORS=0x2000

def build(preparation,out):
    preparation,out=Path(preparation).resolve(),Path(out).resolve()
    plan,p,identity,original,marker,manifests,payloads=validate_w2(preparation,preparation/'w2-pair-candidate')
    validate_execution_freeze(preparation,preparation/'w2-pair-candidate')
    audit=preparation/'w2-cold-independent-audit.json'
    if json.loads(audit.read_text(encoding='utf-8'))['status']!='W2_SINGLE_SECTOR_CHANGED_DATA_COLD_RESTORE_PASSED':
        raise ValueError('W2 physical closeout missing')
    if out.exists():raise ValueError('Build output already exists')
    pin=json.loads(PIN.read_text(encoding='utf-8'));upstream=preparation/'pinned-upstream'
    for name,digest in pin['files'].items():
        if file_sha(upstream/name)!=digest:raise ValueError('Pinned input changed')
    ref=upstream/'payloads/fastboot';base=preparation/'probe-build/source'
    fragments,replace_fn=original_fragments();text=(base/'fastboot.c').read_text(encoding='utf-8')
    resolver='''static int resolve_part(const char *name,u32 *dev,u32 *start,u32 *sectors,int *encrypted)
{
    u32 user,boot;
    if(full_geometry(&user,&boot)) return -1;
    if(encrypted)*encrypted=0;
    *start=0;
    if(str_eq(name,"nflasha")){*dev=0;*sectors=user;return 0;}
    if(str_eq(name,"nflashaB0")){*dev=1;*sectors=boot;return 0;}
    if(str_eq(name,"nflashaB1")){*dev=2;*sectors=boot;return 0;}
    return -1;
}'''
    start=text.index('static int resolve_part(')
    end=text.index('\n/*\n * `oem partition dump',start)
    text=replace_once(text,text[start:end],resolver+'\n')
    text=replace_once(text,resolver,'static int full_geometry(u32 *user,u32 *boot);\n'+resolver)
    text=replace_fn(text,'cmd_partition','''static void cmd_partition(void)
{
    u32 user,boot;
    if(full_geometry(&user,&boot)){fb_fail("full geometry/unit mismatch");return;}
    pt_header();pt_line("nflashaB0",0,boot,"raw");pt_line("nflashaB1",0,boot,"raw");
    pt_line("nflasha",0,user,"raw");fb_okay("");
}''')
    probe_body=(HERE/'probe_report.inc').read_text(encoding='utf-8')
    text=replace_once(text,probe_body,probe_body+'\n'+(HERE/'full_read_bridge.inc').read_text(encoding='utf-8'))
    text=replace_once(text,'recovery_probe_report(); cmd_partition();','full_report(); cmd_partition();')
    text=replace_once(text,'fb_okay("A6700-RAW-RECOVERY-PROBE1");',f'fb_okay("{PRODUCT}");')
    out.mkdir();src=out/'source';src.mkdir()
    cid=bytes.fromhex(identity['cid_register_bytes'])
    (src/'private_full_identity.h').write_text(
        f'#define FULL_USER_SECTORS 0x{USER_SECTORS:x}u\n#define FULL_BOOT_SECTORS 0x{BOOT_SECTORS:x}u\n'
        +'static const unsigned char full_expected_cid[16]={'+','.join(f'0x{b:02x}' for b in cid)+'};\n',encoding='ascii')
    for name in ('main.c','no_cp.c','sdhci.c','usb.c'):(src/name).write_bytes((base/name).read_bytes())
    (src/'fastboot.c').write_text(text,encoding='utf-8',newline='\n')
    flags=['-target','aarch64-none-elf','-march=armv8-a','-mgeneral-regs-only','-mstrict-align',
        '-ffreestanding','-fno-builtin','-fno-stack-protector','-fno-pic','-fno-common',
        '-ffunction-sections','-fdata-sections','-O2','-g','-I'+str(ref/'include'),'-I'+str(src)]
    sources=[src/name for name in ('main.c','no_cp.c','fastboot.c','sdhci.c','usb.c')]
    sources += [ref/'src'/name for name in ('start.S','delay.c','led.c','usb_phy.c','dwc3.c','spacc.c')]
    objects=[]
    for source in sources:
        obj=out/(source.stem+'.o');objects.append(obj)
        completed=subprocess.run([str(BIN_TOOLS/'clang.exe'),*flags,'-c',str(source),'-o',str(obj)],capture_output=True,text=True)
        if completed.returncode:raise RuntimeError(completed.stderr)
    elf_path=out/'full-read.elf';bin_path=out/'full-read.bin'
    subprocess.run([str(BIN_TOOLS/'ld.lld.exe'),'-T',str(ref/'fastboot.ld'),'--gc-sections','--build-id=none',
        '-o',str(elf_path),*map(str,objects)],check=True,capture_output=True)
    subprocess.run([str(BIN_TOOLS/'llvm-objcopy.exe'),'-O','binary',str(elf_path),str(bin_path)],check=True)
    with elf_path.open('rb') as f:
        elf=ELFFile(f);symbols={s.name:int(s['st_value']) for s in elf.get_section_by_name('.symtab').iter_symbols() if s['st_shndx']!='SHN_UNDEF'}
        entry=int(elf.header['e_entry'])
    forbidden=('mmc_write_blocks','cmd_flash','cmd_download','cmd_exec','cmd_poke','system_reset','cetus_bring_up','darwin_write_block')
    if set(forbidden)&symbols.keys() or not 0<bin_path.stat().st_size<=65536 or entry!=0xfe020000:
        raise ValueError('Full reader contains a writer or exceeds the fixed RAM window')
    source_files=[Path(__file__),HERE/'full_read_bridge.inc']
    m=dict(schema='d6700/pico-full-reader/1',product=PRODUCT,camera_access=False,storage_data_writes=False,
        user_sectors=USER_SECTORS,boot_partition_sectors=BOOT_SECTORS,unit_sha256=identity['cid_sha256'],
        requires_valid_SDM2_table=False,raw_ciphertext_only=True,RPMB_access=False,
        reference_W2_audit_sha256=file_sha(audit),Q1_manifest_sha256=file_sha(preparation/'probe-build/manifest.json'),
        binary=dict(file=bin_path.name,bytes=bin_path.stat().st_size,sha256=file_sha(bin_path)),
        ELF=dict(file=elf_path.name,sha256=file_sha(elf_path)),entry=entry,absent_symbols=list(forbidden),
        symbols=symbols,source_bindings={str(path.relative_to(ROOT)):file_sha(path) for path in source_files},
        generated_source_bindings={path.name:file_sha(path) for path in src.iterdir() if path.is_file()})
    save_json(out/'manifest.json',m)
    print(json.dumps({k:m[k] for k in ('product','storage_data_writes','user_sectors','boot_partition_sectors','binary')},ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();build(a.preparation,a.out)
