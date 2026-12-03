"""Actual read-only cache probe: CPU register preservation and fault exits."""
import argparse,hashlib,json,struct
from pathlib import Path
from elftools.elf.elffile import ELFFile
from unicorn import UC_HOOK_CODE,UC_HOOK_INSN,UC_HOOK_MEM_READ
from unicorn.arm64_const import UC_ARM64_INS_MRS,UC_ARM64_INS_MSR,UC_ARM64_REG_X0,UC_ARM64_REG_X1,UC_ARM64_REG_X2,UC_ARM64_REG_PSTATE
from test_native import load,ret,STOP
from test_full_read import run_case
from w2_session import validate_w2
from prepare import file_sha,save_json

def cpu_setup(vm,sym,control=0x30c50830,supported=True,el=3):
    vm.reg_write(UC_ARM64_REG_PSTATE,0x3cd);vm.cpr_write(3,0,1,0,2,3<<20)
    s=dict(sctlr=control,cptr=0x400,changes=[])
    def mrs(uc,reg,cp,user):
        key=(cp.op0,cp.op1,cp.crn,cp.crm,cp.op2)
        values={(3,0,4,2,2):el<<2,(3,0,0,6,0):0x1000 if supported else 0,(3,6,1,1,2):s['cptr'],(3,6,1,0,0):s['sctlr']}
        if key not in values:return 0
        uc.reg_write(reg,values[key]);return 1
    def msr(uc,reg,cp,user):
        key=(cp.op0,cp.op1,cp.crn,cp.crm,cp.op2);value=uc.reg_read(reg)
        if key==(3,6,1,1,2):s['cptr']=value;return 1
        if key==(3,6,1,0,0):
            assert value in (control,control|0x1000);s['sctlr']=value;s['changes'].append(value);return 1
        return 0
    vm.hook_add(UC_HOOK_INSN,mrs,None,1,0,UC_ARM64_INS_MRS);vm.hook_add(UC_HOOK_INSN,msr,None,1,0,UC_ARM64_INS_MSR)
    return s

