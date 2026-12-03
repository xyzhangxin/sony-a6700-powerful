"""Build a private W1 same-ciphertext, single-sector qualification candidate.

Build only: no USB, no automatic injection or storage write.
"""
from __future__ import annotations
import argparse,json,subprocess
from pathlib import Path
from elftools.elf.elffile import ELFFile
from prepare import ROOT,REPO,PIN,file_sha,save_json
from build_probe import BIN_TOOLS,PRODUCT as PROBE_PRODUCT,replace_once

HERE=Path(__file__).resolve().parent
PRODUCT='A6700-RAW-RECOVERY-W1'

def checked_live(preparation,session):
    from probe_session import validate
    plan,probe,_=validate(preparation)
    session=Path(session).resolve()
    if session.parent!=Path(preparation).resolve():raise ValueError('Live session outside current preparation')
    live=json.loads((session/'result.json').read_text(encoding='utf-8'))
    accepted=json.loads((session/'physical-acceptance.json').read_text(encoding='utf-8'))
    if (live.get('status')!='LIVE_READ_ONLY_QUALIFICATION_PASSED' or live.get('storage_data_writes')!=0
        or live.get('product')!=PROBE_PRODUCT or live.get('live_targets_double_verified')!=9
        or live.get('live_raw_guards_verified')!=len(plan['guards'])
        or live.get('mismatched_raw_guard_or_target_lbas')!=[] or accepted.get('status')!='OWNER_CONFIRMED_PASSED'):
        raise ValueError('Live qualification/aftercare not passed')
    baseline=(Path(preparation)/plan['healthy_payload']['file']).read_bytes()
    if (session/'live-nine-raw.bin').read_bytes()!=baseline:raise ValueError('Live target evidence changed')
    identity=live['private_live_identity']
    if identity['cache_enabled'] or identity['user_capacity_sectors']!=0x3a4000:
        raise ValueError('W1 candidate only supports the measured cache-off capacity')
    return plan,probe,identity,baseline

def bytes_c(data):return '{'+','.join(str(n) for n in data)+'}'

