"""Native W1 integration tests; the eMMC boundary is a local byte dictionary."""
import argparse,hashlib,json,struct
from pathlib import Path
from elftools.elf.elffile import ELFFile
from unicorn import UC_HOOK_CODE,UC_HOOK_MEM_READ
from unicorn.arm64_const import UC_ARM64_REG_X0,UC_ARM64_REG_X1,UC_ARM64_REG_X2
from test_native import load,ret,STOP
from prepare import file_sha,save_json
from build_w1 import PRODUCT

def material(preparation,build):
    manifest=json.loads((build/'manifest.json').read_text(encoding='utf-8'))
    raw=(build/manifest['binary']['file']).read_bytes()
    assert hashlib.sha256(raw).hexdigest()==manifest['binary']['sha256']
    reconstructed=bytearray(len(raw))
    with (build/manifest['ELF']['file']).open('rb') as f:
        elf=ELFFile(f)
        for section in elf.iter_sections():
            if section['sh_flags']&2 and section['sh_type']!='SHT_NOBITS' and section['sh_size']:
                offset=section['sh_addr']-elf.header['e_entry']
                assert 0<=offset<=len(raw)-section['sh_size']
                reconstructed[offset:offset+section['sh_size']]=section.data()
    assert bytes(reconstructed)==raw
    plan=json.loads((preparation/'plan.json').read_text(encoding='utf-8'))
    baseline=Path(plan['backup_directory'])/'nflasha-00000000-00379000.raw'
    disk={}
    with baseline.open('rb') as f:
        for row in [*plan['guards'],*plan['entries']]:
            f.seek(row['lba']*512);data=f.read(512)
            assert hashlib.sha256(data).hexdigest()==row['raw_sha256'];disk[row['lba']]=data
    session=preparation/manifest['live_probe_directory']
    identity=json.loads((session/'result.json').read_text(encoding='utf-8'))['private_live_identity']
    return manifest,plan,disk,identity

def case(preparation,build,name,commands=None,fault=None):
    manifest,plan,disk,identity=material(preparation,build)
    before=dict(disk);target=plan['entries'][0]['lba']
    vm,symbols=load(build/manifest['ELF']['file'])
    vm.mem_map(0xf1042000,4096)
    cid=bytes.fromhex(identity['cid_register_bytes'])
    if fault=='unit':cid=bytes([cid[0]^1])+cid[1:]
    if fault=='guard':disk[plan['guards'][0]['lba']]=bytes(512)
    if fault=='preimage':disk[target]=bytes(512)
    if fault=='capsule':
        ptr=symbols['fixed_capsule']+48
        original=bytes(vm.mem_read(ptr,1));vm.mem_write(ptr,bytes([original[0]^1]))
    commands=list(commands or ['oem recovery commit']);writes=[];replies=[];reads=[];waits=[]
    def read_mmio(uc,access,address,size,value,user):
        if address==0xf104200c:uc.mem_write(address,struct.pack('<I',360000000 if fault=='late' else 4000000))
    def hook(uc,address,size,user):
        x0=uc.reg_read(UC_ARM64_REG_X0);x1=uc.reg_read(UC_ARM64_REG_X1);x2=uc.reg_read(UC_ARM64_REG_X2)
        if address==symbols['usb_bulk_recv']:
            if not commands:uc.emu_stop();return
            cmd=commands.pop(0).encode();uc.mem_write(x0,cmd);ret(uc,len(cmd))
        elif address==symbols['usb_bulk_send']:
            data=bytes(uc.mem_read(x0,x1));replies.append(data);ret(uc,len(data))
        elif address==symbols['usb_bulk_enable_pending']:ret(uc)
        elif address==symbols['recovery_read_identity']:
            ext=bytearray(512)
            struct.pack_into('<I',ext,212,identity['user_capacity_sectors']+(1 if fault=='capacity' else 0))
            ext[33]=1 if fault=='cache' else 0
            uc.mem_write(x0,cid);uc.mem_write(x1,bytes(ext));ret(uc)
        elif address==symbols['mmc_select_partition']:
            assert x0==0;ret(uc)
        elif address==symbols['mmc_read_blocks']:
            assert x2==1 and x0 in disk
            reads.append(x0)
            if fault=='read':ret(uc,-5);return
            uc.mem_write(x1,disk[x0]);ret(uc)
        elif address==symbols['mmc_write_blocks']:
            assert x0==target and x2==1
            data=bytes(uc.mem_read(x1,512));assert data==before[target]
            writes.append(x0)
            if fault=='write':ret(uc,-5);return
            disk[x0]=bytes(512) if fault=='verify' else data;ret(uc)
        elif address==symbols['mmc_wait_ready']:waits.append(1);ret(uc,-7 if fault=='status' else 0)
    vm.hook_add(UC_HOOK_MEM_READ,read_mmio);vm.hook_add(UC_HOOK_CODE,hook)
    vm.emu_start(symbols['fastboot_loop'],STOP,count=20000000)
    if name=='commit_once_then_reject_repeat':
        assert len(writes)==1 and disk==before
        assert any(r.startswith(b'OKAYW1 identical') for r in replies) and replies[-1].startswith(b'FAIL')
    elif name=='get_product':assert replies==[('OKAY'+PRODUCT).encode()] and not writes and not reads
    elif name.startswith('reject_'):assert replies[-1].startswith(b'FAIL') and not writes and not reads
    elif fault:
        assert replies[-1].startswith(b'FAIL'),(name,replies)
        assert len(writes)==(1 if fault in ('write','verify','status') else 0)
    else:
        assert replies[-1].startswith(b'OKAYW1 identical') and writes==[target] and disk==before
        assert len(waits)==1 and all(disk[lba]==data for lba,data in before.items())
    return dict(name=name,result='passed',storage_adapter_write_calls=len(writes),
        other_targets_written=False,responses=[b.decode(errors='replace') for b in replies],
        automatic_retries=0)

def main(preparation,build,out):
    preparation,build,out=map(lambda p:Path(p).resolve(),(preparation,build,out));out.mkdir()
    cases=[case(preparation,build,'identical_rewrite_and_verify'),
           case(preparation,build,'commit_once_then_reject_repeat',['oem recovery commit']*2),
           case(preparation,build,'get_product',['getvar:product'])]
    for cmd in ('flash:nflasha','download:00000200','reboot','oem recovery challenge','oem recovery commit 1',
                'oem poke:1000:deadbeef','oem cetus'):
        cases.append(case(preparation,build,'reject_'+cmd,[cmd]))
    for fault in ('unit','capacity','cache','late','guard','preimage','capsule','read','write','verify','status'):
        cases.append(case(preparation,build,'fault_'+fault,fault=fault))
    report=dict(status='W1_NATIVE_INTEGRATION_PASSED',camera_access=False,case_count=len(cases),
        manifest_sha256=file_sha(build/'manifest.json'),binary_sha256=file_sha(build/'w1-identical-sector.bin'),
        tested_ELF_sha256=file_sha(build/'w1-identical-sector.elf'),ELF_matches_injectable_bytes=True,
        source_sha256=file_sha(Path(__file__)),cases=cases,hardware_storage_write_commands=0)
    save_json(out/'qualification.json',report)
    print(json.dumps({k:report[k] for k in ('status','camera_access','case_count','hardware_storage_write_commands')}))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True)
    p.add_argument('--build',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();main(a.preparation,a.build,a.out)
