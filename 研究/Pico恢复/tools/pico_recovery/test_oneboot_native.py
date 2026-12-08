"""Execute the one-boot fixed writer; boundary prefixes are simulated, no device I/O."""
import argparse,hashlib,json,struct
from pathlib import Path
from elftools.elf.elffile import ELFFile
from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_READ
from unicorn.arm64_const import UC_ARM64_REG_X0,UC_ARM64_REG_X1,UC_ARM64_REG_X2
from test_native import load,ret,STOP
from test_cache_benchmark import cpu_setup
from full_restore_session import source_data
from prepare import file_sha,save_json

def exercise(p,d,index=0,fault=None,commands=None):
    m=json.loads((d/'manifest.json').read_text(encoding='utf-8'));row=m['rows'][index];snapshot=p/m['snapshot_directory']
    cid=bytes.fromhex(json.loads((snapshot/'manifest.json').read_text(encoding='utf-8'))['identity']['cid_register_bytes'])
    table=(d/'fixed-table.bin').read_bytes();data=source_data(snapshot,row);state=dict(receive=b'',received=0,current='',ticks=4000000,disk=b'x'*len(data))
    if fault=='manifest_hash':table=table[:-1]+bytes([table[-1]^1])
    raw=data if fault!='data_hash' else bytes([data[0]^1])+data[1:]
    pending=list(commands or (['oem full manifest','oem full resume 00000000','oem full stage','oem full commit'] if m['storage_data_writes'] else ['oem full manifest','oem full stats']))
    if fault in ('last_completion','partial_pause'):pending.append('oem full pause')
    if fault=='restart_after_write':pending.append('oem full resume 00000000')
    if fault=='duplicate_commit':pending.append('oem full commit')
    vm,sym=load(d/'table-payload.elf');cpu=cpu_setup(vm,sym,supported=fault!='no_SHA2');vm.mem_map(0xf1042000,4096)
    responses=[];writes=[];reads=[];selected=[]
    def timer(uc,*args):uc.mem_write(0xf104200c,struct.pack('<I',state['ticks']))
    def mutate(uc):
        at=sym['full_table']+index*44+4;uc.mem_write(at,struct.pack('<I',0))
    def hook(uc,address,size,user):
        x0=uc.reg_read(UC_ARM64_REG_X0);x1=uc.reg_read(UC_ARM64_REG_X1);x2=uc.reg_read(UC_ARM64_REG_X2)
        if address==sym['usb_bulk_recv']:
            if state['receive']:
                if fault=='short_manifest' and state['current']=='oem full manifest':state['receive']=b'';ret(uc,0);return
                n=min(x1,len(state['receive'])-state['received']);uc.mem_write(x0,state['receive'][state['received']:state['received']+n]);state['received']+=n
                if state['received']==len(state['receive']):state['receive']=b''
                ret(uc,n);return
            if not pending:uc.emu_stop();return
            cmd=pending.pop(0);state['current']=cmd
            # Simulate a verified prefix for boundary transitions, without emulating 2 GiB of writes.
            if cmd=='oem full stage' and index:
                uc.mem_write(sym['full_index'],struct.pack('<I',index));uc.mem_write(sym['full_writes'],struct.pack('<I',index))
            if fault=='counter_mismatch' and cmd=='oem full stage':uc.mem_write(sym['full_writes'],struct.pack('<I',1))
            if fault=='late_commit' and cmd=='oem full commit':state['ticks']=3600000000
            if fault=='late_manifest':state['ticks']=3400000000
            if fault=='mutate_table_before_stage' and cmd=='oem full stage':mutate(uc)
            if fault=='mutate_table_after_stage' and cmd=='oem full commit':mutate(uc)
            encoded=cmd.encode();uc.mem_write(x0,encoded);ret(uc,len(encoded))
        elif address==sym['usb_bulk_send']:
            response=bytes(uc.mem_read(x0,x1));responses.append(response)
            if response.startswith(b'DATA'):
                state['receive']=table if state['current']=='oem full manifest' else raw;state['received']=0
                assert response==f'DATA{len(state["receive"]):08x}'.encode()
            ret(uc,len(response))
        elif address==sym['usb_bulk_enable_pending']:ret(uc)
        elif address==sym['recovery_read_identity']:
            ext=bytearray(512);struct.pack_into('<I',ext,212,0x3a4000+(fault=='capacity'));ext[226]=32;ext[179]=8
            if fault in ('cache','user_wp','boot_wp','boot_wp_status'):ext[{'cache':33,'user_wp':171,'boot_wp':173,'boot_wp_status':174}[fault]]=1
            unit=bytes([cid[0]^1])+cid[1:] if fault=='unit' else cid
            uc.mem_write(x0,unit);uc.mem_write(x1,bytes(ext));ret(uc)
        elif address==sym.get('mmc_select_partition'):selected.append(x0);ret(uc,-1 if fault=='select' else 0)
        elif address==sym.get('mmc_write_blocks'):
            assert selected[-1]==row['dev'] and x0==row['start'] and x2==row['sectors']
            actual=bytes(uc.mem_read(x1,x2*512));assert actual==data;writes.append(index)
            state['disk']=bytes([data[0]^1])+data[1:] if fault=='read_hash' else data;ret(uc,-1 if fault=='write' else 0)
        elif address==sym.get('mmc_wait_ready'):ret(uc,-1 if fault=='status' else 0)
        elif address==sym.get('mmc_read_blocks'):
            assert row['start']<=x0 and x0+x2<=row['start']+1024 and x2<=32;reads.append((x0,x2))
            offset=(x0-row['start'])*512;uc.mem_write(x1,state['disk'][offset:offset+x2*512]);ret(uc,-1 if fault=='read' else 0)
    vm.hook_add(UC_HOOK_MEM_READ,timer,begin=0xf104200c,end=0xf104200f)
    for name in ('usb_bulk_recv','usb_bulk_send','usb_bulk_enable_pending','recovery_read_identity','mmc_select_partition','mmc_write_blocks','mmc_wait_ready','mmc_read_blocks'):
        if name in sym:vm.hook_add(UC_HOOK_CODE,hook,begin=sym[name],end=sym[name])
    vm.emu_start(sym['fastboot_loop'],STOP,count=220000000)
    assert not pending and cpu['cptr']==0x400 and not cpu['changes']
    expected_success=(fault in (None,'mutate_table_after_stage','last_completion')) and commands is None
    if expected_success:
        assert b'OKAYfixed full catalog authenticated' in responses
        if m['storage_data_writes']:assert writes==[index] and b'OKAYfull raw chunk written verified' in responses
        else:assert not writes and responses[-1]==b'OKAYfixed full catalog alive'
    else:
        assert responses[-1].startswith(b'FAIL'),(fault,commands,responses[-4:])
        assert len(writes)==(1 if fault in ('write','status','read','read_hash','partial_pause','restart_after_write','duplicate_commit') else 0)
    return dict(name=fault or str(commands or 'fixed_write_'+str(index)),index=index,passed=True,simulated_writes=len(writes))