def exercise(elf,cid,fault=None):
    control=0x30c50830|({'MMU':1,'data_cache':4,'already_cached':0x1000}.get(fault,0))
    vm,sym=load(elf);cpu=cpu_setup(vm,sym,control,fault!='no_SHA2',1 if fault=='EL1' else 3)
    vm.mem_map(0xf1042000,4096);state=dict(receiving=False,received=0,ticks=0,reads=0);pending=['oem benchmark cache','oem benchmark cache'];responses=[]
    data=bytes((i*17+(i>>8)*13+3)&255 for i in range(512*1024))
    def timer(uc,*args):state['ticks']+=4000;uc.mem_write(0xf104200c,struct.pack('<I',state['ticks']))
    def hook(uc,address,size,user):
        x0=uc.reg_read(UC_ARM64_REG_X0);x1=uc.reg_read(UC_ARM64_REG_X1);x2=uc.reg_read(UC_ARM64_REG_X2)
        if address==sym['usb_bulk_recv']:
            if state['receiving']:
                if fault=='short_receive':state['receiving']=False;ret(uc,0);return
                n=min(x1,len(data)-state['received']);uc.mem_write(x0,data[state['received']:state['received']+n]);state['received']+=n
                state['receiving']=state['received']!=len(data);ret(uc,n);return
            if not pending:uc.emu_stop();return
            cmd=pending.pop(0).encode();uc.mem_write(x0,cmd);ret(uc,len(cmd))
        elif address==sym['usb_bulk_send']:
            r=bytes(uc.mem_read(x0,x1));responses.append(r)
            if r==b'DATA00080000':state['receiving']=True
            ret(uc,len(r))
        elif address==sym['usb_bulk_enable_pending']:ret(uc)
        elif address==sym['recovery_read_identity']:
            ext=bytearray(512);struct.pack_into('<I',ext,212,0x3a4000);ext[226]=32;ext[179]=8
            uc.mem_write(x0,cid);uc.mem_write(x1,bytes(ext));ret(uc)
        elif address==sym['mmc_select_partition']:assert x0==0;ret(uc,-1 if fault=='select' else 0)
        elif address==sym['mmc_read_blocks']:
            assert 0x3a3c00<=x0<0x3a4000 and x2==32;state['reads']+=1;uc.mem_write(x1,bytes(x2*512))
            ret(uc,-1 if (fault=='read_before' and state['reads']==1) or (fault=='read_after' and state['reads']==33) else 0)
    vm.hook_add(UC_HOOK_MEM_READ,timer,begin=0xf104200c,end=0xf104200f)
    for name in ('usb_bulk_recv','usb_bulk_send','usb_bulk_enable_pending','recovery_read_identity','mmc_select_partition','mmc_read_blocks'):
        vm.hook_add(UC_HOOK_CODE,hook,begin=sym[name],end=sym[name])
    vm.emu_start(sym['fastboot_loop'],STOP,count=200000000)
    assert not pending and cpu['sctlr']==control and cpu['cptr']==0x400
    successful=fault in (None,'already_cached')
    assert (b'OKAYRAM cache benchmark complete' in responses)==successful and responses[-1].startswith(b'FAIL')
    assert cpu['changes']==([control|0x1000,control] if successful or fault=='read_after' else [])
    if successful:
        info=[r[4:].decode().split() for r in responses if r[:4]==b'INFO'];fields={v[0]:v[1:] for v in info}
        for prefix,expected in (('CACHEH0',data),('CACHEH1',data),('CACHER0',bytes(512*1024)),('CACHER1',bytes(512*1024))):
            assert ''.join(fields[prefix+str(i)][0] for i in (0,1))==hashlib.sha256(expected).hexdigest()
    return dict(name=fault or 'baseline_cache_enable_restore',passed=True,storage_writes=0,control_restored=True)

def main(preparation,candidate):
    p,candidate=Path(preparation).resolve(),Path(candidate).resolve();m=json.loads((candidate/'manifest.json').read_text(encoding='utf-8'))
    raw=(candidate/'cache-probe.bin').read_bytes();regenerated=bytearray(len(raw))
    with (candidate/'cache-probe.elf').open('rb') as f:
        e=ELFFile(f)
        for s in e.iter_sections():
            if s['sh_flags']&2 and s['sh_type']!='SHT_NOBITS' and s['sh_size']:
                at=s['sh_addr']-e.header['e_entry'];assert 0<=at<=len(raw)-s['sh_size'];regenerated[at:at+s['sh_size']]=s.data()
    assert bytes(regenerated)==raw
    cid=bytes.fromhex(validate_w2(p,p/'w2-pair-candidate')[2]['cid_register_bytes']);cases=[dict(name='ELF_matches_binary',passed=True)]
    for fault in (None,'already_cached','MMU','data_cache','no_SHA2','EL1','short_receive','select','read_before','read_after'):
        cases.append(exercise(candidate/'cache-probe.elf',cid,fault))
    for cmd in ('flash:nflasha','download:00080000','oem full commit','reboot','oem exec 0'):
        replies,reads,_,_=run_case(candidate/'cache-probe.elf',cid,[cmd]);assert replies[-1].startswith(b'FAIL') and not reads;cases.append(dict(name='reject_'+cmd,passed=True))
    report=dict(status='CACHE_PROBE_NATIVE_PASSED',case_count=len(cases),cases=cases,camera_access=False,physical_storage_writes=0,
        manifest_sha256=file_sha(candidate/'manifest.json'),ELF_sha256=file_sha(candidate/'cache-probe.elf'),source_sha256=file_sha(Path(__file__)))
    save_json(candidate/'native-qualification.json',report);print(json.dumps({k:report[k] for k in ('status','case_count')}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    a=p.parse_args();main(a.preparation,a.candidate)
