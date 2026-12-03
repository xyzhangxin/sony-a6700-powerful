"""Offline MMIO execution of the locked upstream eMMC writer.

This does not create an injectable writer and never accesses real hardware.
"""
import argparse
import json
from pathlib import Path
import struct
import subprocess
from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm64_const import UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_PC
from prepare import file_sha, save_json
from build_probe import BIN_TOOLS
from test_native import load, STOP

def build(preparation,out):
    reference=Path(preparation)/'pinned-upstream/payloads/fastboot'
    flags=['-target','aarch64-none-elf','-march=armv8-a','-mgeneral-regs-only',
           '-ffreestanding','-fno-builtin','-fno-stack-protector','-fno-pic',
           '-ffunction-sections','-fdata-sections','-O2','-g','-I'+str(reference/'include')]
    objects=[]
    for name in ('sdhci','delay'):
        obj=out/(name+'.o');objects.append(obj)
        subprocess.run([str(BIN_TOOLS/'clang.exe'),*flags,'-c',str(reference/'src'/(name+'.c')),
                        '-o',str(obj)],check=True,capture_output=True)
    elf=out/'mmc-writer-simulation-only.elf'
    subprocess.run([str(BIN_TOOLS/'ld.lld.exe'),'-Ttext=0x100000','-e','mmc_write_blocks',
                    '--gc-sections','--build-id=none','-o',str(elf),*map(str,objects)],check=True,capture_output=True)
    return elf

def case(elf,name,blocks=1,fault=None):
    vm,sym=load(elf)
    base=0xf10d6000;timer=0xf1042000
    vm.mem_map(base,4096);vm.mem_map(timer,4096)
    vm.mem_write(sym['mmc_ready'],struct.pack('<I',1))
    vm.mem_write(sym['mmc_rca'],struct.pack('<I',1))
    payload=bytes((i*13+9)&255 for i in range(max(1,blocks)*512))
    vm.mem_write(0x20000000,payload)
    state=dict(command=-1,commands=[],arguments=[],words=[],ticks=0,widths=[])
    def read(uc,access,address,size,value,user):
        v=None
        if address==timer+12:state['ticks']+=200000;v=state['ticks']
        elif address==base+0x2f:v=0
        elif address==base+0x24:v=3 if fault=='inhibit' else 0
        elif address==base+0x30:
            v=0x13
            if state['command'] in (24,25):
                if fault=='command_error':v=0x8000
                elif fault=='buffer_timeout':v=3
                elif fault=='transfer_timeout' and len(state['words'])==blocks*128:v=0x11
                elif fault=='second_block_timeout' and len(state['words'])>=128:v=3
        elif address==base+0x32:v=1
        elif address==base+0x10:
            v=0x900
            if state['command']==13:
                if fault=='write_protect':v=0x900|(1<<26)
                elif fault=='programming_timeout':v=7<<9
        if v is not None:uc.mem_write(address,int(v).to_bytes(size,'little'))
    def write(uc,access,address,size,value,user):
        if address==base+0x0e:
            state['widths'].append(size);state['command']=(value>>8)&63
            state['commands'].append(state['command'])
            state['arguments'].append(int.from_bytes(uc.mem_read(base+8,4),'little'))
        elif address==base+0x20:
            assert size==4;state['words'].append(value)
    vm.hook_add(UC_HOOK_MEM_READ,read);vm.hook_add(UC_HOOK_MEM_WRITE,write)
    vm.reg_write(UC_ARM64_REG_X0,0xed298)
    vm.reg_write(UC_ARM64_REG_X1,0x20000000)
    vm.reg_write(UC_ARM64_REG_X2,blocks)
    vm.emu_start(sym['mmc_write_blocks'],STOP,count=2000000)
    assert vm.reg_read(UC_ARM64_REG_PC)==STOP
    rc=vm.reg_read(UC_ARM64_REG_X0)&0xffffffff
    rc=rc-(1<<32) if rc&(1<<31) else rc
    expected={None:0,'inhibit':-1,'command_error':-3,'buffer_timeout':-6,
              'transfer_timeout':-5,'write_protect':-7,'programming_timeout':-5,'second_block_timeout':-6}[fault]
    assert rc==expected,(name,rc,state['commands'])
    assert all(size==2 for size in state['widths'])
    data=b''.join(struct.pack('<I',n) for n in state['words'])
    if fault is None and blocks:
        assert data==payload and state['commands']==([24,13] if blocks==1 else [25,13])
        assert state['arguments'][0]==0xed298 and state['arguments'][1]==0x10000
    if fault=='second_block_timeout':assert state['commands']==[25,12] and data==payload[:512]
    assert sum(n in (24,25) for n in state['commands'])<=1
    return dict(name=name,result='passed',return_code=rc,commands=state['commands'],
                words_sent=len(state['words']),automatic_storage_command_retries=0)

def main(preparation,out):
    out=Path(out).resolve();out.mkdir()
    elf=build(Path(preparation).resolve(),out)
    cases=[case(elf,'single_sector_with_CMD13'),case(elf,'two_sectors_with_CMD13',2),
           case(elf,'empty_write_no_command',0)]
    for fault in ('inhibit','command_error','buffer_timeout','transfer_timeout','write_protect','programming_timeout'):
        cases.append(case(elf,fault,fault=fault))
    cases.append(case(elf,'multiblock_failure_stops_with_CMD12',2,'second_block_timeout'))
    report=dict(status='OFFLINE_MMC_WRITER_MMIO_PASSED',camera_access=False,
        injectable_writer_produced=False,physical_storage_write_commands=0,case_count=len(cases),
        upstream_sdhci_sha256=file_sha(Path(preparation)/'pinned-upstream/payloads/fastboot/src/sdhci.c'),
        simulation_elf_sha256=file_sha(elf),test_source_sha256=file_sha(Path(__file__)),cases=cases)
    save_json(out/'qualification.json',report)
    print(json.dumps({k:report[k] for k in ('status','case_count','camera_access','injectable_writer_produced')}))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();main(a.preparation,a.out)
