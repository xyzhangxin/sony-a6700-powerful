"""Build sealed full-snapshot batches for the same unit, offline only.

Every 512 KiB chunk has a compiled address and SHA-256. User data is ordered
from high addresses down, followed by boot1 and boot0, each from high to low.
This builder does not access a device or relax the published read-only catalog.
"""
import argparse,hashlib,json,struct,subprocess
from pathlib import Path
from elftools.elf.elffile import ELFFile
from prepare import ROOT,PIN,file_sha,save_json
from build_probe import BIN_TOOLS,original_fragments,replace_once
from full_backup_session import validate_reader,validate_snapshot,USER_SECTORS,BOOT_SECTORS

HERE=Path(__file__).resolve().parent
CHUNK_SECTORS=1024
MAX_BATCH_ROWS=512

def snapshot_material(preparation,snapshot):
    p,snapshot=Path(preparation).resolve(),Path(snapshot).resolve()
    if snapshot.parent!=p:raise ValueError('Snapshot outside the private preparation')
    reader,identity,_=validate_reader(p,p/'full-read-candidate')
    m=validate_snapshot(snapshot,identity)
    if (snapshot/'owner-normal-boot-observed.json').exists():raise ValueError('Excluded normal-boot snapshot')
    if file_sha(snapshot/'EXT_CSD.bin')!=m['EXT_CSD_sha256']:raise ValueError('Snapshot EXT_CSD changed')
    ext=(snapshot/'EXT_CSD.bin').read_bytes()
    if len(ext)!=512 or ext[33] or ext[171] or ext[173] or ext[174]:
        raise ValueError('Cache or write-protection policy unqualified')
    owner=json.loads((p/'full-owner-request.json').read_text(encoding='utf-8'))
    if owner['scope']!=['entire eMMC user area','entire boot0 area','entire boot1 area']:
        raise ValueError('Owner did not request user and both boot areas')
    user=snapshot/m['merged_user_area']['file']
    boot={}
    for target in ('nflashaB0','nflashaB1'):
        found=[row for row in m['chunks'] if row['target']==target]
        if len(found)!=1 or found[0]['start_sector'] or found[0]['sectors']!=BOOT_SECTORS:
            raise ValueError('Expected complete fixed boot image')
        boot[target]=snapshot/found[0]['file']
    return m,identity,ext,{0:user,1:boot['nflashaB0'],2:boot['nflashaB1']}

def make_rows(files,snapshot):
    rows=[]
    for dev,end in ((0,USER_SECTORS),(2,BOOT_SECTORS),(1,BOOT_SECTORS)):
        with files[dev].open('rb') as source:
            for start in reversed(range(0,end,CHUNK_SECTORS)):
                count=min(CHUNK_SECTORS,end-start);source.seek(start*512);data=source.read(count*512)
                if len(data)!=count*512:raise ValueError('Short full snapshot chunk')
                rows.append(dict(global_index=len(rows),dev=dev,start=start,sectors=count,
                    file=str(files[dev].relative_to(snapshot)),file_offset=start*512,
                    sha256=hashlib.sha256(data).hexdigest()))
    if len(rows)!=3744 or sum(row['sectors']*512 for row in rows)!=1962934272:
        raise ValueError('Full restore coverage differs')
    return rows