def build(preparation,session,out):
    preparation,session,out=map(lambda p:Path(p).resolve(),(preparation,session,out))
    if out.exists():raise ValueError('Use a new W1 build directory')
    plan,probe,identity,baseline=checked_live(preparation,session)
    reference=preparation/'pinned-upstream/payloads/fastboot'
    pin=json.loads(PIN.read_text(encoding='utf-8'))
    for name,digest in pin['files'].items():
        if file_sha(preparation/'pinned-upstream'/name)!=digest:raise ValueError('Locked upstream snapshot changed')
    private=['#define W1_CAPACITY '+str(identity['user_capacity_sectors'])+'u',
             'static const struct capsule fixed_capsule = {',
             '.magic=0x31575250u,.version=1,.targets=9,.guards='+str(len(plan['guards']))+'u,',
             '.cp_start=0xec000u,.cp_sectors=0x20000u,.minimum_capacity=0x379000u,',
             '.unit='+bytes_c(bytes.fromhex(identity['cid_register_bytes']))+',','.target={']
    for row in plan['entries']:
        data=baseline[row['index']*512:(row['index']+1)*512]
        private.append('{.lba='+str(row['lba'])+'u,.data='+bytes_c(data)+',.digest='+bytes_c(bytes.fromhex(row['raw_sha256']))+'},')
    private+=['},.guard={']
    for guard in plan['guards']:
        private.append('{.lba='+str(guard['lba'])+'u,.digest='+bytes_c(bytes.fromhex(guard['raw_sha256']))+'},')
    # W1 has no challenge operation; the otherwise validated field contains the
    # unchanged target too, so no changed-sector payload exists in this build.
    private+=['},.challenge='+bytes_c(baseline[:512])+',',
              '.challenge_digest='+bytes_c(bytes.fromhex(plan['entries'][0]['raw_sha256']))+'};']
    out.mkdir(parents=True);src=out/'source';src.mkdir()
    (src/'private_w1_capsule.h').write_text('\n'.join(private)+'\n',encoding='ascii')
    probe_source=preparation/'probe-build/source'
    fastboot=(probe_source/'fastboot.c').read_text(encoding='utf-8')
    fastboot=replace_once(fastboot,f'fb_okay("{PROBE_PRODUCT}");',f'fb_okay("{PRODUCT}");')
    marker='    if (str_eq(args,"partition")) { recovery_probe_report(); cmd_partition(); return; }'
    fastboot=replace_once(fastboot,marker,
        '    if (str_eq(args,"recovery commit")) { w1_commit(); return; }\n'+marker)
    at=fastboot.index('static void cmd_oem(')
    fastboot=fastboot[:at]+'#include "timer.h"\n#include "w1_bridge.inc"\n'+fastboot[at:]
    # Preserve all other reader/probe code as the qualified source bytes.
    names=('main.c','no_cp.c','sdhci.c','usb.c')
    for name in names:(src/name).write_bytes((probe_source/name).read_bytes())
    (src/'fastboot.c').write_text(fastboot,encoding='utf-8',newline='\n')
    for name in ('w1_bridge.inc','restore_policy.c'):(src/name).write_bytes((HERE/name).read_bytes())
    sha_header=REPO/'应用/src/a6700_unlock/native/fl23_sha256.h'
    (src/'fl23_sha256.h').write_bytes(sha_header.read_bytes())
    flags=['-target','aarch64-none-elf','-march=armv8-a','-mgeneral-regs-only','-mstrict-align',
           '-ffreestanding','-fno-builtin','-fno-stack-protector','-fno-pic','-fno-common',
           '-ffunction-sections','-fdata-sections','-O2','-g','-I'+str(reference/'include'),'-I'+str(src)]
    sources=[src/name for name in ('main.c','no_cp.c','fastboot.c','sdhci.c','usb.c')]
    sources += [reference/'src'/name for name in ('start.S','delay.c','led.c','usb_phy.c','dwc3.c','spacc.c')]
    objects=[]
    for source in sources:
        obj=out/(source.stem+'.o');objects.append(obj)
        subprocess.run([str(BIN_TOOLS/'clang.exe'),*flags,'-c',str(source),'-o',str(obj)],check=True,capture_output=True)
    elf_path=out/'w1-identical-sector.elf';bin_path=out/'w1-identical-sector.bin'
    subprocess.run([str(BIN_TOOLS/'ld.lld.exe'),'-T',str(reference/'fastboot.ld'),'--gc-sections','--build-id=none',
                    '-Map='+str(out/'w1.map'),'-o',str(elf_path),*map(str,objects)],check=True,capture_output=True)
    subprocess.run([str(BIN_TOOLS/'llvm-objcopy.exe'),'-O','binary',str(elf_path),str(bin_path)],check=True)
    with elf_path.open('rb') as f:
        elf=ELFFile(f);entry=int(elf.header['e_entry'])
        symbols={s.name:int(s['st_value']) for s in elf.get_section_by_name('.symtab').iter_symbols() if s['st_shndx']!='SHN_UNDEF'}
    required=('mmc_write_blocks','mmc_wait_ready','recovery_apply','r_identity','r_write','w1_commit')
    if not all(name in symbols for name in required):raise ValueError('W1 required writer/state symbols missing')
    forbidden=('cmd_flash','cmd_download','cmd_exec','cmd_poke','cetus_bring_up','system_reset','darwin_write_block')
    if set(forbidden)&symbols.keys():raise ValueError('General writer/unrelated execution/control linked')
    if entry!=0xfe020000 or not 0<bin_path.stat().st_size<=65536:raise ValueError('W1 image outside RAM injection window')
    own=(Path(__file__),HERE/'w1_bridge.inc',HERE/'restore_policy.c',sha_header)
    manifest=dict(schema='d6700/pico-recovery-W1/1',stage='W1-identical-ciphertext',product=PRODUCT,
        camera_access_during_build=False,physical_storage_writes_executed=0,
        maximum_storage_data_write_commands=1,write_bytes=512,write_target_lba=plan['entries'][0]['lba'],
        expected_before_and_after_sha256=plan['entries'][0]['raw_sha256'],
        source_guard_count=len(plan['guards']),unit_bound=True,cache_policy='must match live cache disabled',
        live_probe_directory=session.name,live_probe_sha256=file_sha(session/'result.json'),
        physical_acceptance_sha256=file_sha(session/'physical-acceptance.json'),
        preparation_sha256=file_sha(preparation/'plan.json'),reader_probe_manifest_sha256=file_sha(preparation/'probe-build/manifest.json'),
        binary=dict(file=bin_path.name,bytes=bin_path.stat().st_size,sha256=file_sha(bin_path)),
        ELF=dict(file=elf_path.name,sha256=file_sha(elf_path)),entry=entry,symbols=symbols,
        absent_symbols=list(forbidden),source_bindings={str(p.relative_to(ROOT)):file_sha(p) for p in own},
        generated_source_bindings={p.name:file_sha(p) for p in src.iterdir() if p.is_file()},
        general_flash_or_download_available=False,challenge_write_available=False,
        hardware_release_approved=False,hardware_restore_verified=False)
    save_json(out/'manifest.json',manifest)
    print(json.dumps(dict(status='W1_PRIVATE_CANDIDATE_BUILT',product=PRODUCT,
        binary_bytes=bin_path.stat().st_size,binary_sha256=manifest['binary']['sha256'],
        write_bytes=512,max_storage_commands=1,executed=False),ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True)
    p.add_argument('--session',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();build(a.preparation,a.session,a.out)
