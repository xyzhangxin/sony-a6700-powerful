"""Execute each sealed W2 image and an independent-boot restore in Unicorn."""
import argparse,hashlib,json,struct
from pathlib import Path
from elftools.elf.elffile import ELFFile
from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_READ
from unicorn.arm64_const import UC_ARM64_REG_X0,UC_ARM64_REG_X1,UC_ARM64_REG_X2
from test_native import load,ret,STOP
from prepare import file_sha,save_json
from build_w2 import PRODUCTS,ROLES,checked_w1

def material(preparation,pair,phase):
    m=json.loads((pair/phase/'manifest.json').read_text(encoding='utf-8'))
    raw=(pair/phase/'w2.bin').read_bytes();assert hashlib.sha256(raw).hexdigest()==m['binary']['sha256']
    regenerated=bytearray(len(raw))
    with (pair/phase/'w2.elf').open('rb') as f:
        elf=ELFFile(f)
        for section in elf.iter_sections():
            if section['sh_flags']&2 and section['sh_type']!='SHT_NOBITS' and section['sh_size']:
                offset=section['sh_addr']-elf.header['e_entry']
                assert 0<=offset<=len(raw)-section['sh_size']
                regenerated[offset:offset+section['sh_size']]=section.data()
    assert bytes(regenerated)==raw
    plan,w1,identity,baseline,marker=checked_w1(preparation)
    disk={}
    image=Path(plan['backup_directory'])/'nflasha-00000000-00379000.raw'
    with image.open('rb') as f:
        for row in [*plan['guards'],*plan['entries']]:
            f.seek(row['lba']*512);data=f.read(512)
            assert hashlib.sha256(data).hexdigest()==row['raw_sha256'];disk[row['lba']]=data
    return m,plan,identity,baseline,marker,disk

def case(preparation,pair,phase,name,fault=None,commands=None,initial=None,return_disk=False):
    m,plan,identity,baseline,marker,disk=material(preparation,pair,phase)
    target=plan['entries'][0]['lba'];expected=marker if phase=='marker' else baseline[:512]
    if initial is not None:disk=dict(initial)
    elif phase=='restore':disk[target]=marker
    if fault=='original_already':disk[target]=baseline[:512]
    if fault=='partial_damage':disk[target]=bytes([0x7a])*512
    if fault=='marker_already':disk[target]=marker
    if fault=='guard':disk[plan['guards'][0]['lba']]=bytes(512)
    before=dict(disk);cid=bytes.fromhex(identity['cid_register_bytes'])
    vm,sym=load(pair/phase/'w2.elf');vm.mem_map(0xf1042000,4096)
    if fault in ('capsule_original','capsule_marker'):
        at=sym['fixed_capsule']+(48 if fault=='capsule_original' else 6128)
        b=bytes(vm.mem_read(at,1));vm.mem_write(at,bytes([b[0]^1]))
    pending=list(commands or ['oem recovery commit']);replies=[];writes=[];reads=[]
    def mmio(uc,access,address,size,value,user):
        if address==0xf104200c:uc.mem_write(address,struct.pack('<I',360000000 if fault=='late' else 4000000))
    def hook(uc,address,size,user):
        x0=uc.reg_read(UC_ARM64_REG_X0);x1=uc.reg_read(UC_ARM64_REG_X1);x2=uc.reg_read(UC_ARM64_REG_X2)
        if address==sym['usb_bulk_recv']:
            if not pending:uc.emu_stop();return
            cmd=pending.pop(0).encode();uc.mem_write(x0,cmd);ret(uc,len(cmd))
        elif address==sym['usb_bulk_send']:
            data=bytes(uc.mem_read(x0,x1));replies.append(data);ret(uc,len(data))
        elif address==sym['usb_bulk_enable_pending']:ret(uc)
        elif address==sym['recovery_read_identity']:
            ext=bytearray(512);struct.pack_into('<I',ext,212,identity['user_capacity_sectors']+(1 if fault=='capacity' else 0))
            ext[33]=1 if fault=='cache' else 0
            unit=bytes([cid[0]^1])+cid[1:] if fault=='unit' else cid
            uc.mem_write(x0,unit);uc.mem_write(x1,bytes(ext));ret(uc)
        elif address==sym['mmc_select_partition']:assert x0==0;ret(uc)
        elif address==sym['mmc_read_blocks']:
            assert x2==1 and x0 in disk;reads.append(x0)
            if fault=='read':ret(uc,-5);return
            uc.mem_write(x1,disk[x0]);ret(uc)
        elif address==sym['mmc_write_blocks']:
            data=bytes(uc.mem_read(x1,512));assert x0==target and x2==1 and data==expected
            writes.append(x0)
            if fault=='write':ret(uc,-5);return
            disk[x0]=bytes(512) if fault=='verify' else data;ret(uc)
        elif address==sym['mmc_wait_ready']:ret(uc,-7 if fault=='status' else 0)
    vm.hook_add(UC_HOOK_MEM_READ,mmio);vm.hook_add(UC_HOOK_CODE,hook)
    vm.emu_start(sym['fastboot_loop'],STOP,count=20000000)
    if name=='get_product':assert replies==[('OKAY'+PRODUCTS[phase]).encode()] and not writes and not reads
    elif name.startswith('reject_'):assert replies[-1].startswith(b'FAIL') and not writes and not reads
    elif name=='repeat_commit':
        assert len(writes)==1 and any(r.startswith(b'OKAYW2 ') for r in replies) and replies[-1].startswith(b'FAIL')
    elif fault in ('original_already','partial_damage') and phase=='restore':
        assert replies[-1]==b'OKAYW2 original restored verified'
        assert len(writes)==(0 if fault=='original_already' else 1) and disk[target]==baseline[:512]
    elif fault:
        assert replies[-1].startswith(b'FAIL'),(phase,name,replies)
        assert len(writes)==(1 if fault in ('write','verify','status') else 0)
    else:
        assert len(writes)==1 and disk[target]==expected and replies[-1].startswith(b'OKAYW2 ')
        line=f'INFOW2STAT {ROLES[phase]:08x} 00000001 00000001 00000000'.encode()
        assert line in replies
    assert all(disk[lba]==data for lba,data in before.items() if lba!=target)
    result=dict(phase=phase,name=name,result='passed',storage_adapter_write_calls=len(writes),
        other_targets_changed=False,responses=[b.decode(errors='replace') for b in replies])
    if return_disk:result['_disk']=disk
    return result

