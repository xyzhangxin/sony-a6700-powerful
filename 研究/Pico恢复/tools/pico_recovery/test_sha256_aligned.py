"""Reuse the hash vectors and additionally test unaligned compression state."""
import argparse,hashlib,json,struct
from pathlib import Path
from unittest.mock import patch
from unicorn.arm64_const import UC_ARM64_REG_X0,UC_ARM64_REG_X1
import test_sha256_accel as original
from test_native import load,STOP
from sha256_aligned import header,vector_source
from prepare import file_sha,save_json
HERE=Path(__file__).resolve().parent
def main(preparation,out):
    p,out=Path(preparation).resolve(),Path(out).resolve();inputs=out.with_name(out.name+'-inputs');inputs.mkdir()
    (inputs/'sha256_armv8.c').write_text(vector_source(),encoding='ascii',newline='\n')
    (inputs/'sha256_runtime.c').write_bytes((HERE/'sha256_runtime.c').read_bytes())
    (inputs/'sha256_accel.py').write_bytes((HERE/'sha256_aligned.py').read_bytes())
    with patch.object(original,'HERE',inputs),patch.object(original,'accelerated_header',header):original.main(p,out)
    extra=[]
    for state_offset in (0,4,8,12):
        for data_offset in (0,1,3,8,15):
            vm,sym=load(out/'sha.elf');cpu=original.setup_cpu(vm,sym);vm.emu_start(sym['full_sha_begin'],STOP,count=10000)
            state=0x20000000+state_offset;data=0x20001000+data_offset
            initial=(0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19)
            vm.mem_write(state,struct.pack('<8I',*initial));block=b'abc\x80'+bytes(52)+(24).to_bytes(8,'big');vm.mem_write(data,block)
            vm.reg_write(UC_ARM64_REG_X0,state);vm.reg_write(UC_ARM64_REG_X1,data);vm.emu_start(sym['full_sha256_block_ce'],STOP,count=100000)
            words=struct.unpack('<8I',bytes(vm.mem_read(state,32)));assert struct.pack('>8I',*words)==hashlib.sha256(b'abc').digest()
            vm.reg_write(UC_ARM64_REG_X0,0x400);vm.emu_start(sym['full_sha_close'],STOP,count=10000);assert cpu['cptr']==0x400
            extra.append(dict(state_offset=state_offset,data_offset=data_offset,passed=True))
    report=dict(status='ALIGNED_SHA256_QUALIFICATION_PASSED',case_count=36+len(extra),base_vectors_sha256=file_sha(out/'qualification.json'),
        extra_cases=extra,source_sha256=file_sha(Path(__file__)),generator_sha256=file_sha(HERE/'sha256_aligned.py'),
        ELF_sha256=file_sha(out/'sha.elf'),camera_access=False,physical_storage_writes=0)
    save_json(out/'aligned-qualification.json',report);print(json.dumps({k:report[k] for k in ('status','case_count')}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();main(a.preparation,a.out)
