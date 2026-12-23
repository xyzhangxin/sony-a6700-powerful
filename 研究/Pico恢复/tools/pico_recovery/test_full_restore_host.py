"""Offline host transactions, fixed framing and durable no-retry evidence."""
import argparse,contextlib,copy,hashlib,io,json,tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import serial,serial.tools.list_ports,usb.core,usb.backend.libusb1
import full_restore_session as host
from prepare import file_sha,save_json

def rejected(fn):
    try:fn()
    except (ValueError,RuntimeError,OSError,TimeoutError):return
    raise AssertionError('Bad transaction was accepted')

class Endpoint:
    def __init__(self,responses,short=False):self.responses=list(responses);self.commands=[];self.short=short
    def write(self,ep,data,timeout):self.commands.append(bytes(data));return len(data)-(1 if self.short else 0)
    def read(self,ep,size,timeout):
        value=self.responses.pop(0)
        if isinstance(value,BaseException):raise value
        return value

def status(batch,index,writes,rc=0):return f'INFOFULLSTAT {batch:08x} {index:08x} {writes:08x} {rc:08x}'.encode()

def main(preparation,plan,output):
    preparation,plan=Path(preparation).resolve(),Path(plan).resolve();cases=[]
    def case(name,fn):fn();cases.append(dict(name=name,result='passed'))
    def default():
        with (patch.object(serial,'Serial',side_effect=AssertionError('No serial')),
            patch.object(usb.core,'find',side_effect=AssertionError('No USB')),contextlib.redirect_stdout(io.StringIO()) as text):
            host.run(preparation,plan,False)
        assert json.loads(text.getvalue())['camera_access'] is False
    case('default_validates_full_plan_without_devices',default)
    p=json.loads((plan/'plan.json').read_text(encoding='utf-8'))
    for batch in p['batches']:
        def rebuild(batch=batch):
            assert (plan/batch['directory']/'full-write.bin').read_bytes()==(preparation/'full-restore-independent-rebuild'/batch['directory']/'full-write.bin').read_bytes()
        case('independent_rebuild_batch_'+str(batch['number']),rebuild)
    for label,action,replies in (
        ('resume',lambda d:host.resume_fixed(d,0,0),[status(0,0,0),b'OKAYfull resume fixed index accepted']),
        ('stage',lambda d:host.stage_fixed(d,0,0,0,bytes(512)),[b'DATA00000200',status(0,0,0),b'OKAYfull fixed chunk staged']),
        ('commit',lambda d:host.commit_fixed(d,0,1,1),[status(0,1,1),b'OKAYfull raw chunk written verified']),
        ('pause',lambda d:host.pause_fixed(d,0,1,1),[status(0,1,1),b'OKAYfull boot batch closed ready'])):
        def valid(action=action,replies=replies,label=label):
            d=Endpoint(replies);action(d);assert len(d.commands)==(2 if label=='stage' else 1)
        case('fixed_'+label+'_framing',valid)
    for label,replies in (
        ('wrong_index',[status(0,2,1),b'OKAYfull raw chunk written verified']),
        ('wrong_write_count',[status(0,1,2),b'OKAYfull raw chunk written verified']),
        ('wrong_batch',[status(1,1,1),b'OKAYfull raw chunk written verified']),
        ('error_status',[status(0,1,1,0xffffffff),b'OKAYfull raw chunk written verified']),
        ('malformed_numbers',[b'INFOFULLSTAT 0 1 1 0',b'OKAYfull raw chunk written verified']),
        ('missing_info',[b'OKAYfull raw chunk written verified']),
        ('extra_info',[status(0,1,1),status(0,1,1),b'OKAYfull raw chunk written verified']),
        ('wrong_okay',[status(0,1,1),b'OKAYother']),('fail',[b'FAILstopped']),
        ('unexpected_data',[b'DATA00080000']),('timeout',[TimeoutError('mock')])):
        def invalid(replies=replies):
            d=Endpoint(replies);rejected(lambda:host.commit_fixed(d,0,1,1));assert len(d.commands)==1
        case('reject_'+label+'_without_resend',invalid)
    def short():
        d=Endpoint([],True);rejected(lambda:host.commit_fixed(d,0,1,1));assert len(d.commands)==1
    case('short_commit_send_not_retried',short)
    def bad_stage():
        d=Endpoint([b'DATA00080000']);rejected(lambda:host.stage_fixed(d,0,0,0,bytes(512)));assert d.commands==[b'oem full stage']
    case('staging_length_mismatch_prevents_bulk_data',bad_stage)

    def transaction(fault=None,short_boots=False):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);snapshot=base/'snapshot';snapshot.mkdir();candidate=base/'plan';candidate.mkdir()
            (candidate/'plan.json').write_text('{}');unit='a'*64
            contents={0:b''.join(bytes([i+1])*512 for i in range(4)),2:b'B'*512,1:b'A'*512}
            files={dev:snapshot/f'dev{dev}.bin' for dev in contents}
            for dev,data in contents.items():files[dev].write_bytes(data)
            rows=[]
            for dev,starts in ((0,(3,2,1,0)),(2,(0,)),(1,(0,))):
                for start in starts:
                    data=contents[dev][start*512:(start+1)*512]
                    rows.append(dict(global_index=len(rows),dev=dev,start=start,sectors=1,file=files[dev].name,
                        file_offset=start*512,sha256=hashlib.sha256(data).hexdigest()))
            batches=[]
            for number,group in enumerate((rows[:4],rows[4:])):
                d=candidate/f'batch-{number}';d.mkdir();(d/'full-write.bin').write_bytes(bytes([number]))
                batches.append((d,dict(number=number,product=f'MOCK{number}',rows=group,boot_config_upper_bits=8)))
            policy=dict(unit_sha256=unit,total_raw_bytes=3072)
            disk={(row['dev'],row['start']):b'x'*512 for row in rows};state=dict(batch=0,index=0,writes=0,staged=False,expect_data=False)
            events=[];held=False;boot_count=0;acks=[];responses=[];data_commands=[]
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
                    assert held and ep==1;data=bytes(data);data_commands.append(data if len(data)<64 else b'<fixed chunk>')
                    group=batches[state['batch']][1]['rows']
                    if state['expect_data']:
                        state['data']=data;state['expect_data']=False;state['staged']=True
                        responses.extend([status(state['batch'],state['index'],state['writes']),b'OKAYfull fixed chunk staged'])
                    elif data.startswith(b'oem full resume '):
                        state['index']=int(data.split()[-1],16);state['writes']=0
                        responses.extend([status(state['batch'],state['index'],0),b'OKAYfull resume fixed index accepted'])
                    elif data==b'oem full stage':state['expect_data']=True;responses.append(b'DATA00000200')
                    elif data==b'oem full commit':
                        assert state['staged'];row=group[state['index']];assert hashlib.sha256(state['data']).hexdigest()==row['sha256']
                        disk[(row['dev'],row['start'])]=state['data'];state['index']+=1;state['writes']+=1;state['staged']=False
                        events.append(('commit',row['global_index']))
                        responses.extend([status(state['batch'],state['index'],state['writes']+(fault=='receipt')),b'OKAYfull raw chunk written verified'])
                    elif data==b'oem full pause':responses.extend([status(state['batch'],state['index'],state['writes']),b'OKAYfull boot batch closed ready'])
                    else:raise AssertionError('Unexpected command')
                    return len(data)
                def read(self,ep,size,timeout):assert held;return responses.pop(0)
            device=Device()
            @contextlib.contextmanager
            def connection(_):assert held;yield device
            def transmit(_,payload,*a,**k):
                nonlocal boot_count
                assert held;boot_count+=1;state.update(batch=payload[0],index=0,writes=0,staged=False,expect_data=False)
            def clock():return 61.0 if short_boots and state['writes'] else 0.0
            live=dict(cid_sha256=unit,cache_enabled=False,user_capacity_sectors=4,boot_partition_bytes=512)
            ext=bytearray(512);ext[179]=8
            if fault=='live_unit':live['cid_sha256']='b'*64
            def raw(_,target,start,count):
                assert held;dev={'nflasha':0,'nflashaB0':1,'nflashaB1':2}[target]
                data=b''.join(disk[(dev,n)] for n in range(start,start+count))
                return bytes([data[0]^1])+data[1:] if fault=='readback' else data
            mappings=((host,'FULL_ROW_COUNT',6),(host,'USER_SECTORS',4),(host,'BOOT_SECTORS',1),
                (host,'validate_plan',lambda *a,**k:(policy,snapshot,batches)),(host,'validate_execution',lambda *a:{}),
                (host,'validate_source_comparison',lambda *a:None),(host,'device_lock',lock),(host,'default_state_dir',lambda:base/'state'),
                (serial,'Serial',lambda *a,**k:contextlib.nullcontext(object())),
                (serial.tools.list_ports,'comports',lambda:[SimpleNamespace(vid=0x2e8a,pid=0x000a,device='MOCK')]),
                (host,'Pico',lambda stream:object()),(host,'boot_records',lambda payload:payload),(host,'transmit',transmit),
                (usb.backend.libusb1,'get_backend',lambda **k:object()),(usb.core,'find',lambda **k:[object()]),
                (host,'connect',connection),(host,'query',lambda _,cmd:{'okay':batches[state['batch']][1]['product'],'info':[]}),
                (host,'parse_full_info',lambda info:(live,bytes(ext))),(host,'read_region',raw),(host.time,'monotonic',clock),
                (host.sys,'stdin',Input()))
            with contextlib.ExitStack() as stack:
                for obj,name,value in mappings:stack.enter_context(patch.object(obj,name,value))
                with contextlib.redirect_stdout(io.StringIO()):
                    if fault:rejected(lambda:host.run(base,candidate,True))
                    else:
                        host.run(base,candidate,True)
                        rejected(lambda:host.run(base,candidate,True))
            sessions=list(base.glob('full-restore-session-*'));assert len(sessions)==1 and not held
            r=json.loads((sessions[0]/'result.json').read_text(encoding='utf-8'));intents=list(base.glob('full-write-intent-*.json'))
            if fault:
                assert r['status']=='STOPPED_NO_AUTOMATIC_RETRY'
                assert len(intents)==(0 if fault=='live_unit' else (1 if fault=='receipt' else 4))
            else:
                assert r['status']=='FULL_RESTORE_BATCHES_COMPLETE' and len(intents)==6 and len(events)==6
                assert r['confirmed_storage_write_calls']==6 and r['independently_double_read_rows']==6 and r['verified_written_bytes']==3072
                assert all(disk[(row['dev'],row['start'])]==contents[row['dev']][row['start']*512:(row['start']+1)*512] for row in rows)
                assert boot_count==(6 if short_boots else 2) and len(acks)==boot_count-1
    case('mock_full_user_and_both_boot_areas_changed_data_restore',transaction)
    case('mock_budgeted_cold_resume_without_repeating_committed_rows',lambda:transaction(short_boots=True))
    for fault in ('live_unit','receipt','readback'):case('mock_stop_'+fault,lambda fault=fault:transaction(fault))
    report=dict(status='FULL_RESTORE_HOST_QUALIFICATION_PASSED',camera_access=False,physical_storage_writes=0,
        case_count=len(cases),cases=cases,source_sha256=file_sha(Path(__file__)),host_source_sha256=file_sha(Path(host.__file__)),
        plan_sha256=file_sha(plan/'plan.json'),native_qualification_sha256=file_sha(plan/'native-qualification.json'))
    save_json(output,report);print(json.dumps({k:report[k] for k in ('status','case_count','camera_access','physical_storage_writes')},ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--plan',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);a=p.parse_args();main(a.preparation,a.plan,a.output)
