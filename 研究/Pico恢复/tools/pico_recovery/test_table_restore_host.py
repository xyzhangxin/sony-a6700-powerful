"""Mock real batch execution, durable journals and explicit checkpoint resume."""
import argparse,contextlib,copy,hashlib,io,json,tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import serial,serial.tools.list_ports,usb.core,usb.backend.libusb1
import table_restore_session as host
import full_restore_session as shared
from table_protocol import validate_candidate
from test_full_restore_host import status,rejected
from prepare import ROOT,file_sha,save_json
HERE=Path(__file__).resolve().parent

def transaction(real_m,snapshot,fault=None,short=False):
    with tempfile.TemporaryDirectory() as tmp:
        base=Path(tmp);candidate=base/'candidate';candidate.mkdir();(candidate/'manifest.json').write_text('{}');(candidate/'fixed-table.bin').write_bytes(bytes(164736));(candidate/'table-payload.bin').write_bytes(b'X')
        m=copy.deepcopy(real_m);m['_manifest_sha256']=file_sha(candidate/'manifest.json');first=3726
        rows=m['rows'];disk={i:b'x'*(512*1024) for i in range(first,3744)};responses=[];state=dict(index=first,writes=0,expect=None,data=None)
        held=False;events=[]
        @contextlib.contextmanager
        def lock(_):
            nonlocal held
            assert not held;held=True
            try:yield
            finally:held=False
        def append(stream,event):events.append(event);host_append(stream,event)
        host_append=host.append_event
        class Device:
            def write(self,ep,data,timeout):
                assert held and ep==1;data=bytes(data)
                if state['expect']=='manifest':
                    assert len(data)==164736;state['expect']=None;responses.extend([status(0,259,0),b'OKAYfixed full catalog authenticated'])
                elif state['expect']=='chunk':
                    assert len(data)==512*1024;state['data']=data;state['expect']=None
                    responses.extend([status(0,state['index'],state['writes']),b'OKAYfull fixed chunk staged'])
                elif data==b'oem full manifest':state['expect']='manifest';responses.append(b'DATA00028380')
                elif data.startswith(b'oem full resume '):
                    state['index']=int(data.split()[-1],16);assert state['index']==first
                    responses.extend([status(0,first,0),b'OKAYfull resume fixed index accepted'])
                elif data==b'oem full stage':state['expect']='chunk';responses.append(b'DATA00080000')
                elif data==b'oem full commit':
                    index=state['index'];assert events[-1]['type']=='intent' and events[-1]['index']==index
                    assert hashlib.sha256(state['data']).hexdigest()==rows[index]['sha256'];disk[index]=state['data']
                    state['index']+=1;state['writes']+=1
                    responses.extend([status(0,state['index'],state['writes']+(fault=='receipt')),b'OKAYfull raw chunk written verified'])
                elif data==b'oem full pause':responses.extend([status(0,state['index'],state['writes']),b'OKAYfull boot batch closed ready'])
                else:raise AssertionError(data)
                return len(data)
            def read(self,ep,size,timeout):assert held;return responses.pop(0)
        device=Device()
        @contextlib.contextmanager
        def connect(_):assert held;yield device
        def raw(_,target,start,count):
            assert held;dev={'nflasha':0,'nflashaB0':1,'nflashaB1':2}[target]
            found=sorted((i for i in disk if rows[i]['dev']==dev and start<=rows[i]['start']<start+count),key=lambda i:rows[i]['start'])
            data=b''.join(disk[i] for i in found);assert len(data)==count*512
            return bytes([data[0]^1])+data[1:] if fault=='readback' else data
        ext=bytearray(512);ext[179]=8
        live=dict(cid_sha256='bad' if fault=='unit' else m['unit_sha256'],cache_enabled=False)
        def clock():return 121.0 if short and state['writes']>=3 else 0.0
        mappings=((host,'validate',lambda *a:(m,snapshot)),(host,'resume_history',lambda *a:first),
            (host,'device_lock',lock),(host,'default_state_dir',lambda:base/'state'),
            (serial,'Serial',lambda *a,**k:contextlib.nullcontext(object())),
            (serial.tools.list_ports,'comports',lambda:[SimpleNamespace(vid=0x2e8a,pid=0x000a,device='MOCK')]),
            (host,'Pico',lambda _:object()),(host,'boot_records',lambda p:p),(host,'transmit',lambda *a,**k:None),
            (usb.backend.libusb1,'get_backend',lambda **k:object()),(usb.core,'find',lambda **k:[object()]),
            (host,'connect',connect),(host,'query',lambda _,cmd:dict(okay=m['product'],info=[])),
            (host,'parse_full_info',lambda _:(live,bytes(ext))),(shared,'read_region',raw),(host.time,'monotonic',clock),(host,'append_event',append))
        with contextlib.ExitStack() as stack:
            for obj,name,value in mappings:stack.enter_context(patch.object(obj,name,value))
            with contextlib.redirect_stdout(io.StringIO()):
                if fault:rejected(lambda:host.run(base,candidate,True))
                else:host.run(base,candidate,True)
        d=next(base.glob('full-table-restore-session-*'));r=json.loads((d/'result.json').read_text(encoding='utf-8'));assert not held
        if fault:
            assert r['status']=='STOPPED_NO_AUTOMATIC_RETRY'
            if fault!='unit':rejected(lambda:host.inspect_batch(d,m,snapshot))
            assert state['writes']==(0 if fault=='unit' else (1 if fault=='receipt' else 2))
        else:
            expected=3 if short else 18
            assert r['status']==('TABLE_RESTORE_BATCH_VERIFIED' if short else 'TABLE_RESTORE_COMPLETE')
            assert r['storage_write_attempts']==expected and r['independently_double_read_rows']==expected and state['writes']==expected
            assert host.inspect_batch(d,m,snapshot)['next_index']==first+expected
            parsed=[json.loads(line) for line in (d/'write-journal.jsonl').read_text().splitlines()]
            assert [v['index'] for v in parsed[::2]]==list(range(first,first+expected))
            if short:assert len({rows[v['index']]['dev'] for v in parsed[::2]})==2
            else:assert len({rows[v['index']]['dev'] for v in parsed[::2]})==3