def compile_batch(preparation,out,number,rows,boot_config):
    out.mkdir();src=out/'source';src.mkdir()
    base=preparation/'full-read-candidate/source';ref=preparation/'pinned-upstream/payloads/fastboot'
    pin=json.loads(PIN.read_text(encoding='utf-8'))
    for name,digest in pin['files'].items():
        if file_sha(preparation/'pinned-upstream'/name)!=digest:raise ValueError('Pinned upstream changed')
    packed=b''.join(struct.pack('<III',row['dev'],row['start'],row['sectors'])+bytes.fromhex(row['sha256']) for row in rows)
    array=lambda data:'{'+','.join(f'0x{b:02x}' for b in data)+'}'
    header=f'#define FULL_BATCH_NUMBER {number}u\n#define FULL_CHUNK_COUNT {len(rows)}u\n#define FULL_BOOT_CONFIG {boot_config}u\n'
    header+='struct full_chunk { unsigned dev,start,sectors; unsigned char digest[32]; };\n'
    header+='static const struct full_chunk full_chunks[FULL_CHUNK_COUNT]={\n'
    for row in rows:header+='{'+f'{row["dev"]}u,{row["start"]}u,{row["sectors"]}u,'+array(bytes.fromhex(row['sha256']))+'},\n'
    header+='};\nstatic const unsigned char full_table_digest[32]='+array(hashlib.sha256(packed).digest())+';\n'
    (src/'private_full_batch.h').write_text(header,encoding='ascii',newline='\n')
    for name in ('main.c','no_cp.c','sdhci.c','usb.c','private_full_identity.h'):(src/name).write_bytes((base/name).read_bytes())
    (src/'fl23_sha256.h').write_bytes((preparation/'w1-bound-candidate/source/fl23_sha256.h').read_bytes())
    (src/'full_write_bridge.inc').write_bytes((HERE/'full_write_bridge.inc').read_bytes())
    text=(base/'fastboot.c').read_text(encoding='utf-8')
    at=text.index('static void cmd_oem(')
    text=text[:at]+'#include "full_write_bridge.inc"\n'+text[at:]
    old='''    const char *rest;
    if (str_eq(args,"partition"))'''
    new='''    const char *rest;
    if ((rest=str_after(args,"full resume "))!=0) {full_resume(rest);return;}
    if (str_eq(args,"full stage")) {full_stage();return;}
    if (str_eq(args,"full commit")) {full_commit();return;}
    if (str_eq(args,"full pause")) {full_pause();return;}
    if (str_eq(args,"partition"))'''
    text=replace_once(text,old,new)
    product=f'A6700-RAW-FULL-W{number:02d}'
    text=replace_once(text,'fb_okay("A6700-RAW-FULL-READ1");',f'fb_okay("{product}");')
    (src/'fastboot.c').write_text(text,encoding='utf-8',newline='\n')
    flags=['-target','aarch64-none-elf','-march=armv8-a','-mgeneral-regs-only','-mstrict-align',
        '-ffreestanding','-fno-builtin','-fno-stack-protector','-fno-pic','-fno-common',
        '-ffunction-sections','-fdata-sections','-O2','-g','-I'+str(ref/'include'),'-I'+str(src)]
    sources=[src/name for name in ('main.c','no_cp.c','fastboot.c','sdhci.c','usb.c')]
    sources += [ref/'src'/name for name in ('start.S','delay.c','led.c','usb_phy.c','dwc3.c','spacc.c')]
    objects=[]
    for source in sources:
        obj=out/(source.stem+'.o');objects.append(obj)
        built=subprocess.run([str(BIN_TOOLS/'clang.exe'),*flags,'-c',str(source),'-o',str(obj)],capture_output=True,text=True)
        if built.returncode:raise RuntimeError(built.stderr)
    elf_path=out/'full-write.elf';binary=out/'full-write.bin'
    linked=subprocess.run([str(BIN_TOOLS/'ld.lld.exe'),'-T',str(ref/'fastboot.ld'),'--gc-sections','--build-id=none',
        '-o',str(elf_path),*map(str,objects)],capture_output=True,text=True)
    if linked.returncode:raise RuntimeError(linked.stderr)
    subprocess.run([str(BIN_TOOLS/'llvm-objcopy.exe'),'-O','binary',str(elf_path),str(binary)],check=True)
    with elf_path.open('rb') as f:
        elf=ELFFile(f);symbols={s.name:int(s['st_value']) for s in elf.get_section_by_name('.symtab').iter_symbols() if s['st_shndx']!='SHN_UNDEF'}
        entry=int(elf.header['e_entry'])
    forbidden=('cmd_flash','cmd_download','cmd_exec','cmd_poke','system_reset','cetus_bring_up','darwin_write_block')
    if set(forbidden)&symbols.keys() or 'full_commit' not in symbols or entry!=0xfe020000 or not 0<binary.stat().st_size<=65536:
        raise ValueError('Full batch exposes a general writer or exceeds fixed RAM')
    manifest=dict(schema='d6700/fixed-full-restore-batch/1',number=number,product=product,rows=rows,
        table_sha256=hashlib.sha256(packed).hexdigest(),maximum_write_bytes_per_commit=512*1024,
        maximum_storage_write_calls_per_row=1,boot_config_upper_bits=boot_config,
        unit_bound=True,cache_and_write_protection_must_be_disabled=True,arbitrary_address_or_data=False,
        binary=dict(file=binary.name,bytes=binary.stat().st_size,sha256=file_sha(binary)),
        ELF=dict(file=elf_path.name,sha256=file_sha(elf_path)),entry=entry,symbols=symbols,absent_symbols=list(forbidden),
        source_bindings={str(path.relative_to(ROOT)):file_sha(path) for path in (Path(__file__),HERE/'full_write_bridge.inc')},
        generated_source_bindings={path.name:file_sha(path) for path in src.iterdir() if path.is_file()})
    save_json(out/'manifest.json',manifest)
    return manifest

def build(preparation,snapshot,out):
    preparation,snapshot,out=Path(preparation).resolve(),Path(snapshot).resolve(),Path(out).resolve()
    m,identity,ext,files=snapshot_material(preparation,snapshot)
    if out.exists() or out.parent!=preparation:raise ValueError('Use a new private full restore plan directory')
    rows=make_rows(files,snapshot);out.mkdir();batches=[]
    for first in range(0,len(rows),MAX_BATCH_ROWS):
        number=len(batches);directory=out/f'batch-{number:02d}'
        manifest=compile_batch(preparation,directory,number,rows[first:first+MAX_BATCH_ROWS],ext[179]&0xf8)
        batches.append(dict(number=number,directory=directory.name,rows=len(manifest['rows']),
            manifest_sha256=file_sha(directory/'manifest.json'),binary_sha256=manifest['binary']['sha256']))
        print(f'FULL_BUILD_BATCH {number+1}/{(len(rows)+MAX_BATCH_ROWS-1)//MAX_BATCH_ROWS}',flush=True)
    result=dict(schema='d6700/fixed-full-restore-plan/1',status='OFFLINE_FULL_RESTORE_BUILT_NOT_EXECUTED',
        snapshot_directory=snapshot.name,snapshot_manifest_sha256=file_sha(snapshot/'manifest.json'),
        owner_request_sha256=file_sha(preparation/'full-owner-request.json'),unit_sha256=identity['cid_sha256'],
        user_sectors=USER_SECTORS,boot_partition_sectors=BOOT_SECTORS,total_raw_bytes=1962934272,
        rows=len(rows),batches=batches,order='user descending, then boot1 descending, then boot0 descending',
        source_view='exact raw ciphertext; no encryption or sparse interpretation',
        all_sectors_rewritten_even_if_already_equal=True,automatic_write_retries=0,RPMB_access=False,
        eMMC_persistent_configuration_changes=False,arbitrary_address_or_data=False,
        hardware_executed=False,requires_independent_full_source_comparison_before_release=True)
    save_json(out/'plan.json',result)
    print(json.dumps({k:result[k] for k in ('status','total_raw_bytes','rows','hardware_executed')},ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--snapshot',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True);a=p.parse_args();build(a.preparation,a.snapshot,a.out)
