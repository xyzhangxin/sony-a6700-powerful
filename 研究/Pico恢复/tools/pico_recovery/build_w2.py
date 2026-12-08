"""Build both fixed W2 directions before releasing any changed data write.

Inputs reuse the qualified W1 source/driver and the prepared raw canary. All
output remains private and no device is accessed by this builder.
"""
import argparse,json,subprocess
from pathlib import Path
from elftools.elf.elffile import ELFFile
from prepare import ROOT,REPO,PIN,file_sha,save_json
from build_w1 import bytes_c,PRODUCT as W1_PRODUCT
from build_probe import BIN_TOOLS,replace_once
from w1_session import validate_w1

HERE=Path(__file__).resolve().parent
PRODUCTS={'marker':'A6700-RAW-RECOVERY-W2MARK','restore':'A6700-RAW-RECOVERY-W2REST'}
ROLES={'marker':2,'restore':3}

def checked_w1(preparation):
    p=Path(preparation).resolve()
    plan,w1,identity,baseline,_=validate_w1(p,p/'w1-bound-candidate')
    audit=json.loads((p/'w1-cold-independent-audit.json').read_text(encoding='utf-8'))
    if (audit['status']!='W1_IDENTICAL_SECTOR_WRITE_AND_COLD_READ_PASSED'
        or audit['storage_write_calls']!=1 or audit['written_bytes']!=512 or audit['content_changed']
        or not audit['menu_photo_playback_and_shutdown_owner_confirmed']):
        raise ValueError('W1 write/cold/physical acceptance evidence incomplete')
    for name,digest in audit['evidence_sha256'].items():
        if file_sha(p/name)!=digest:raise ValueError('Historical W1 evidence changed')
    challenge=p/plan['challenge_payload']['file']
    if file_sha(challenge)!=plan['challenge_payload']['sha256'] or challenge.stat().st_size!=512:
        raise ValueError('Prepared marker bytes changed')
    if challenge.read_bytes()==baseline[:512]:raise ValueError('W2 marker does not differ from original')
    return plan,w1,identity,baseline,challenge.read_bytes()

