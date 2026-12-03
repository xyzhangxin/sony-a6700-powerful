"""Mock multiple independent Pico read boots, cancellation and comparison."""
import argparse,ast,contextlib,copy,hashlib,io,json,tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import serial,serial.tools.list_ports,usb.core,usb.backend.libusb1
import full_three_read as host
from prepare import file_sha,save_json
from test_full_backup_host import rejected

def main(preparation,candidate,output):
    preparation,candidate=Path(preparation).resolve(),Path(candidate).resolve()
    m,identity,payload=host.validate_reader(preparation,candidate);cases=[]
    def case(name,fn):fn();cases.append(dict(name=name,result='passed'))
    def local():
        with (patch.object(serial,'Serial',side_effect=AssertionError('No serial')),
            patch.object(usb.core,'find',side_effect=AssertionError('No USB')),contextlib.redirect_stdout(io.StringIO()) as text):
            host.run(preparation,candidate,False)
        r=json.loads(text.getvalue());assert r['expected_minimum_cold_boots']==3 and r['jobs_per_boot']==40 and r['read_start_limit_seconds']==130
    case('default_no_device_access_and_bounded_boot_count',local)
    def scenario(fault=None,verify=False):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);reader=base/'reader';reader.mkdir();(reader/'manifest.json').write_bytes((candidate/'manifest.json').read_bytes())
            snap=base/'snapshot';snap.mkdir();(snap/'manifest.json').write_text('{}')
            ordered=[('nflashaB0',0,4),('nflashaB1',0,4),('nflasha',0,16),('nflasha',16,16),('nflasha',32,32)]
            reference=dict(chunks=[dict(target=t,start_sector=s,sectors=n,sha256=hashlib.sha256(bytes([s+1])*n*512).hexdigest()) for t,s,n in ordered])
            if fault=='compare':reference['chunks'][0]['sha256']='0'*64
            expected=copy.deepcopy(identity);expected.update(user_capacity_sectors=64,boot_partition_bytes=4*512)
            held=False;locks=0;boot=0;reads=[];acks=[]
            @contextlib.contextmanager
            def lock(_):
                nonlocal held,locks
                assert not held;held=True;locks+=1
                try:yield
                finally:held=False
            class Input:
                def readline(self):
                    assert not held;acks.append(1)
                    return 'CANCEL\n' if fault=='cancel' else 'PREPARED_NO_NORMAL_BOOT\n'
            def transmit(*a,**k):
                nonlocal boot
                assert held;boot+=1
            @contextlib.contextmanager
            def connect(_):assert held;yield object()
            def live(_):
                value=copy.deepcopy(expected)
                if fault=='second_identity' and boot==2:value['cid_sha256']='0'*64
                return value,bytes(512)
            def read(_,target,start,count):
                assert held;reads.append((boot,target,start,count))
                return (b'x' if fault=='double_read' and len(reads)==2 else bytes([start+1]))*count*512
            mappings=((host,'USER_SECTORS',64),(host,'BOOT_SECTORS',4),(host,'JOBS_PER_BOOT',1 if fault=='cycle_budget' else 2),
                (host,'jobs',lambda:ordered),(host,'validate_reader',lambda *a:(m,expected,payload)),
                (host,'validate_cycle_host',lambda *a:None),(host,'validate_snapshot',lambda *a:reference),
                (host,'device_lock',lock),(host,'default_state_dir',lambda:base/'state'),
                (serial,'Serial',lambda *a,**k:contextlib.nullcontext(object())),
                (serial.tools.list_ports,'comports',lambda:[SimpleNamespace(vid=0x2e8a,pid=0x000a,device='MOCK')]),
                (host,'Pico',lambda stream:object()),(host,'transmit',transmit),
                (usb.backend.libusb1,'get_backend',lambda **k:object()),(usb.core,'find',lambda **k:[object()]),
                (host,'connect',connect),(host,'query',lambda *a:{'okay':host.PRODUCT,'info':[]}),
                (host,'parse_full_info',live),(host,'read_region',read),(host.sys,'stdin',Input()))
            with contextlib.ExitStack() as stack:
                for obj,name,value in mappings:stack.enter_context(patch.object(obj,name,value))
                with contextlib.redirect_stdout(io.StringIO()):
                    if fault:rejected(lambda:host.run(base,reader,True,snap if verify else None))
                    else:host.run(base,reader,True,snap if verify else None)
            dirs=list(base.glob('full-three-*-session-*'));assert len(dirs)==1 and not held
            result=json.loads((dirs[0]/'manifest.json').read_text(encoding='utf-8'))
            assert result['storage_data_writes']==0 and result['automatic_retries']==0
            if fault:
                assert result['status']=='STOPPED_NO_AUTOMATIC_RETRY' and not result['all_chunks_double_read']
                assert boot==(3 if fault=='cycle_budget' else (2 if fault=='second_identity' else 1))
                if fault=='cancel':assert len(reads)==4 and len(acks)==1
                if fault=='double_read':assert len(reads)==2
                if fault=='second_identity':assert len(reads)==4
                if fault=='cycle_budget':assert len(reads)==6 and len(acks)==2
            else:
                assert result['status']==('FULL_COLD_COMPARE_COMPLETE' if verify else 'FULL_PHYSICAL_BACKUP_COMPLETE')
                assert len(result['boots'])==3 and len(acks)==2 and locks==6 and len(reads)==10
                merged=(dirs[0]/result['merged_user_area']['file']).read_bytes()
                assert merged==bytes([1])*8192+bytes([17])*8192+bytes([33])*16384
                assert result['all_chunks_double_read'] and result['independent_all_byte_comparison_complete']==verify
    case('three_boot_full_snapshot_and_explicit_preparation_between_boots',scenario)
    case('three_boot_independent_full_snapshot_comparison',lambda:scenario(verify=True))
    for fault in ('cancel','double_read','second_identity'):case('stop_'+fault,lambda fault=fault:scenario(fault))
    case('stop_full_snapshot_mismatch',lambda:scenario('compare',True))
    case('stop_at_three_boot_limit_without_automatic_fourth_boot',lambda:scenario('cycle_budget'))
    def syntax():
        source=Path(__file__).with_name('full_three_guide.py').read_text(encoding='utf-8');ast.parse(source)
        assert "child.stdin.write('PREPARED_NO_NORMAL_BOOT\\n')" in source and '若出现日常界面' in source
    case('guide_acknowledges_no_normal_boot_and_parses',syntax)
    report=dict(status='FULL_SHORT_CYCLE_HOST_QUALIFICATION_PASSED',camera_access=False,physical_storage_writes=0,
        case_count=len(cases),cases=cases,source_sha256=file_sha(Path(__file__)),host_source_sha256=file_sha(Path(host.__file__)),
        guide_source_sha256=file_sha(Path(__file__).with_name('full_three_guide.py')),
        reader_manifest_sha256=file_sha(candidate/'manifest.json'))
    save_json(output,report);print(json.dumps({k:report[k] for k in ('status','case_count','camera_access','physical_storage_writes')},ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);a=p.parse_args();main(a.preparation,a.candidate,a.output)
