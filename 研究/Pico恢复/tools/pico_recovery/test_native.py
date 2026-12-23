"""Execute the actual AArch64 probe and restore-policy prototype in Unicorn.

Only simulated registers and synthetic sectors are used. No USB imports.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
from elftools.elf.elffile import ELFFile
from unicorn import Uc,UC_ARCH_ARM64,UC_MODE_ARM,UC_HOOK_CODE,UC_HOOK_MEM_READ,UC_HOOK_MEM_WRITE
from unicorn.arm64_const import UC_ARM64_REG_PC,UC_ARM64_REG_SP,UC_ARM64_REG_LR,UC_ARM64_REG_X0,UC_ARM64_REG_X1,UC_ARM64_REG_X2
from prepare import ROOT,REPO,save_json,file_sha
from build_probe import BIN_TOOLS,PRODUCT

HERE=Path(__file__).resolve().parent
STOP=0x30000000

def load(path):
    vm=Uc(UC_ARCH_ARM64,UC_MODE_ARM)
    with Path(path).open('rb') as f:
        elf=ELFFile(f)
        symbols={s.name:int(s['st_value']) for s in elf.get_section_by_name('.symtab').iter_symbols() if s['st_shndx']!='SHN_UNDEF'}
        covered=set()
        for seg in elf.iter_segments():
            if seg['p_type']!='PT_LOAD' or not seg['p_memsz']:continue
            lo=int(seg['p_vaddr'])&~4095;hi=(int(seg['p_vaddr'])+int(seg['p_memsz'])+4095)&~4095
            for page in range(lo,hi,4096):
                if page not in covered:vm.mem_map(page,4096);covered.add(page)
            vm.mem_write(int(seg['p_vaddr']),seg.data())
    vm.mem_map(0x20000000,0x20000);vm.mem_map(STOP,4096)
    vm.reg_write(UC_ARM64_REG_SP,0x2001f000);vm.reg_write(UC_ARM64_REG_LR,STOP)
    return vm,symbols

def ret(vm,result=0):
    vm.reg_write(UC_ARM64_REG_X0,result & ((1<<64)-1));vm.reg_write(UC_ARM64_REG_PC,vm.reg_read(UC_ARM64_REG_LR))

def driver_case(elf,fail_command=None):
    vm,sym=load(elf)
    base=0xf10d6000;timer=0xf1042000
    vm.mem_map(base,4096);vm.mem_map(timer,4096)
    ext=bytearray((i*7+3)&255 for i in range(512))
    ext[212:216]=(0x1000000).to_bytes(4,'little');ext[226]=32;ext[33]=1;ext[249:253]=(1024).to_bytes(4,'little')
    cid=bytes.fromhex('112233445566778899aabbccddeeff00')
    state=dict(command=-1,commands=[],words=0,ticks=0)
    def read(uc,access,address,size,value,user):
        v=None
        if address==timer+12:state['ticks']+=4000;v=state['ticks']
        elif address==base+0x2f:v=0
        elif address==base+0x24:v=0
        elif address==base+0x2c:v=0x107
        elif address==base+0x40:v=48<<8
        elif address==base+0x30:v=0x8000 if state['command']==fail_command else 0x23
        elif address==base+0x36:v=0
        elif address==base+0x32:v=1
        elif base+0x10<=address<base+0x20:
            if state['command']==2:v=int.from_bytes(cid[address-base-0x10:address-base-0x10+4],'little')
            else:v=0xc0ff8080 if state['command']==1 else 0x900
        elif address==base+0x20:
            at=state['words']*4;v=int.from_bytes(ext[at:at+4],'little');state['words']+=1
        if v is not None:uc.mem_write(address,int(v).to_bytes(size,'little'))
    def write(uc,access,address,size,value,user):
        if address==base+0x0e:
            state['command']=(value>>8)&63;state['commands'].append(state['command'])
    vm.hook_add(UC_HOOK_MEM_READ,read);vm.hook_add(UC_HOOK_MEM_WRITE,write)
    vm.reg_write(UC_ARM64_REG_X0,0x20000000);vm.reg_write(UC_ARM64_REG_X1,0x20001000)
    vm.emu_start(sym['recovery_read_identity'],STOP,count=500000)
    rc=vm.reg_read(UC_ARM64_REG_X0)&0xffffffff
    assert vm.reg_read(UC_ARM64_REG_PC)==STOP
    assert not set(state['commands'])&{24,25,35,36,38}
    if fail_command is None:
        assert rc==0 and bytes(vm.mem_read(0x20000000,16))==cid
        assert bytes(vm.mem_read(0x20001000,512))==ext
        assert state['commands']==[0,1,2,3,7,6,6,8]
    else:assert rc!=0
    return dict(name='CID_EXT_CSD_'+('success' if fail_command is None else f'command_{fail_command}_error'),commands=state['commands'],storage_data_writes=0)

def dispatch_case(elf,command,expect_prefix):
    vm,sym=load(elf);replies=[];reads=[];calls=[0]
    def hook(uc,address,size,user):
        if address==sym['usb_bulk_recv']:
            if calls[0]:uc.emu_stop();return
            calls[0]+=1;uc.mem_write(uc.reg_read(UC_ARM64_REG_X0),command.encode());ret(uc,len(command))
        elif address==sym['usb_bulk_send']:
            replies.append(bytes(uc.mem_read(uc.reg_read(UC_ARM64_REG_X0),uc.reg_read(UC_ARM64_REG_X1))));ret(uc,len(replies[-1]))
        elif address==sym['usb_bulk_enable_pending']:ret(uc)
        elif address==sym.get('mmc_init'):
            reads.append('init');uc.mem_write(sym['mmc_ready'],struct.pack('<I',1));ret(uc)
        elif address==sym.get('mmc_select_partition'):reads.append('select');ret(uc)
        elif address==sym.get('mmc_read_blocks'):
            reads.append('read');table=bytearray(16*512);table[:8]=b'82462.00';struct.pack_into('<I',table,8,8)
            struct.pack_into('<4I',table,32+7*16,0xec000,0x20000,5,0xffffffff)
            uc.mem_write(uc.reg_read(UC_ARM64_REG_X1),bytes(table));ret(uc)
        elif address==sym.get('recovery_read_identity'):
            reads.append('identity');uc.mem_write(uc.reg_read(UC_ARM64_REG_X0),bytes(range(1,17)))
            ext=bytearray(512);struct.pack_into('<I',ext,212,0x1000000);ext[226]=32;ext[33]=1
            uc.mem_write(uc.reg_read(UC_ARM64_REG_X1),bytes(ext));ret(uc)
    vm.hook_add(UC_HOOK_CODE,hook)
    vm.emu_start(sym['fastboot_loop'],STOP,count=500000)
    assert replies and replies[-1].startswith(expect_prefix),(command,replies)
    if command=='oem partition':
        assert any(b'RCID ' in r for r in replies) and any(b'REMMC ' in r for r in replies)
        assert any(b'RCACHE ' in r for r in replies)
    elif command!='upload':assert not reads,(command,reads)
    return dict(name='dispatch_'+command,replies=[r.decode() for r in replies],storage_data_writes=0)

def policy_elf(out):
    shim=out/'adapter-stubs.c'
    shim.write_text('''int r_identity(void*a,void*b,void*c){return -1;}
int r_read(unsigned a,void*b){return -1;} int r_write(unsigned a,const void*b){return -1;}
int r_sync(void){return -1;} unsigned r_age_ms(void){return 0;}''',encoding='ascii')
    flags=['-target','aarch64-none-elf','-march=armv8-a','-mgeneral-regs-only','-ffreestanding','-fno-builtin',
        '-fno-stack-protector','-fno-pic','-O2','-g','-I'+str(REPO/'应用/src/a6700_unlock/native')]
    objects=[]
    for source in (HERE/'restore_policy.c',shim):
        obj=out/(source.stem+'.o');objects.append(obj)
        subprocess.run([str(BIN_TOOLS/'clang.exe'),*flags,'-c',str(source),'-o',str(obj)],check=True,capture_output=True)
    elf=out/'restore-policy.elf'
    subprocess.run([str(BIN_TOOLS/'ld.lld.exe'),'-Ttext=0x100000','-e','recovery_apply','--build-id=none',
        '-o',str(elf),*map(str,objects)],check=True,capture_output=True)
    return elf

def synthetic_capsule():
    starts=[0x253000,0x253200,0x24c600,0x495200,0x5c4e00,0x620800,0xcaae00,0xcab000,0x69e600]
    targets={0xec000+off//512:bytes([i+1])*512 for i,off in enumerate(starts)}
    raw=bytearray(struct.pack('<7I',0x31575250,1,9,1,0xec000,0x20000,0x379000)+bytes(range(1,17)))
    for lba,data in targets.items():raw+=struct.pack('<I',lba)+data+hashlib.sha256(data).digest()
    guard=bytes([0x5a])*512
    raw+=struct.pack('<I',0)+hashlib.sha256(guard).digest()+bytes(31*36)
    challenge=bytes([0xcc])*512;raw+=challenge+hashlib.sha256(challenge).digest()
    return raw,targets,{0:guard},challenge

def policy_case(elf,name,stage=1,fault=None,initial_disk=None,return_disk=False):
    vm,sym=load(elf);raw,targets,guards,challenge=synthetic_capsule()
    disk={**targets,**guards} if initial_disk is None else dict(initial_disk)
    writes=[];flushes=[];first=next(iter(targets));state=dict(age=1000)
    if fault=='bad_capsule_hash':raw[44+4]^=1
    if fault=='wrong_range':struct.pack_into('<I',raw,44,1)
    if fault=='wrong_guard':disk[0]=bytes(512)
    if fault=='late':state['age']=90000
    if fault=='bad_preimage':disk[first]=bytes([77])*512
    if stage in (3,4) and initial_disk is None:
        for lba in (list(targets) if stage==4 else [first]):disk[lba]=bytes([77])*512
    def hook(uc,address,size,user):
        x0=uc.reg_read(UC_ARM64_REG_X0);x1=uc.reg_read(UC_ARM64_REG_X1)
        if address==sym['r_identity']:
            uc.mem_write(x0,bytes(16) if fault=='wrong_unit' else bytes(range(1,17)))
            uc.mem_write(x1,struct.pack('<I',1 if fault=='small_capacity' else 0x1000000))
            uc.mem_write(uc.reg_read(UC_ARM64_REG_X2),struct.pack('<I',0 if fault=='cache_unqualified' else 1));ret(uc)
        elif address==sym['r_age_ms']:ret(uc,state['age'])
        elif address==sym['r_read']:
            if fault=='read_error':ret(uc,-1);return
            uc.mem_write(x1,disk.get(x0,bytes(512)));ret(uc)
        elif address==sym['r_write']:
            writes.append(x0)
            if fault=='write_error':ret(uc,-1);return
            data=bytes(uc.mem_read(x1,512));disk[x0]=bytes(512) if fault=='verify_error' else data;ret(uc)
        elif address==sym['r_sync']:flushes.append(1);ret(uc,-1 if fault=='flush_error' else 0)
    vm.hook_add(UC_HOOK_CODE,hook)
    vm.mem_write(0x20000000,bytes(raw));vm.reg_write(UC_ARM64_REG_X0,0x20000000);vm.reg_write(UC_ARM64_REG_X1,stage)
    vm.emu_start(sym['recovery_apply'],STOP,count=2000000)
    rc=vm.reg_read(UC_ARM64_REG_X0)&0xffffffff
    if not fault:
        assert rc==0,(name,rc)
        if stage==0:assert writes==[]
        elif stage in (1,2,3):assert writes==[first] and disk[first]==(challenge if stage==2 else targets[first])
        elif stage==4:assert writes==list(reversed(list(targets))) and all(disk[n]==b for n,b in targets.items())
    else:
        assert rc!=0,(name,rc)
        assert len(writes)==(1 if fault in ('write_error','flush_error','verify_error') else 0)
    if writes:
        before=len(writes)
        vm.reg_write(UC_ARM64_REG_SP,0x2001f000);vm.reg_write(UC_ARM64_REG_LR,STOP)
        vm.reg_write(UC_ARM64_REG_X0,0x20000000);vm.reg_write(UC_ARM64_REG_X1,stage)
        vm.emu_start(sym['recovery_apply'],STOP,count=2000000)
        assert len(writes)==before and vm.reg_read(UC_ARM64_REG_X0)&0xffffffff==0xffffffff
    result=dict(name=name,stage=stage,write_calls=len(writes),flush_calls=len(flushes),result='passed')
    if return_disk:result['_synthetic_disk']=disk
    return result

def main(build,out):
    build,out=Path(build).resolve(),Path(out).resolve();out.mkdir()
    manifest=json.loads((build/'manifest.json').read_text(encoding='utf-8'))
    if file_sha(build/manifest['binary']['file'])!=manifest['binary']['sha256']:raise ValueError('Probe binary changed')
    # Bind the emulated ELF instructions/data to the exact injectable .bin.
    raw=(build/manifest['binary']['file']).read_bytes();rebuilt=bytearray(len(raw))
    with (build/'recovery-probe.elf').open('rb') as f:
        elf=ELFFile(f)
        for section in elf.iter_sections():
            if not section['sh_flags']&2 or section['sh_type']=='SHT_NOBITS' or not section['sh_size']:continue
            offset=int(section['sh_addr'])-int(elf.header['e_entry'])
            if not 0<=offset<=len(raw)-int(section['sh_size']):raise ValueError('ELF allocatable file section outside injected image')
            rebuilt[offset:offset+section['sh_size']]=section.data()
    if bytes(rebuilt)!=raw:raise ValueError('Tested ELF differs from actual injected bytes')
    cases=[driver_case(build/'recovery-probe.elf',fail) for fail in (None,2,8)]
    for command in ('flash:nflasha','download:00000200','reboot','oem poke:1000:deadbeef','oem cetus','oem recovery commit'):
        cases.append(dispatch_case(build/'recovery-probe.elf',command,b'FAIL'))
    cases.append(dispatch_case(build/'recovery-probe.elf','getvar:product',('OKAY'+PRODUCT).encode()))
    cases.append(dispatch_case(build/'recovery-probe.elf','oem partition',b'OKAY'))
    policy=policy_elf(out)
    for stage in range(5):cases.append(policy_case(policy,f'policy_stage_{stage}',stage))
    for fault in ('bad_capsule_hash','wrong_range','wrong_guard','late','wrong_unit','small_capacity',
                  'cache_unqualified','bad_preimage','read_error','write_error','flush_error','verify_error'):
        cases.append(policy_case(policy,'policy_'+fault,fault=fault))
    challenge=policy_case(policy,'cold_challenge',stage=2,return_disk=True)
    persisted=challenge.pop('_synthetic_disk')
    restored=policy_case(policy,'cold_restore',stage=3,initial_disk=persisted,return_disk=True)
    final_disk=restored.pop('_synthetic_disk')
    _,targets,guards,_=synthetic_capsule()
    assert final_disk=={**targets,**guards}
    cases.append(dict(name='challenge_then_fresh_VM_restore',result='passed',
        separate_native_boots=True,non_target_sectors_unchanged=True,
        challenge_write_calls=challenge['write_calls'],restore_write_calls=restored['write_calls']))
    report=dict(status='OFFLINE_NATIVE_QUALIFICATION_PASSED',camera_access=False,case_count=len(cases),
        probe_binary_sha256=manifest['binary']['sha256'],probe_manifest_sha256=file_sha(build/'manifest.json'),
        tested_ELF_sha256=file_sha(build/'recovery-probe.elf'),ELF_loadable_bytes_match_binary=True,
        test_source_sha256=file_sha(Path(__file__)),
        restore_policy_sha256=file_sha(HERE/'restore_policy.c'),
        platform_flash_adapter_qualified_on_hardware=False,hardware_write_calls=0,cases=cases)
    save_json(out/'qualification.json',report)
    print(json.dumps({k:report[k] for k in ('status','case_count','camera_access','hardware_write_calls')}))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--build',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();main(a.build,a.out)