def compile_role(preparation,out,phase):
    plan,w1,identity,baseline,challenge=checked_w1(preparation)
    reference=preparation/'pinned-upstream/payloads/fastboot'
    pin=json.loads(PIN.read_text(encoding='utf-8'))
    for name,digest in pin['files'].items():
        if file_sha(preparation/'pinned-upstream'/name)!=digest:raise ValueError('Locked upstream changed')
    source=preparation/'w1-bound-candidate/source'
    out.mkdir();src=out/'source';src.mkdir()
    private=(source/'private_w1_capsule.h').read_text(encoding='ascii')
    private=replace_once(private,'#define W1_CAPACITY ','#define W2_CAPACITY ')
    private=replace_once(private,'.challenge='+bytes_c(baseline[:512]),'.challenge='+bytes_c(challenge))
    private=replace_once(private,'.challenge_digest='+bytes_c(bytes.fromhex(plan['entries'][0]['raw_sha256'])),
        '.challenge_digest='+bytes_c(bytes.fromhex(plan['challenge_payload']['sha256'])))
    (src/'private_w2_capsule.h').write_text('#define W2_ROLE '+str(ROLES[phase])+'\n'+private,encoding='ascii',newline='\n')
    fastboot=(source/'fastboot.c').read_text(encoding='utf-8')
    fastboot=replace_once(fastboot,f'fb_okay("{W1_PRODUCT}");',f'fb_okay("{PRODUCTS[phase]}");')
    fastboot=replace_once(fastboot,'#include "w1_bridge.inc"','#include "w2_bridge.inc"')
    fastboot=replace_once(fastboot,'{ w1_commit(); return; }','{ w2_commit(); return; }')
    (src/'fastboot.c').write_text(fastboot,encoding='utf-8',newline='\n')
    for name in ('main.c','no_cp.c','sdhci.c','usb.c','fl23_sha256.h','restore_policy.c'):
        (src/name).write_bytes((source/name).read_bytes())
    (src/'w2_bridge.inc').write_bytes((HERE/'w2_bridge.inc').read_bytes())
    flags=['-target','aarch64-none-elf','-march=armv8-a','-mgeneral-regs-only','-mstrict-align',
        '-ffreestanding','-fno-builtin','-fno-stack-protector','-fno-pic','-fno-common',
        '-ffunction-sections','-fdata-sections','-O2','-g','-I'+str(reference/'include'),'-I'+str(src)]
    sources=[src/name for name in ('main.c','no_cp.c','fastboot.c','sdhci.c','usb.c')]
    sources+=[reference/'src'/name for name in ('start.S','delay.c','led.c','usb_phy.c','dwc3.c','spacc.c')]
    objects=[]
    for file in sources:
        obj=out/(file.stem+'.o');objects.append(obj)
        subprocess.run([str(BIN_TOOLS/'clang.exe'),*flags,'-c',str(file),'-o',str(obj)],check=True,capture_output=True)
    elf_path=out/'w2.elf';bin_path=out/'w2.bin'
    subprocess.run([str(BIN_TOOLS/'ld.lld.exe'),'-T',str(reference/'fastboot.ld'),'--gc-sections','--build-id=none',
        '-Map='+str(out/'w2.map'),'-o',str(elf_path),*map(str,objects)],check=True,capture_output=True)
    subprocess.run([str(BIN_TOOLS/'llvm-objcopy.exe'),'-O','binary',str(elf_path),str(bin_path)],check=True)
    with elf_path.open('rb') as f:
        elf=ELFFile(f);entry=int(elf.header['e_entry'])
        symbols={s.name:int(s['st_value']) for s in elf.get_section_by_name('.symtab').iter_symbols() if s['st_shndx']!='SHN_UNDEF'}
    forbidden=('cmd_flash','cmd_download','cmd_exec','cmd_poke','cetus_bring_up','system_reset','darwin_write_block')
    if set(forbidden)&symbols.keys() or 'w2_commit' not in symbols:raise ValueError('W2 command set/symbols differ')
    if entry!=0xfe020000 or not 0<bin_path.stat().st_size<=65536:raise ValueError('W2 RAM window invalid')
    manifest=dict(schema='d6700/pico-recovery-W2-role/1',phase=phase,native_stage=ROLES[phase],product=PRODUCTS[phase],
        write_target_lba=plan['entries'][0]['lba'],maximum_write_bytes=512,maximum_storage_write_commands=1,
        replacement_sha256=plan['challenge_payload']['sha256'] if phase=='marker' else plan['entries'][0]['raw_sha256'],
        original_sha256=plan['entries'][0]['raw_sha256'],marker_sha256=plan['challenge_payload']['sha256'],
        unit_bound=True,cache_must_be_disabled=True,arbitrary_address_or_data_allowed=False,
        binary=dict(file='w2.bin',bytes=bin_path.stat().st_size,sha256=file_sha(bin_path)),
        ELF=dict(file='w2.elf',sha256=file_sha(elf_path)),entry=entry,symbols=symbols,absent_symbols=list(forbidden),
        source_bindings={str(p.relative_to(ROOT)):file_sha(p) for p in (Path(__file__),HERE/'w2_bridge.inc')},
        generated_source_bindings={p.name:file_sha(p) for p in src.iterdir() if p.is_file()},
        physical_storage_writes_executed=0)
    save_json(out/'manifest.json',manifest)
    return manifest

def build(preparation,out):
    preparation,out=Path(preparation).resolve(),Path(out).resolve()
    if out.exists():raise ValueError('Use a new W2 pair directory')
    plan,w1,identity,baseline,challenge=checked_w1(preparation)
    out.mkdir()
    roles={phase:compile_role(preparation,out/phase,phase) for phase in ('restore','marker')}
    pair=dict(schema='d6700/pico-recovery-W2-pair/1',status='OFFLINE_PAIR_BUILT_NOT_RELEASED',
        prepared_original_restore_first=True,camera_access=False,write_target_lba=plan['entries'][0]['lba'],
        write_bytes_per_phase=512,maximum_total_storage_writes=2,ordinary_camera_boot_between_marker_and_restore=False,
        roles={phase:dict(product=m['product'],binary_sha256=m['binary']['sha256'],binary_bytes=m['binary']['bytes'],
            manifest_sha256=file_sha(out/phase/'manifest.json')) for phase,m in roles.items()},
        w1_audit_sha256=file_sha(preparation/'w1-cold-independent-audit.json'),
        preparation_sha256=file_sha(preparation/'plan.json'),hardware_executed=False,
        expected_sequence=['fixed marker write and raw double read','full power removal',
          'independent Pico ROM/RAM entry and marker double read','fixed original restore and raw double read',
          'full power removal','independent read-only Pico entry and original/guard verification','ordinary camera acceptance'])
    save_json(out/'pair.json',pair)
    print(json.dumps(dict(status=pair['status'],roles={p:m['binary']['sha256'] for p,m in roles.items()},
        write_bytes_per_phase=512,camera_access=False),ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();build(a.preparation,a.out)
