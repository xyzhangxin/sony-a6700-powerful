"""Mock the complete continuation, failure outcomes and no-replay boundary."""
import argparse,contextlib,hashlib,io,json,tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import serial,serial.tools.list_ports,usb.core,usb.backend.libusb1
import full_fast_session as host
import full_restore_session as shared
from test_full_restore_host import status,rejected,Endpoint
from prepare import ROOT,file_sha,save_json
HERE=Path(__file__).resolve().parent
S=512*1024

def transaction(fault=None,short=False):
    with tempfile.TemporaryDirectory() as tmp:
        base=Path(tmp);snapshot=base/'snapshot';snapshot.mkdir();plan=base/'plan';plan.mkdir();(plan/'plan.json').write_text('{}')
        rows=[];contents={0:b''.join(bytes([i+1])*S for i in range(4)),2:b'B'*S,1:b'A'*S}
        for dev,data in contents.items():(snapshot/f'dev{dev}.raw').write_bytes(data)
        for dev,starts in ((0,(3072,2048,1024,0)),(2,(0,)),(1,(0,))):
            for start in starts:
                data=contents[dev][start*512:start*512+S];rows.append(dict(global_index=len(rows),dev=dev,start=start,sectors=1024,
                    file=f'dev{dev}.raw',file_offset=start*512,sha256=hashlib.sha256(data).hexdigest()))
        batches=[]
        for n,group in enumerate((rows[:4],rows[4:])):
            d=plan/f'batch{n}';d.mkdir();(d/'full-write.bin').write_bytes(bytes([n]))
            batches.append((d,dict(number=n,product=f'MOCK{n}',rows=group,minimum_resume_index=2 if n==0 else 0,boot_config_upper_bits=8)))
        disk={(v['dev'],v['start']):contents[v['dev']][v['file_offset']:v['file_offset']+S] if v['global_index']<2 else b'x'*S for v in rows}
        state=dict(batch=0,index=0,writes=0,expect_data=False);responses=[];events=[];held=False;boots=0;acks=[]
        @contextlib.contextmanager
        def lock(_):
            nonlocal held
            assert not held;held=True
            try:yield
            finally:held=False
        class Input:
            def readline(self):assert not held;acks.append(1);return 'PREPARED_NO_NORMAL_BOOT\n'
        class Device:
            def write(self,ep,data,timeout):
                assert held and ep==1;data=bytes(data)
                if state['expect_data']:
                    state['data']=data;state['expect_data']=False
                    responses.extend([status(state['batch'],state['index'],state['writes']),b'OKAYfull fixed chunk staged'])
                elif data.startswith(b'oem full resume '):
                    state['index']=int(data.split()[-1],16);state['writes']=0
                    responses.extend([status(state['batch'],state['index'],0),b'OKAYfull resume fixed index accepted'])
                elif data==b'oem full stage':state['expect_data']=True;responses.append(b'DATA00080000')
                elif data==b'oem full commit':
                    row=batches[state['batch']][1]['rows'][state['index']];assert row['global_index']>=2
                    assert hashlib.sha256(state['data']).hexdigest()==row['sha256']
                    disk[(row['dev'],row['start'])]=state['data'];events.append(row['global_index']);state['index']+=1;state['writes']+=1
                    responses.extend([status(state['batch'],state['index'],state['writes']+(fault=='receipt')),b'OKAYfull raw chunk written verified'])
                elif data==b'oem full pause':responses.extend([status(state['batch'],state['index'],state['writes']),b'OKAYfull boot batch closed ready'])
                else:raise AssertionError(data)
                return len(data)
            def read(self,ep,size,timeout):assert held;return responses.pop(0)
        device=Device()
        @contextlib.contextmanager
        def connection(_):assert held;yield device
        def transmit(_,payload,*a,**k):
            nonlocal boots
            assert held;boots+=1;state.update(batch=payload[0],index=0,writes=0,expect_data=False)
        def clock():return 61.0 if short and state['writes'] else 0.0
        def raw(_,target,start,count):
            assert held;dev={'nflasha':0,'nflashaB0':1,'nflashaB1':2}[target]
            data=b''.join(disk[(dev,n)] for n in range(start,start+count,1024))
            return bytes([data[0]^1])+data[1:] if fault=='readback' else data
        live=dict(cid_sha256=('b' if fault=='live_unit' else 'a')*64,cache_enabled=False,user_capacity_sectors=4096,boot_partition_bytes=S)
        ext=bytearray(512);ext[179]=8
        mappings=((host,'TOTAL_ROWS',6),(host,'PREFIX_ROWS',2),(host,'USER_SECTORS',4096),(host,'BOOT_SECTORS',1024),
            (host,'validate_package',lambda *a,**k:(dict(total_raw_bytes=6*S,unit_sha256='a'*64),snapshot,batches,dict(cold_prefix_directory='mock'))),
            (host,'device_lock',lock),(host,'default_state_dir',lambda:base/'state'),(serial,'Serial',lambda *a,**k:contextlib.nullcontext(object())),
            (serial.tools.list_ports,'comports',lambda:[SimpleNamespace(vid=0x2e8a,pid=0x000a,device='MOCK')]),
            (host,'Pico',lambda _:object()),(host,'boot_records',lambda p:p),(host,'transmit',transmit),
            (usb.backend.libusb1,'get_backend',lambda **k:object()),(usb.core,'find',lambda **k:[object()]),
            (host,'connect',connection),(host,'query',lambda _,cmd:dict(okay=batches[state['batch']][1]['product'],info=[])),
            (host,'parse_full_info',lambda _:(live,bytes(ext))),(shared,'read_region',raw),(host.time,'monotonic',clock),(host.sys,'stdin',Input()))
        with contextlib.ExitStack() as stack:
            for obj,name,value in mappings:stack.enter_context(patch.object(obj,name,value))
            with contextlib.redirect_stdout(io.StringIO()):
                if fault:rejected(lambda:host.run(base,plan,True))
                else:host.run(base,plan,True);rejected(lambda:host.run(base,plan,True))
        sessions=list(base.glob('full-fast-restore-session-*'));assert len(sessions)==1 and not held
        r=json.loads((sessions[0]/'result.json').read_text(encoding='utf-8'));intents=list(base.glob('full-fast-intent-*.json'))
        assert all(json.loads(p.read_text())['global_index']>=2 for p in intents)
        if fault:
            assert r['status']=='STOPPED_NO_AUTOMATIC_RETRY'
            assert len(intents)==(0 if fault=='live_unit' else (1 if fault=='receipt' else 2))
        else:
            assert r['status']=='FULL_FAST_RESTORE_BATCHES_COMPLETE' and events==list(range(2,6))
            assert len(intents)==4 and r['confirmed_storage_write_calls']==4 and r['combined_verified_bytes']==6*S
            assert boots==(4 if short else 2) and len(acks)==boots-1
            for row in rows:assert disk[(row['dev'],row['start'])]==contents[row['dev']][row['file_offset']:row['file_offset']+S]

