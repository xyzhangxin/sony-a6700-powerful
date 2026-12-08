"""Exercise actual RAM-only benchmark binary and strict host parser offline."""
import argparse,hashlib,json,struct
from pathlib import Path
from elftools.elf.elffile import ELFFile
from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_READ
from unicorn.arm64_const import UC_ARM64_REG_X0,UC_ARM64_REG_X1
from prepare import file_sha,save_json
from test_native import load,ret,STOP
from test_sha256_accel import setup_cpu
from test_full_read import run_case
from w2_session import validate_w2

def main(preparation,candidate):
    preparation,candidate=Path(preparation).resolve(),Path(candidate).resolve();cases=[]
    m=json.loads((candidate/'manifest.json').read_text(encoding='utf-8'))
    raw=(candidate/'hash-probe.bin').read_bytes();regenerated=bytearray(len(raw))
    with (candidate/'hash-probe.elf').open('rb') as f:
        e=ELFFile(f)
        for s in e.iter_sections():
            if s['sh_flags']&2 and s['sh_type']!='SHT_NOBITS' and s['sh_size']:
                at=s['sh_addr']-e.header['e_entry'];assert 0<=at<=len(raw)-s['sh_size'];regenerated[at:at+s['sh_size']]=s.data()
    assert bytes(regenerated)==raw;cases.append('ELF_matches_injectable_bytes')
    cid=bytes.fromhex(validate_w2(preparation,preparation/'w2-pair-candidate')[2]['cid_register_bytes'])
    for command in ('flash:nflasha','download:00080000','oem full commit','reboot','oem exec 0'):
        replies,reads,_,_=run_case(candidate/'hash-probe.elf',cid,[command]);assert replies[-1].startswith(b'FAIL') and not reads;cases.append(command)
    for supported in (True,False):
        vm,sym=load(candidate/'hash-probe.elf');cpu=setup_cpu(vm,sym,supported);vm.mem_map(0xf1042000,4096)
        state=dict(receiving=False,received=0,ticks=0);pending=['oem benchmark hash','oem benchmark hash'];responses=[]
        data=bytes((i*17+(i>>8)*13+3)&255 for i in range(512*1024));digest=hashlib.sha256(data).hexdigest()
        def timer(uc,*args):state['ticks']+=4000;uc.mem_write(0xf104200c,struct.pack('<I',state['ticks']))
        def hook(uc,address,size,user):
            x0=uc.reg_read(UC_ARM64_REG_X0);x1=uc.reg_read(UC_ARM64_REG_X1)
            if address==sym['usb_bulk_recv']:
                if state['receiving']:
                    n=min(x1,len(data)-state['received']);uc.mem_write(x0,data[state['received']:state['received']+n]);state['received']+=n
                    state['receiving']=state['received']!=len(data);ret(uc,n);return
                if not pending:uc.emu_stop();return
                cmd=pending.pop(0).encode();uc.mem_write(x0,cmd);ret(uc,len(cmd))
            elif address==sym['usb_bulk_send']:
                value=bytes(uc.mem_read(x0,x1));responses.append(value)
                if value==b'DATA00080000':state['receiving']=True
                ret(uc,len(value))
            elif address==sym['usb_bulk_enable_pending']:ret(uc)
            elif address==sym['recovery_read_identity']:
                ext=bytearray(512);struct.pack_into('<I',ext,212,0x3a4000);ext[226]=32;ext[179]=8
                uc.mem_write(x0,cid);uc.mem_write(x1,bytes(ext));ret(uc)
        vm.hook_add(UC_HOOK_MEM_READ,timer,begin=0xf104200c,end=0xf104200f)
        for name in ('usb_bulk_recv','usb_bulk_send','usb_bulk_enable_pending','recovery_read_identity'):
            vm.hook_add(UC_HOOK_CODE,hook,begin=sym[name],end=sym[name])
        vm.emu_start(sym['fastboot_loop'],STOP,count=240000000)
        assert not pending and state['received']==len(data) and cpu['cptr']==0x400
        assert b'OKAYRAM hash benchmark complete' in responses and responses[-1].startswith(b'FAIL')
        info=[r[4:].decode() for r in responses if r[:4]==b'INFO']
        for prefix in ('BENCHS','BENCHA'):
            actual=''.join(next(v.split()[1] for v in info if v.startswith(prefix+str(i)+' ')) for i in (0,1));assert actual==digest
        assert (cpu['ce_calls']>0)==supported;cases.append('benchmark_cpu_'+str(supported))
    report=dict(status='HASH_BENCHMARK_NATIVE_PASSED',case_count=len(cases),cases=cases,camera_access=False,physical_storage_writes=0,
        manifest_sha256=file_sha(candidate/'manifest.json'),ELF_sha256=file_sha(candidate/'hash-probe.elf'),source_sha256=file_sha(Path(__file__)))
    save_json(candidate/'native-qualification.json',report);print(json.dumps({k:report[k] for k in ('status','case_count')},ensure_ascii=False))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    a=p.parse_args();main(a.preparation,a.candidate)
