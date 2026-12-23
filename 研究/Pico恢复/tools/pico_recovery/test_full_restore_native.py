"""Execute sealed full-restore images, raw data validation and MMC PIO in Unicorn.

Device operations are simulated. Injectable ELF bytes are checked against each
actual binary; private snapshot bytes stay local and are never printed.
"""
import argparse,hashlib,json,struct
from pathlib import Path
from elftools.elf.elffile import ELFFile
from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_READ,UC_HOOK_MEM_WRITE
from unicorn.arm64_const import UC_ARM64_REG_X0,UC_ARM64_REG_X1,UC_ARM64_REG_X2,UC_ARM64_REG_PC
from test_native import load,ret,STOP
from prepare import file_sha,save_json

def image_matches(directory):
    raw=(directory/'full-write.bin').read_bytes();regenerated=bytearray(len(raw))
    with (directory/'full-write.elf').open('rb') as f:
        elf=ELFFile(f)
        for section in elf.iter_sections():
            if section['sh_flags']&2 and section['sh_type']!='SHT_NOBITS' and section['sh_size']:
                at=section['sh_addr']-elf.header['e_entry'];assert 0<=at<=len(raw)-section['sh_size']
                regenerated[at:at+section['sh_size']]=section.data()
    assert bytes(regenerated)==raw

