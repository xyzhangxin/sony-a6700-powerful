"""Execute the full reader's actual ELF against simulated MMC and USB."""
import argparse,hashlib,json,struct
from pathlib import Path
from elftools.elf.elffile import ELFFile
from unicorn import UC_HOOK_CODE
from unicorn.arm64_const import UC_ARM64_REG_X0,UC_ARM64_REG_X1,UC_ARM64_REG_X2
from test_native import load,ret,STOP,driver_case
from build_full_read import PRODUCT,USER_SECTORS,BOOT_SECTORS
from w2_session import validate_w2
from prepare import file_sha,save_json

def run_case(elf,cid,commands,fault=None):
    vm,sym=load(elf);pending=list(commands);replies=[];reads=[];selected=[]
    ext=bytearray(512);struct.pack_into('<I',ext,212,USER_SECTORS+(1 if fault=='capacity' else 0))
    ext[226]=16 if fault=='boot_size' else 32;ext[33]=1 if fault=='cache' else 0
    struct.pack_into('<I',ext,249,65536);ext[166]=20;ext[179]=8
    def hook(uc,address,size,user):
        x0=uc.reg_read(UC_ARM64_REG_X0);x1=uc.reg_read(UC_ARM64_REG_X1);x2=uc.reg_read(UC_ARM64_REG_X2)
        if address==sym['usb_bulk_recv']:
            if not pending:uc.emu_stop();return
            command=pending.pop(0).encode('ascii');uc.mem_write(x0,command);ret(uc,len(command))
        elif address==sym['usb_bulk_send']:
            response=bytes(uc.mem_read(x0,x1));replies.append(response);ret(uc,len(response))
        elif address==sym['usb_bulk_enable_pending']:ret(uc)
        elif address==sym['recovery_read_identity']:
            value=bytes([cid[0]^1])+cid[1:] if fault=='unit' else cid
            uc.mem_write(x0,value);uc.mem_write(x1,bytes(ext));ret(uc,-1 if fault=='identity_read' else 0)
        elif address==sym['mmc_select_partition']:
            assert x0 in (0,1,2);selected.append(x0);ret(uc)
        elif address==sym['mmc_read_blocks']:
            dev=selected[-1];bound=USER_SECTORS if dev==0 else BOOT_SECTORS
            assert x2 and x0<bound and x2<=bound-x0
            reads.append((dev,x0,x2));data=(struct.pack('<II',dev,x0)*64)*x2
            uc.mem_write(x1,data);ret(uc,-1 if fault=='data_read' else 0)
    vm.hook_add(UC_HOOK_CODE,hook);vm.emu_start(sym['fastboot_loop'],STOP,count=2000000)
    assert not pending
    return replies,reads,selected,bytes(ext)

def main(preparation,candidate,output):
    preparation,candidate=Path(preparation).resolve(),Path(candidate).resolve()
    identity=validate_w2(preparation,preparation/'w2-pair-candidate')[2]
    cid=bytes.fromhex(identity['cid_register_bytes'])
    m=json.loads((candidate/'manifest.json').read_text(encoding='utf-8'))
    raw=(candidate/'full-read.bin').read_bytes();assert hashlib.sha256(raw).hexdigest()==m['binary']['sha256']
    regenerated=bytearray(len(raw))
    with (candidate/'full-read.elf').open('rb') as f:
        elf=ELFFile(f)
        for section in elf.iter_sections():
            if section['sh_flags']&2 and section['sh_type']!='SHT_NOBITS' and section['sh_size']:
                at=section['sh_addr']-elf.header['e_entry'];assert 0<=at<=len(raw)-section['sh_size']
                regenerated[at:at+section['sh_size']]=section.data()
    assert bytes(regenerated)==raw
    cases=[];elf=candidate/'full-read.elf'
    replies,reads,selected,ext=run_case(elf,cid,['getvar:product'])
    assert replies==[('OKAY'+PRODUCT).encode()] and not reads and not selected
    cases.append(dict(name='product',result='passed'))
    replies,reads,selected,ext=run_case(elf,cid,['oem partition'])
    assert replies[-1]==b'OKAY' and not reads and not selected
    assert any(b'nflasha    00000000 003a4000 raw' in r for r in replies)
    recovered=bytearray(512);covered=set()
    for response in replies:
        if not response.startswith(b'INFOFEXT '):continue
        _,off,data=response[4:].decode().split();at=int(off,16);data=bytes.fromhex(data)
        assert not set(range(at,at+len(data)))&covered
        recovered[at:at+len(data)]=data;covered.update(range(at,at+len(data)))
    assert len(covered)==512 and bytes(recovered)==ext
    cases.append(dict(name='full_capacity_table_without_SDM2_and_complete_EXT_CSD',result='passed'))
    for target,dev,start in (('nflasha',0,0),('nflasha',0,0x379000),('nflasha',0,USER_SECTORS-1),
        ('nflashaB0',1,0),('nflashaB0',1,BOOT_SECTORS-1),('nflashaB1',2,0),('nflashaB1',2,BOOT_SECTORS-1)):
        replies,reads,selected,_=run_case(elf,cid,[f'oem partition dump {target} {start:x} 1','upload'])
        assert reads==[(dev,start,1)] and b'DATA00000200' in replies and replies[-1]==b'OKAY'
        cases.append(dict(name=f'raw_{target}_{start:x}',result='passed'))
    for target,bound in (('nflasha',USER_SECTORS),('nflashaB0',BOOT_SECTORS),('nflashaB1',BOOT_SECTORS)):
        replies,reads,_,_=run_case(elf,cid,[f'oem partition dump {target} {bound:x} 1'])
        assert replies[-1].startswith(b'FAIL') and not reads
        cases.append(dict(name=f'reject_{target}_past_end',result='passed'))
        replies,reads,_,_=run_case(elf,cid,[f'oem partition dump {target} {bound-1:x} 2','upload'])
        assert reads==[((0 if target=='nflasha' else (1 if target.endswith('0') else 2)),bound-1,1)]
        cases.append(dict(name=f'clamp_{target}_cross_end',result='passed'))
    for fault in ('unit','capacity','boot_size','cache','identity_read'):
        replies,reads,selected,_=run_case(elf,cid,['oem partition'],fault)
        assert replies[-1].startswith(b'FAIL') and not reads and not selected
        cases.append(dict(name='reject_'+fault,result='passed'))
    for command in ('flash:nflasha','download:00000200','reboot','oem recovery commit','oem exec 0',
        'oem partition dump nflasha8 0 1','oem partition dump rpmb 0 1'):
        replies,reads,selected,_=run_case(elf,cid,[command])
        assert replies[-1].startswith(b'FAIL') and not reads and not selected
        cases.append(dict(name='reject_'+command,result='passed'))
    for fail in (None,2,8):
        driver_case(elf,fail);cases.append(dict(name='CID_EXT_CSD_MMIO_'+str(fail),result='passed'))
    report=dict(status='FULL_READ_NATIVE_QUALIFICATION_PASSED',camera_access=False,physical_storage_writes=0,
        case_count=len(cases),cases=cases,ELF_matches_injectable_bytes=True,manifest_sha256=file_sha(candidate/'manifest.json'),
        binary_sha256=file_sha(candidate/'full-read.bin'),ELF_sha256=file_sha(candidate/'full-read.elf'),
        source_sha256=file_sha(Path(__file__)))
    save_json(output,report)
    print(json.dumps({k:report[k] for k in ('status','camera_access','physical_storage_writes','case_count')},ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);a=p.parse_args();main(a.preparation,a.candidate,a.output)