def main(preparation,candidate,lifetime):
    p,d,life=Path(preparation).resolve(),Path(candidate).resolve(),Path(lifetime).resolve();m,snapshot=validate_candidate(p,d,True);cases=[]
    for name,action in (('user_and_both_boot_areas',lambda:transaction(m,snapshot)),('time_budget_checkpoint',lambda:transaction(m,snapshot,short=True)),
        ('wrong_unit_zero_writes',lambda:transaction(m,snapshot,'unit')),('bad_receipt_no_replay',lambda:transaction(m,snapshot,'receipt')),('bad_double_read_no_replay',lambda:transaction(m,snapshot,'readback'))):
        action();cases.append(name)
    with tempfile.TemporaryDirectory() as tmp:
        base=Path(tmp);zero=base/'full-table-restore-session-zero';zero.mkdir();mock=dict(m,_manifest_sha256='a'*64)
        r=dict(status='STOPPED_NO_AUTOMATIC_RETRY',candidate_manifest_sha256='a'*64,first_index=259,next_index=259,
            storage_write_attempts=0,confirmed_storage_write_calls=0,independently_double_read_rows=0,verified_written_bytes=0,previous_session=None)
        (zero/'result.json').write_text(json.dumps(r))
        rejected(lambda:host.resume_history(base,mock,snapshot));assert host.resume_history(base,mock,snapshot,zero)==259;cases.append('explicit_zero_write_checkpoint_only')
        (zero/'write-journal.jsonl').write_text('{"type":"intent"}\n');rejected(lambda:host.resume_history(base,mock,snapshot,zero));cases.append('uncertain_intent_blocks_resume')
    assert (d/'table-payload.bin').read_bytes()==(p/'table-restore-independent-v2/table-payload.bin').read_bytes();cases.append('independent_rebuild')
    report=dict(status='TABLE_RESTORE_HOST_PASSED',case_count=len(cases),cases=cases,camera_access=False,physical_storage_writes=0,source_sha256=file_sha(Path(__file__)))
    save_json(d/'host-qualification.json',report)
    sources=[HERE/n for n in ('table_restore_session.py','test_table_restore_host.py','table_protocol.py','fixed_runner_guide.py','prefix259.py')]
    evidence=[d/'manifest.json',d/'native-qualification.json',d/'host-qualification.json',life/'result.json',life/'owner-confirmation.json',p/'table-lifetime-host-freeze.json']
    save_json(p/'table-restore-host-freeze.json',dict(candidate_manifest_sha256=file_sha(d/'manifest.json'),lifetime_session=life.name,
        source_bindings={str(f.relative_to(ROOT)):file_sha(f) for f in sources},evidence_bindings={str(f.relative_to(p)):file_sha(f) for f in evidence}))
    host.validate(p,d);print(json.dumps({k:report[k] for k in ('status','case_count')}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True);p.add_argument('--lifetime',type=Path,required=True)
    a=p.parse_args();main(a.preparation,a.candidate,a.lifetime)