def dispatch_case(directory,snapshot,cid,index=0,fault=None,commands=None):
    m=json.loads((directory/'manifest.json').read_text(encoding='utf-8'));row=m['rows'][index]
    with (snapshot/row['file']).open('rb') as f:f.seek(row['file_offset']);data=f.read(row['sectors']*512)
    assert hashlib.sha256(data).hexdigest()==row['sha256']
    staged=data if fault!='data_hash' else bytes([data[0]^1])+data[1:]
    pending=list(commands or [f'oem full resume {index:08x}','oem full stage','oem full commit','oem full pause'])
    vm,sym=load(directory/'full-write.elf');vm.mem_map(0xf1042000,4096)
    state=dict(receiving=False,received=0,ticks=4000000,current='',disk=bytes([0x7a])*len(data))
    replies=[];writes=[];reads=[];selected=[]
    if fault=='table_corruption':
        at=sym['full_chunks']+4;b=bytes(vm.mem_read(at,1));vm.mem_write(at,bytes([b[0]^1]))
    def timer(uc,access,address,size,value,user):
        if address==0xf104200c:uc.mem_write(address,struct.pack('<I',state['ticks']))
    def hook(uc,address,size,user):
        x0=uc.reg_read(UC_ARM64_REG_X0);x1=uc.reg_read(UC_ARM64_REG_X1);x2=uc.reg_read(UC_ARM64_REG_X2)
        if address==sym['usb_bulk_recv']:
            if state['receiving']:
                if fault=='short_receive':state['receiving']=False;ret(uc,0);return
                count=min(x1,len(staged)-state['received']);uc.mem_write(x0,staged[state['received']:state['received']+count])
                state['received']+=count
                if state['received']==len(staged):state['receiving']=False
                ret(uc,count);return
            if not pending:uc.emu_stop();return
            command=pending.pop(0);state['current']=command
            if fault=='late_commit' and command=='oem full commit':state['ticks']=360000000
            if fault=='late_resume':state['ticks']=320000000
            encoded=command.encode('ascii');uc.mem_write(x0,encoded);ret(uc,len(encoded))
        elif address==sym['usb_bulk_send']:
            response=bytes(uc.mem_read(x0,x1));replies.append(response)
            if response.startswith(b'DATA'):
                assert response==f'DATA{len(data):08x}'.encode();state['receiving']=True;state['received']=0
            ret(uc,len(response))
        elif address==sym['usb_bulk_enable_pending']:ret(uc)
        elif address==sym['recovery_read_identity']:
            ext=bytearray(512);struct.pack_into('<I',ext,212,0x3a4000+(fault=='capacity'));ext[226]=32;ext[179]=m['boot_config_upper_bits']
            if fault in ('user_wp','boot_wp','boot_wp_status','cache'):
                ext[{'user_wp':171,'boot_wp':173,'boot_wp_status':174,'cache':33}[fault]]=1
            if fault=='boot_config':ext[179]^=8
            unit=bytes([cid[0]^1])+cid[1:] if fault=='unit' else cid
            uc.mem_write(x0,unit);uc.mem_write(x1,bytes(ext));ret(uc)
        elif address==sym['mmc_select_partition']:
            assert x0 in (0,1,2);selected.append(x0);ret(uc,-1 if fault=='select' else 0)
        elif address==sym['mmc_write_blocks']:
            assert selected[-1]==row['dev'] and x0==row['start'] and x2==row['sectors']
            received=bytes(uc.mem_read(x1,x2*512));assert received==data
            writes.append(dict(dev=row['dev'],start=x0,sectors=x2))
            if fault!='write':state['disk']=(bytes([received[0]^1])+received[1:]) if fault=='readback_hash' else received
            ret(uc,-1 if fault=='write' else 0)
        elif address==sym['mmc_wait_ready']:ret(uc,-7 if fault=='status' else 0)
        elif address==sym['mmc_read_blocks']:
            assert selected[-1]==row['dev'] and row['start']<=x0<row['start']+row['sectors']
            assert 0<x2<=32 and x0+x2<=row['start']+row['sectors'];reads.append((x0,x2))
            off=(x0-row['start'])*512;uc.mem_write(x1,state['disk'][off:off+x2*512]);ret(uc,-1 if fault=='read' else 0)
    vm.hook_add(UC_HOOK_MEM_READ,timer,begin=0xf104200c,end=0xf104200f)
    for name in ('usb_bulk_recv','usb_bulk_send','usb_bulk_enable_pending','recovery_read_identity',
        'mmc_select_partition','mmc_write_blocks','mmc_wait_ready','mmc_read_blocks'):
        vm.hook_add(UC_HOOK_CODE,hook,begin=sym[name],end=sym[name])
    vm.emu_start(sym['fastboot_loop'],STOP,count=200000000)
    assert not pending and not state['receiving']
    assert len(writes)<=1
    if commands is not None:
        if commands==['getvar:product']:assert replies==[('OKAY'+m['product']).encode()] and not writes
        elif 'oem full commit' not in commands:assert replies[-1].startswith(b'FAIL') and not writes
        else:assert len(writes)==1 and replies[-1].startswith(b'FAIL')
    elif fault:
        assert replies[-1].startswith(b'FAIL'),(fault,replies[-3:])
        assert len(writes)==(1 if fault in ('write','status','read','readback_hash') else 0)
    else:
        assert len(writes)==1 and state['disk']==data and replies[-1]==b'OKAYfull boot batch closed ready'
        assert b'OKAYfull raw chunk written verified' in replies
        assert sum(count for _,count in reads)==row['sectors']
    return dict(name=f'command_sequence' if commands else (fault or f'write_dev{row["dev"]}_start{row["start"]:x}'),
        batch=m['number'],index=index,result='passed',simulated_storage_write_calls=len(writes))