def main(preparation,candidate):
    p,d=Path(preparation).resolve(),Path(candidate).resolve();m=json.loads((d/'manifest.json').read_text(encoding='utf-8'))
    raw=(d/'table-payload.bin').read_bytes();regenerated=bytearray(len(raw))
    with (d/'table-payload.elf').open('rb') as f:
        e=ELFFile(f)
        for s in e.iter_sections():
            if s['sh_flags']&2 and s['sh_type']!='SHT_NOBITS' and s['sh_size']:
                at=s['sh_addr']-e.header['e_entry'];assert 0<=at<=len(raw)-s['sh_size'];regenerated[at:at+s['sh_size']]=s.data()
    assert bytes(regenerated)==raw;cases=[dict(name='ELF_matches_binary',passed=True)]
    cases.append(exercise(p,d))
    for fault in ('manifest_hash','short_manifest','unit','capacity','cache','user_wp','boot_wp','boot_wp_status','no_SHA2','late_manifest'):
        cases.append(exercise(p,d,fault=fault))
    for cmd in ('flash:nflasha','download:00080000','reboot','oem exec 0','oem full resume 00000000'):
        cases.append(exercise(p,d,commands=[cmd]))
    if m['storage_data_writes']:
        for fault in ('partial_pause','restart_after_write','duplicate_commit','counter_mismatch'):cases.append(exercise(p,d,fault=fault))
        cases.append(exercise(p,d,index=3743,fault='last_completion'))
        for index in (3727,3728,3735,3736,3743):cases.append(exercise(p,d,index))
        for fault in ('data_hash','late_commit','select','write','status','read','read_hash','mutate_table_before_stage','mutate_table_after_stage'):
            cases.append(exercise(p,d,fault=fault))
        for commands in (['oem full stage'],['oem full commit'],['oem full manifest','oem full manifest'],
            ['oem full manifest','oem full resume 00000102'],['oem full manifest','oem full resume 00000ea0']):
            cases.append(exercise(p,d,commands=commands))
    report=dict(status='ONEBOOT_FIXED_RESTORE_NATIVE_PASSED',
        case_count=len(cases),cases=cases,camera_access=False,physical_storage_writes=0,manifest_sha256=file_sha(d/'manifest.json'),
        ELF_sha256=file_sha(d/'table-payload.elf'),source_sha256=file_sha(Path(__file__)))
    save_json(d/'native-qualification.json',report);print(json.dumps({k:report[k] for k in ('status','case_count')}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    a=p.parse_args();main(a.preparation,a.candidate)
