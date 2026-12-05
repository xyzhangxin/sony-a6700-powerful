"""Actual ELF fixed-frame Darwin reads, CRC/reply faults and no-writer checks."""
import argparse,json,struct
from pathlib import Path
from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_READ,UC_HOOK_MEM_WRITE
from unicorn.arm64_const import UC_ARM64_REG_X0,UC_ARM64_REG_X1,UC_ARM64_REG_X2
from test_native import load,ret,STOP
from build_darwin_read import PRODUCT
from full_backup_session import validate_reader
from prepare import file_sha,save_json

def crc16(data):
    crc=0xffff
    for value in data:
        crc^=value<<8
        for _ in range(8):crc=((crc<<1)^0x1021 if crc&0x8000 else crc<<1)&0xffff
    return crc

def simulate(elf,cid,mode='ok',command='oem darwin'):
    vm,sym=load(elf);sio=0xf1005000;gpio=0xf1021000;timer=0xf1042000
    for addr in (sio,gpio,timer):vm.mem_map(addr,4096)
    ext=bytearray(512);struct.pack_into('<I',ext,212,3817472);ext[226]=32;ext[179]=8
    if mode=='cache':ext[33]=1
    state=dict(commands=[command],replies=[],packets=[],ticks=0,rx=bytes(128));counters=bytes([250,20,255,0]);reloads=bytes([0,10,0])
    def code(uc,address,size,user):
        x0,x1,x2=[uc.reg_read(r) for r in (UC_ARM64_REG_X0,UC_ARM64_REG_X1,UC_ARM64_REG_X2)]
        if address==sym['usb_bulk_recv']:
            if not state['commands']:uc.emu_stop();return
            raw=state['commands'].pop(0).encode();uc.mem_write(x0,raw);ret(uc,len(raw))
        elif address==sym['usb_bulk_send']:state['replies'].append(bytes(uc.mem_read(x0,x1)));ret(uc,x1)
        elif address==sym['usb_bulk_enable_pending']:ret(uc)
        elif address==sym['recovery_read_identity']:
            value=bytes([cid[0]^1])+cid[1:] if mode=='unit' else cid;uc.mem_write(x0,value);uc.mem_write(x1,bytes(ext));ret(uc)
    def write(uc,access,address,size,value,user):
        if address!=sio or not value&0x20000000:return
        tx=bytes(uc.mem_read(sio+0x100,128));assert crc16(tx[:126])==int.from_bytes(tx[126:],'little')
        addr=int.from_bytes(tx[1:5],'little');length=tx[5]
        assert tx[0]==0x16 and not length&0x80 and (addr,length) in ((0x200026fc,4),(0x2000003c,3))
        assert tx[6:126]==bytes(120);state['packets'].append((addr,length))
        rx=bytearray(128);rx[:6]=tx[:6];rx[6:6+length]=counters if length==4 else reloads
        if mode=='stale':rx[1]^=4
        if mode=='length':rx[5]^=1
        rx[126:]=crc16(rx[:126]).to_bytes(2,'little')
        if mode=='crc':rx[127]^=1
        state['rx']=bytes(rx)
    def read(uc,access,address,size,value,user):
        if address==timer+12:state['ticks']+=4000;uc.mem_write(address,struct.pack('<I',state['ticks']))
        elif address==sio:uc.mem_write(address,struct.pack('<I',0x20000000 if mode=='busy' else 0))
        elif sio+0x100<=address<sio+0x180:
            off=address-(sio+0x100);uc.mem_write(address,state['rx'][off:off+size])
    vm.hook_add(UC_HOOK_CODE,code);vm.hook_add(UC_HOOK_MEM_WRITE,write);vm.hook_add(UC_HOOK_MEM_READ,read)
    vm.emu_start(sym['fastboot_loop'],STOP,count=6000000);assert not state['commands']
    assert state['replies'];return state

def main(preparation,candidate,output):
    p,candidate=Path(preparation).resolve(),Path(candidate).resolve();_,identity,_=validate_reader(p,p/'full-read-candidate')
    cid=bytes.fromhex(identity['cid_register_bytes']);m=json.loads((candidate/'manifest.json').read_text(encoding='utf-8'))
    assert m['product']==PRODUCT and not m['storage_data_writes'] and not m['watchdog_control_writes']
    assert file_sha(candidate/'full-read.bin')==m['binary']['sha256']
    import test_full_read as base
    old=base.PRODUCT;base.PRODUCT=PRODUCT
    try:base.main(p,candidate,p/'darwin-read-base-native-qualification.json')
    finally:base.PRODUCT=old
    cases=[];s=simulate(candidate/'full-read.elf',cid)
    assert s['replies']==[b'INFOcounters @200026fc: fa 14 ff 00',b'INFOreloads  @2000003c: 00 0a 00',b'OKAY']
    assert s['packets']==[(0x200026fc,4),(0x2000003c,3)];cases.append('two_fixed_read_frames_exact_crc_and_echo')
    for mode in ('unit','cache','crc','stale','length','busy'):
        s=simulate(candidate/'full-read.elf',cid,mode);assert s['replies'][-1].startswith(b'FAIL')
        assert len(s['packets'])==(0 if mode in ('unit','cache') else 8);cases.append('reject_'+mode)
    for command in ('oem darwin peek:200026fc:4','oem darwin poke:200026fc:ffffffff','oem full commit','flash:nflasha','oem exec 0'):
        s=simulate(candidate/'full-read.elf',cid,command=command);assert s['replies'][-1].startswith(b'FAIL') and not s['packets'];cases.append('reject_'+command)
    save_json(output,dict(status='DARWIN_FIXED_READ_NATIVE_PASSED',case_count=len(cases),base_full_read_cases=30,cases=cases,
        camera_access=False,physical_storage_writes=0,watchdog_control_writes=0,manifest_sha256=file_sha(candidate/'manifest.json'),
        binary_sha256=file_sha(candidate/'full-read.bin'),ELF_sha256=file_sha(candidate/'full-read.elf'),source_sha256=file_sha(Path(__file__)),
        base_qualification_sha256=file_sha(p/'darwin-read-base-native-qualification.json')))
    print(json.dumps(dict(status='DARWIN_FIXED_READ_NATIVE_PASSED',case_count=len(cases),base_full_read_cases=30)))

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--preparation',type=Path,required=True);a.add_argument('--candidate',type=Path,required=True);a.add_argument('--output',type=Path,required=True);v=a.parse_args();main(v.preparation,v.candidate,v.output)