def mmio_large_write(elf,write_protect=False):
    vm,sym=load(elf);base=0xf10d6000;timer=0xf1042000
    vm.mem_map(base,4096);vm.mem_map(timer,4096)
    vm.mem_write(sym['mmc_ready'],struct.pack('<I',1));vm.mem_write(sym['mmc_rca'],struct.pack('<I',1))
    data=bytes((i*13+9)&255 for i in range(512*1024));pointer=sym['download_buf'];vm.mem_write(pointer,data)
    state=dict(command=-1,commands=[],words=[],ticks=0)
    def read(uc,access,address,size,value,user):
        v=None
        if address==timer+12:state['ticks']+=200000;v=state['ticks']
        elif address in (base+0x2f,base+0x24):v=0
        elif address==base+0x30:v=0x13
        elif address==base+0x32:v=1
        elif address==base+0x10:v=0x900|((1<<26) if write_protect and state['command']==13 else 0)
        if v is not None:uc.mem_write(address,int(v).to_bytes(size,'little'))
    def write(uc,access,address,size,value,user):
        if address==base+0x0e:
            assert size==2;state['command']=(value>>8)&63;state['commands'].append(state['command'])
        elif address==base+0x20:assert size==4;state['words'].append(value)
    vm.hook_add(UC_HOOK_MEM_READ,read,begin=base,end=base+4095)
    vm.hook_add(UC_HOOK_MEM_READ,read,begin=timer+12,end=timer+15)
    vm.hook_add(UC_HOOK_MEM_WRITE,write,begin=base,end=base+4095)
    vm.reg_write(UC_ARM64_REG_X0,0x3a3c00);vm.reg_write(UC_ARM64_REG_X1,pointer);vm.reg_write(UC_ARM64_REG_X2,1024)
    vm.emu_start(sym['mmc_write_blocks'],STOP,count=3000000)
    assert vm.reg_read(UC_ARM64_REG_PC)==STOP and state['commands']==[25,13]
    assert b''.join(struct.pack('<I',word) for word in state['words'])==data
    result=vm.reg_read(UC_ARM64_REG_X0)&0xffffffff
    assert result==(0xfffffff9 if write_protect else 0)
    return dict(name='large_PIO_CMD25_1024_sectors'+('_write_protection_status' if write_protect else ''),result='passed',commands=state['commands'])

def main(preparation,plan,output):
    preparation,plan=Path(preparation).resolve(),Path(plan).resolve()
    p=json.loads((plan/'plan.json').read_text(encoding='utf-8'));snapshot=preparation/p['snapshot_directory']
    source=json.loads((snapshot/'manifest.json').read_text(encoding='utf-8'))
    cid=bytes.fromhex(source['identity']['cid_register_bytes']);batches=[];manifests={};elfs={};cases=[]
    for item in p['batches']:
        d=plan/item['directory'];m=json.loads((d/'manifest.json').read_text(encoding='utf-8'));image_matches(d)
        assert file_sha(d/'manifest.json')==item['manifest_sha256'] and file_sha(d/'full-write.bin')==item['binary_sha256']
        batches.append((d,m));manifests[str(item['number'])]=file_sha(d/'manifest.json');elfs[str(item['number'])]=file_sha(d/'full-write.elf')
        cases.append(dict(name=f'ELF_matches_injected_batch_{item["number"]}',result='passed'))
    first=batches[0][0];last,lm=batches[-1]
    for name,dev in (('boot1',2),('boot0',1)):
        index=next(i for i,row in enumerate(lm['rows']) if row['dev']==dev and row['start']==0)
        cases.append(dispatch_case(last,snapshot,cid,index))
    cases.append(dispatch_case(first,snapshot,cid))
    for fault in ('unit','capacity','cache','user_wp','boot_wp','boot_wp_status','boot_config',
        'table_corruption','short_receive','data_hash','late_resume','late_commit','select','write','status','read','readback_hash'):
        cases.append(dispatch_case(first,snapshot,cid,fault=fault));print('FULL_NATIVE_CASE '+fault,flush=True)
    for command in ('getvar:product','flash:nflasha','download:00080000','reboot','oem full stage 1','oem full resume 00000200',
        'oem full resume 0000000','oem full resume 00000000 extra','oem exec 0'):
        cases.append(dispatch_case(first,snapshot,cid,commands=[command]))
    cases.append(dispatch_case(first,snapshot,cid,commands=['oem full resume 00000000','oem full stage','oem full commit','oem full commit']))
    cases.append(mmio_large_write(first/'full-write.elf'));cases.append(mmio_large_write(first/'full-write.elf',True))
    report=dict(status='FULL_RESTORE_NATIVE_QUALIFICATION_PASSED',camera_access=False,physical_storage_writes=0,
        all_ELF_bytes_match_injectable_images=True,case_count=len(cases),cases=cases,plan_sha256=file_sha(plan/'plan.json'),
        manifest_sha256=manifests,ELF_sha256=elfs,source_sha256=file_sha(Path(__file__)))
    save_json(output,report)
    print(json.dumps({k:report[k] for k in ('status','case_count','camera_access','physical_storage_writes')},ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--plan',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);a=p.parse_args();main(a.preparation,a.plan,a.output)
