"""Offline full-snapshot host checks with temporary files and mock endpoints."""
import argparse,ast,contextlib,copy,hashlib,io,json,tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import serial,serial.tools.list_ports,usb.core,usb.backend.libusb1
import full_backup_session as host
from prepare import file_sha,save_json
from build_full_read import USER_SECTORS,BOOT_SECTORS

def rejected(action):
    try:action()
    except (ValueError,RuntimeError,OSError,TimeoutError):return
    raise AssertionError('Bad material accepted')

def main(preparation,candidate,output):
    preparation,candidate=Path(preparation).resolve(),Path(candidate).resolve()
    m,identity,payload=host.validate_reader(preparation,candidate);cases=[]
    def case(name,action):action();cases.append(dict(name=name,result='passed'))
    def coverage():
        ordered=host.jobs();assert len(ordered)==119
        for target,end in (('nflasha',USER_SECTORS),('nflashaB0',BOOT_SECTORS),('nflashaB1',BOOT_SECTORS)):
            cursor=0
            for _,start,count in sorted((row for row in ordered if row[0]==target),key=lambda row:row[1]):
                assert start==cursor and 0<count<=0x8000;cursor+=count
            assert cursor==end
        assert sum(row[2]*512 for row in ordered)==1962934272
    case('all_three_physical_areas_no_holes_or_overlaps',coverage)
    def default():
        with (patch.object(serial,'Serial',side_effect=AssertionError('No serial')),
            patch.object(usb.core,'find',side_effect=AssertionError('No USB')),contextlib.redirect_stdout(io.StringIO()) as text):
            host.run(preparation,candidate,False)
        assert json.loads(text.getvalue())['camera_access'] is False
    case('default_does_not_enumerate_or_access_devices',default)
    ext=bytearray(512);ext[212:216]=USER_SECTORS.to_bytes(4,'little');ext[226]=32;ext[33]=0
    ext[249:253]=(65536).to_bytes(4,'little');ext[166]=20
    lines=['RCID '+identity['cid_register_bytes'],f'REMMC {USER_SECTORS:08x} 20','RCACHE 00 00010000 14']
    lines += [f'FEXT {off:03x} '+ext[off:off+24].hex() for off in range(0,512,24)]
    def parse_ok():
        live,raw=host.parse_full_info(lines);assert raw==bytes(ext) and live['cid_sha256']==identity['cid_sha256']
    case('full_EXT_CSD_reassembly_matches_geometry',parse_ok)
    for name,changed in (('missing',lines[:-1]),('duplicate',lines+[lines[-1]]),
        ('out_of_bounds',lines+['FEXT 1ff 0000']),('invalid_fragment',lines+['FEXT 000 zz']),
        ('geometry_disagreement',[line.replace('REMMC 003a4000','REMMC 003a4001') for line in lines])):
        case('reject_EXT_CSD_'+name,lambda changed=changed:rejected(lambda:host.parse_full_info(changed)))
    for path in (candidate/'full-read.bin',candidate/'source/fastboot.c'):
        def changed(path=path):
            real=host.file_sha
            with patch.object(host,'file_sha',lambda value:'0'*64 if Path(value)==path else real(value)):
                rejected(lambda:host.validate_reader(preparation,candidate))
        case('reject_changed_'+path.name,changed)
    def syntax():
        for name in ('full_backup_session.py','full_live_guide.py'):ast.parse(Path(__file__).with_name(name).read_text(encoding='utf-8'))
    case('backup_and_shared_operator_guide_parse',syntax)
    def mock_transaction(fault=None):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);reader=base/'reader';reader.mkdir();(reader/'manifest.json').write_bytes((candidate/'manifest.json').read_bytes())
            live=copy.deepcopy(identity);live.update(user_capacity_sectors=64,boot_partition_bytes=4*512)
            expected=copy.deepcopy(live)
            if fault=='identity':live['cid_sha256']='0'*64
            ordered=[('nflashaB0',0,4),('nflashaB1',0,4),('nflasha',0,32),('nflasha',32,32)]
            held=False;locks=0;reads=[]
            @contextlib.contextmanager
            def lock(_):
                nonlocal held,locks
                assert not held;held=True;locks+=1
                try:yield
                finally:held=False
            @contextlib.contextmanager
            def connect(_):assert held;yield object()
            def read(_,target,start,count):
                assert held;reads.append((target,start,count))
                if fault=='double_read' and len(reads)==2:return b'x'*(count*512)
                return bytes([start+1])*count*512
            mappings=((host,'USER_SECTORS',64),(host,'BOOT_SECTORS',4),(host,'jobs',lambda:ordered),
                (host,'validate_reader',lambda *a:(m,expected,payload)),(host,'validate_host',lambda *a:None),
                (host,'device_lock',lock),(host,'default_state_dir',lambda:base/'state'),
                (serial,'Serial',lambda *a,**k:contextlib.nullcontext(object())),
                (serial.tools.list_ports,'comports',lambda:[SimpleNamespace(vid=0x2e8a,pid=0x000a,device='MOCK')]),
                (host,'Pico',lambda stream:object()),(host,'transmit',lambda *a,**k:None),
                (usb.backend.libusb1,'get_backend',lambda **k:object()),(usb.core,'find',lambda **k:[object()]),
                (host,'connect',connect),(host,'query',lambda *a:{'okay':host.PRODUCT,'info':[]}),
                (host,'parse_full_info',lambda info:(live,bytes(ext))),(host,'read_region',read))
            with contextlib.ExitStack() as stack:
                for obj,name,value in mappings:stack.enter_context(patch.object(obj,name,value))
                if fault=='deadline':
                    calls=[0]
                    def clock():calls[0]+=1;return 0.0 if calls[0]==1 else 206.0
                    stack.enter_context(patch.object(host.time,'monotonic',clock))
                with contextlib.redirect_stdout(io.StringIO()):
                    if fault:rejected(lambda:host.run(base,reader,True))
                    else:host.run(base,reader,True)
            dirs=list(base.glob('full-backup-session-*'));assert len(dirs)==1 and locks==2 and not held
            result=json.loads((dirs[0]/'manifest.json').read_text(encoding='utf-8'))
            assert result['storage_data_writes']==0
            if fault:
                assert result['status']=='STOPPED_NO_AUTOMATIC_RETRY' and not result['all_chunks_double_read']
                assert len(reads)==(2 if fault=='double_read' else 0)
            else:
                assert result['status']=='FULL_PHYSICAL_BACKUP_COMPLETE' and len(reads)==8 and result['all_chunks_double_read']
                merged=dirs[0]/result['merged_user_area']['file'];assert merged.read_bytes()==bytes([1])*16384+bytes([33])*16384
                assert result['merged_user_area']['sha256']==file_sha(merged)
    case('mock_full_read_double_read_save_merge_and_USB_release',mock_transaction)
    for fault in ('identity','double_read','deadline'):case('mock_stop_'+fault,lambda fault=fault:mock_transaction(fault))
    report=dict(status='FULL_BACKUP_HOST_QUALIFICATION_PASSED',camera_access=False,physical_storage_writes=0,
        case_count=len(cases),cases=cases,source_sha256=file_sha(Path(__file__)),host_source_sha256=file_sha(Path(host.__file__)),
        guide_source_sha256=file_sha(Path(__file__).with_name('full_live_guide.py')),
        reader_manifest_sha256=file_sha(candidate/'manifest.json'))
    save_json(output,report);print(json.dumps({k:report[k] for k in ('status','camera_access','physical_storage_writes','case_count')},ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);a=p.parse_args();main(a.preparation,a.candidate,a.output)
