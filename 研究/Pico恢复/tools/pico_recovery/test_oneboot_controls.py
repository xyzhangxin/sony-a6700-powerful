"""Actual-ELF timer latch, product and fixed Darwin read-frame controls."""
import argparse,json,struct
from pathlib import Path
from unicorn import UC_HOOK_MEM_READ
from unicorn.arm64_const import UC_ARM64_REG_LR
from test_native import load,STOP
from test_darwin_read import simulate
from test_full_read import run_case
from build_oneboot_restore import PRODUCT
from prepare import save_json,file_sha

def main(preparation,candidate,output):
    p,c=Path(preparation).resolve(),Path(candidate).resolve();m=json.loads((c/'manifest.json').read_text(encoding='utf-8'))
    source=json.loads((p/m['snapshot_directory']/'manifest.json').read_text(encoding='utf-8'));cid=bytes.fromhex(source['identity']['cid_register_bytes'])
    elf=c/'table-payload.elf';cases=[]
    for tick,expected in ((3599996000,0),(3600000000,1)):
        vm,sym=load(elf);vm.mem_map(0xf1042000,4096);clock=[tick]
        def timer(uc,*args):uc.mem_write(0xf104200c,struct.pack('<I',clock[0]))
        vm.hook_add(UC_HOOK_MEM_READ,timer,begin=0xf104200c,end=0xf104200f)
        vm.emu_start(sym['one_clock_poll'],STOP,count=10000)
        assert int.from_bytes(vm.mem_read(sym['one_expired'],4),'little')==expected
        clock[0]=0;vm.reg_write(UC_ARM64_REG_LR,STOP);vm.emu_start(sym['one_clock_poll'],STOP,count=10000)
        assert int.from_bytes(vm.mem_read(sym['one_expired'],4),'little')==expected
        cases.append('native_deadline_'+str(tick)+'_remains_latched_through_wrap')
    replies,reads,selected,_=run_case(elf,cid,['getvar:product']);assert replies==[('OKAY'+PRODUCT).encode()] and not reads and not selected;cases.append('fixed_oneboot_product')
    result=simulate(elf,cid);assert result['replies'][-1]==b'OKAY' and result['packets']==[(0x200026fc,4),(0x2000003c,3)];cases.append('two_fixed_MCU_read_frames')
    for mode in ('unit','cache','crc','stale','length','busy'):
        result=simulate(elf,cid,mode);assert result['replies'][-1].startswith(b'FAIL');cases.append('MCU_read_reject_'+mode)
    save_json(output,dict(status='ONEBOOT_NATIVE_CONTROLS_PASSED',case_count=len(cases),cases=cases,camera_access=False,physical_storage_writes=0,
        watchdog_control_writes=0,manifest_sha256=file_sha(c/'manifest.json'),ELF_sha256=file_sha(elf),source_sha256=file_sha(Path(__file__))))
    print(json.dumps(dict(status='ONEBOOT_NATIVE_CONTROLS_PASSED',case_count=len(cases))))

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--preparation',type=Path,required=True);a.add_argument('--candidate',type=Path,required=True);a.add_argument('--output',type=Path,required=True);v=a.parse_args();main(v.preparation,v.candidate,v.output)
