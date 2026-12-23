"""Compile and execute scalar/Arm SHA2 paths against hashlib, offline only."""
import argparse,hashlib,json,struct,subprocess
from pathlib import Path
from unicorn import UC_HOOK_CODE,UC_HOOK_INSN
from unicorn.arm64_const import UC_ARM64_INS_MRS,UC_ARM64_INS_MSR
from unicorn.arm64_const import UC_ARM64_REG_X0,UC_ARM64_REG_X1,UC_ARM64_REG_X2,UC_ARM64_REG_X3,UC_ARM64_REG_PSTATE,UC_ARM64_REG_PC
from build_probe import BIN_TOOLS
from prepare import save_json,file_sha
from sha256_accel import accelerated_header
from test_native import load,STOP
HERE=Path(__file__).resolve().parent

def setup_cpu(vm,symbols,supported=True,force=False):
    vm.reg_write(UC_ARM64_REG_PSTATE,0x3cd)
    vm.cpr_write(3,0,1,0,2,3<<20) # CPACR_EL1 FPEN for emulator
    state={'cptr':0x400,'writes':[],'ce_calls':0}
    def mrs(uc,reg,cp,user):
        key=(cp.op0,cp.op1,cp.crn,cp.crm,cp.op2)
        values={(3,0,4,2,2):12,(3,0,0,6,0):0x1000 if supported else 0,(3,6,1,1,2):state['cptr']}
        if key not in values:return 0
        uc.reg_write(reg,values[key]);return 1
    def msr(uc,reg,cp,user):
        if (cp.op0,cp.op1,cp.crn,cp.crm,cp.op2)==(3,6,1,1,2):
            state['cptr']=uc.reg_read(reg);state['writes'].append(state['cptr']);return 1
        return 0
    def ce(uc,address,size,user):
        assert supported and not force and state['cptr']&0x400==0
        state['ce_calls']+=1
    vm.hook_add(UC_HOOK_INSN,mrs,None,1,0,UC_ARM64_INS_MRS)
    vm.hook_add(UC_HOOK_INSN,msr,None,1,0,UC_ARM64_INS_MSR)
    vm.hook_add(UC_HOOK_CODE,ce,begin=symbols['full_sha256_block_ce'],end=symbols['full_sha256_block_ce'])
    if force:vm.mem_write(symbols['full_sha_force_scalar'],struct.pack('<I',1))
    return state

def build(preparation,out):
    out.mkdir();(out/'fl23_sha256.h').write_text(accelerated_header(preparation),encoding='ascii',newline='\n')
    (out/'fixture.c').write_text('''typedef unsigned int u32;typedef unsigned long long u64;typedef unsigned char u8;
#include "fl23_sha256.h"
void *memset(void *p,int c,__SIZE_TYPE__ n){volatile u8 *q=p;while(n--)*q++=(u8)c;return p;}
void fixture(const u8 *p,u32 n,u8 *out,u32 stride) {
    u64 saved=full_sha_begin();SHA256 s;sha_init(&s);
    while(n){u32 count=stride && stride<n?stride:n;sha_add(&s,p,count);p+=count;n-=count;}
    sha_end(&s,out);full_sha_close(saved);
}
''',encoding='ascii')
    flags=['-target','aarch64-none-elf','-ffreestanding','-fno-builtin','-fno-stack-protector','-fno-pic','-O2','-g','-I'+str(out)]
    objects=[]
    for source in (out/'fixture.c',HERE/'sha256_runtime.c',HERE/'sha256_armv8.c'):
        obj=out/(source.stem+'.o');objects.append(obj)
        arch=['-march=armv8-a+crypto'] if source.stem=='sha256_armv8' else ['-march=armv8-a','-mgeneral-regs-only','-mstrict-align']
        subprocess.run([str(BIN_TOOLS/'clang.exe'),*flags,*arch,'-c',str(source),'-o',str(obj)],check=True,capture_output=True)
    subprocess.run([str(BIN_TOOLS/'ld.lld.exe'),'-Ttext=0xfe020000','-e','fixture','--build-id=none','-o',str(out/'sha.elf'),*map(str,objects)],check=True,capture_output=True)

def main(preparation,out):
    preparation,out=Path(preparation).resolve(),Path(out).resolve();build(preparation,out);cases=[]
    for mode in ('ce','scalar','feature_absent'):
        for n,stride,unaligned in [(0,0,0),(3,0,0),(55,7,1),(56,13,3),(63,0,1),(64,0,0),(65,31,3),(127,11,1),(128,64,0),(1003,99,3),(512*1024,0,1),(512*1024,16384,0)]:
            vm,sym=load(out/'sha.elf');vm.mem_map(0x40000000,0x81000)
            state=setup_cpu(vm,sym,mode!='feature_absent',mode=='scalar')
            data=bytes((i*17+(i>>8)*13+3)&255 for i in range(n));address=0x40000000+unaligned
            vm.mem_write(address,data);output=0x20000000
            for reg,value in ((UC_ARM64_REG_X0,address),(UC_ARM64_REG_X1,n),(UC_ARM64_REG_X2,output),(UC_ARM64_REG_X3,stride)):vm.reg_write(reg,value)
            vm.emu_start(sym['fixture'],STOP,count=120000000)
            assert vm.reg_read(UC_ARM64_REG_PC)==STOP
            assert bytes(vm.mem_read(output,32))==hashlib.sha256(data).digest(),(mode,n,stride)
            assert state['cptr']==0x400 and (state['ce_calls']>0)==(mode=='ce')
            assert state['writes']==([0,0x400] if mode=='ce' else [])
            cases.append(dict(mode=mode,bytes=n,stride=stride,unaligned=unaligned,passed=True))
        print('SHA_TEST_MODE_PASSED '+mode,flush=True)
    result=dict(status='SHA256_ACCEL_OFFLINE_PASSED',camera_access=False,physical_storage_writes=0,cases=cases,case_count=len(cases),
        source_bindings={p.name:file_sha(p) for p in (Path(__file__),HERE/'sha256_accel.py',HERE/'sha256_armv8.c',HERE/'sha256_runtime.c')},ELF_sha256=file_sha(out/'sha.elf'))
    save_json(out/'qualification.json',result);print(json.dumps({k:result[k] for k in ('status','case_count')},ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();main(a.preparation,a.out)