def main(preparation,plan,cold):
    p,plan,cold=Path(preparation).resolve(),Path(plan).resolve(),Path(cold).resolve();cases=[]
    host.validate_plan(p,plan);cases.append('real_plan_and_immutable_prefix_validated')
    proof=dict(cold_prefix_directory=cold.name,cold_prefix_result_sha256=file_sha(cold/'result.json'))
    policy=json.loads((plan/'plan.json').read_text(encoding='utf-8'));host.validate_benchmark(p,proof,policy);cases.append('real_hardware_timing_and_cold_prefix_gate')
    for batch in policy['batches']:
        assert (plan/batch['directory']/'full-write.bin').read_bytes()==(p/'full-fast-independent-rebuild'/batch['directory']/'full-write.bin').read_bytes()
        cases.append('independent_rebuild_'+str(batch['number']))
    for name,fn in (('changed_data_continuation',lambda:transaction()),('cold_resume_no_replay',lambda:transaction(short=True)),
        ('wrong_unit',lambda:transaction('live_unit')),('uncertain_receipt_no_retry',lambda:transaction('receipt')),('bad_double_read',lambda:transaction('readback'))):
        fn();cases.append(name)
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);session=root/'session';session.mkdir()
        for index in (0,98,3744):
            rejected(lambda index=index:host.write_intent(root,session,'a'*64,0,index,dict(global_index=index)))
            assert not list(root.glob('full-fast-intent-*'));cases.append('reject_intent_'+str(index))
        row=dict(global_index=99,dev=0,start=0,sectors=1024,sha256='a'*64)
        host.write_intent(root,session,'a'*64,0,99,row);rejected(lambda:host.write_intent(root,session,'a'*64,0,99,row));cases.append('durable_intent_exclusive_no_replay')
    report=dict(status='FULL_FAST_HOST_PASSED',case_count=len(cases),cases=cases,camera_access=False,physical_storage_writes=0,
        source_sha256=file_sha(Path(__file__)),host_source_sha256=file_sha(HERE/'full_fast_session.py'),plan_sha256=file_sha(plan/'plan.json'))
    save_json(plan/'host-qualification.json',report)
    sources=[HERE/name for name in ('full_fast_session.py','test_full_fast_host.py','prefix99.py','recovery_runtime_guide.py')]
    evidence=[plan/'plan.json',plan/'native-qualification.json',plan/'host-qualification.json',cold/'result.json',cold/'owner-confirmation.json',p/'hash-benchmark-host-freeze.json',p/'full-restore-host-freeze.json']
    freeze=dict(plan_sha256=file_sha(plan/'plan.json'),**proof,source_bindings={str(s.relative_to(ROOT)):file_sha(s) for s in sources},
        evidence_bindings={str(s.relative_to(p)):file_sha(s) for s in evidence})
    save_json(p/'full-fast-host-freeze.json',freeze);host.validate_package(p,plan)
    with patch.object(serial,'Serial',side_effect=AssertionError('No serial')),patch.object(usb.core,'find',side_effect=AssertionError('No USB')):host.run(p,plan,False)
    print(json.dumps({k:report[k] for k in ('status','case_count')}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--plan',type=Path,required=True);p.add_argument('--cold',type=Path,required=True)
    a=p.parse_args();main(a.preparation,a.plan,a.cold)