def main(preparation,pair,out):
    preparation,pair,out=map(lambda p:Path(p).resolve(),(preparation,pair,out));out.mkdir()
    cases=[]
    for phase in ('marker','restore'):
        cases += [case(preparation,pair,phase,'fixed_direction'),
                  case(preparation,pair,phase,'repeat_commit',commands=['oem recovery commit']*2),
                  case(preparation,pair,phase,'get_product',commands=['getvar:product'])]
        for command in ('flash:nflasha','download:00000200','reboot','oem recovery commit 1','oem recovery challenge','oem poke:1000:deadbeef'):
            cases.append(case(preparation,pair,phase,'reject_'+command,commands=[command]))
        for fault in ('unit','capacity','cache','late','guard','capsule_original','capsule_marker','read','write','verify','status'):
            cases.append(case(preparation,pair,phase,'fault_'+fault,fault=fault))
    cases.append(case(preparation,pair,'marker','preexisting_marker_refused',fault='marker_already'))
    cases.append(case(preparation,pair,'restore','already_original_no_write',fault='original_already'))
    cases.append(case(preparation,pair,'restore','damaged_preimage_restore',fault='partial_damage'))
    marked=case(preparation,pair,'marker','cold_cycle_mark',return_disk=True);disk=marked.pop('_disk')
    restored=case(preparation,pair,'restore','cold_cycle_restore',initial=disk,return_disk=True);final=restored.pop('_disk')
    _,plan,_,_,_,original=material(preparation,pair,'restore')
    assert final==original
    cases.append(dict(name='separate_VM_boots_marker_to_restore',result='passed',
        marker_writes=marked['storage_adapter_write_calls'],restore_writes=restored['storage_adapter_write_calls'],
        all_targets_and_guards_restored=True))
    pair_data=json.loads((pair/'pair.json').read_text(encoding='utf-8'))
    report=dict(status='W2_NATIVE_PAIR_QUALIFICATION_PASSED',camera_access=False,case_count=len(cases),
        pair_sha256=file_sha(pair/'pair.json'),role_manifests_sha256={p:file_sha(pair/p/'manifest.json') for p in ('marker','restore')},
        role_ELF_sha256={p:file_sha(pair/p/'w2.elf') for p in ('marker','restore')},
        ELF_bytes_match_injectable_images=True,source_sha256=file_sha(Path(__file__)),
        physical_storage_write_commands=0,cases=cases)
    save_json(out/'qualification.json',report)
    print(json.dumps({k:report[k] for k in ('status','camera_access','case_count','physical_storage_write_commands')}))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True)
    p.add_argument('--pair',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();main(a.preparation,a.pair,a.out)
