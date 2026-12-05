"""Offline W2 host/receipt/closeout tests. All device endpoints are mocks."""
import argparse,ast,contextlib,copy,hashlib,io,json,tempfile
from datetime import datetime,timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import serial,serial.tools.list_ports,usb.core,usb.backend.libusb1
import w2_session as host
import w2_guide as guide
from audit_w2_cold import check_evidence
from prepare import file_sha,save_json

class Endpoint:
    def __init__(self,replies,short=False,commit=None):
        self.replies=list(replies);self.writes=[];self.short=short;self.commit=commit
    def write(self,endpoint,command,timeout):
        assert endpoint==1 and command==b'oem recovery commit'
        self.writes.append(command)
        if self.short:return len(command)-1
        if self.commit:self.commit()
        return len(command)
    def read(self,endpoint,size,timeout):
        assert endpoint==0x81 and size==64
        answer=self.replies.pop(0)
        if isinstance(answer,BaseException):raise answer
        return answer

def receipt(phase,writes=1):
    role=host.ROLES[phase]
    text=b'W2 marker written verified' if phase=='marker' else b'W2 original restored verified'
    return [f'INFOW2STAT {role:08x} {writes:08x} 00000001 00000000'.encode(),b'OKAY'+text]

def must_reject(action):
    try:action()
    except (ValueError,RuntimeError,OSError,TimeoutError,KeyError):return
    raise AssertionError('Invalid input was accepted')

def main(preparation,pair,output):
    preparation,pair=Path(preparation).resolve(),Path(pair).resolve()
    actual=host.validate_w2(preparation,pair)
    plan,p,identity,original,marker,manifests,payloads=actual
    cases=[]
    def case(name,action):
        action();cases.append(dict(name=name,result='passed'))
    for phase in ('marker','restore'):
        def rebuild_check(phase=phase):
            assert (pair/phase/'w2.bin').read_bytes()==(preparation/'w2-pair-independent-rebuild'/phase/'w2.bin').read_bytes()
        case('independent_rebuild_'+phase,rebuild_check)
        def local(phase=phase):
            with (patch.object(serial,'Serial',side_effect=AssertionError('No serial allowed')),
                patch.object(usb.core,'find',side_effect=AssertionError('No USB allowed'))):
                with contextlib.redirect_stdout(io.StringIO()) as text:host.run(preparation,pair,phase,False)
            assert json.loads(text.getvalue())['camera_access'] is False
        case('default_offline_'+phase,local)
    for phase,writes in (('marker',1),('restore',1),('restore',0)):
        def good(phase=phase,writes=writes):
            d=Endpoint(receipt(phase,writes));r=host.commit_fixed(d,phase)
            assert r['storage_write_calls']==writes and len(d.writes)==1
        case(f'valid_receipt_{phase}_{writes}',good)
    invalid=[
        ('wrong_role',b'INFOW2STAT 00000003 00000001 00000001 00000000'),
        ('zero_marker_writes',b'INFOW2STAT 00000002 00000000 00000001 00000000'),
        ('two_marker_writes',b'INFOW2STAT 00000002 00000002 00000001 00000000'),
        ('missing_verification',b'INFOW2STAT 00000002 00000001 00000000 00000000'),
        ('device_error',b'INFOW2STAT 00000002 00000001 00000001 ffffffff'),
        ('short_hex',b'INFOW2STAT 2 1 1 0'),
        ('signed_hex',b'INFOW2STAT +0000002 00000001 00000001 00000000'),
        ('invalid_hex',b'INFOW2STAT 0000000z 00000001 00000001 00000000'),
        ('missing_field',b'INFOW2STAT 00000002 00000001 00000001')]
    for name,first in invalid:
        def bad(first=first):
            d=Endpoint([first,receipt('marker')[1]])
            must_reject(lambda:host.commit_fixed(d,'marker'));assert len(d.writes)==1
        case('reject_'+name,bad)
    for name,replies,short in (
        ('missing_info',[receipt('marker')[1]],False),
        ('wrong_okay',[receipt('marker')[0],b'OKAYW2 original restored verified'],False),
        ('extra_info',[receipt('marker')[0],receipt('marker')[0],receipt('marker')[1]],False),
        ('data_reply',[b'DATA00000200'],False),('device_fail',[b'FAILstopped'],False),
        ('empty_reply',[b''],False),('timeout',[TimeoutError('mock timeout')],False),
        ('info_budget',[b'INFOextra']*16,False),('short_command',[],True)):
        def bad(replies=replies,short=short):
            d=Endpoint(replies,short);must_reject(lambda:host.commit_fixed(d,'marker'));assert len(d.writes)==1
        case('reject_'+name,bad)
    def unknown_phase():
        d=Endpoint([]);must_reject(lambda:host.commit_fixed(d,'other'));assert not d.writes
    case('reject_unknown_direction_before_send',unknown_phase)
    for target in (pair/'marker/w2.bin',pair/'restore/w2.bin',pair/'marker/w2.elf',pair/'restore/source/fastboot.c'):
        def changed(target=target):
            checked=host.file_sha
            with patch.object(host,'file_sha',side_effect=lambda path:'0'*64 if Path(path)==target else checked(path)):
                must_reject(lambda:host.validate_w2(preparation,pair))
        case('reject_changed_'+str(target.relative_to(pair)),changed)
    def exclusive():
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'intent.json';host.durable_json(path,dict(one=1))
            must_reject(lambda:host.durable_json(path,dict(two=2)))
            assert json.loads(path.read_text())=={'one':1}
    case('durable_intent_never_overwritten',exclusive)
    def guide_states():
        expected={'ARMED:test':'armed','检测到相机':'sending','WAITING_RAM_USB_ENUMERATION':'swap',
            'W2_COLD_MARKER_VERIFIED':'cold_marker','W2_COMMITTING_RESTORE':'writing',
            '{"status": "W2_MARKER_WRITTEN_AND_VERIFIED"}':'marker_done',
            '{"status": "W2_ORIGINAL_RESTORED_AND_VERIFIED"}':'restore_done','RECORD 71/71 ACK':None}
        for line,state in expected.items():assert guide.line_state(line)==state
        for name in ('w2_session.py','w2_guide.py','audit_w2_cold.py'):
            ast.parse(Path(__file__).with_name(name).read_text(encoding='utf-8'))
    case('guide_protocol_events_and_source_parse',guide_states)
    def freeze_bindings():
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);candidate=base/'pair';candidate.mkdir()
            (candidate/'pair.json').write_bytes((pair/'pair.json').read_bytes())
            evidence=base/'qualification.json';evidence.write_text('{}',encoding='utf-8')
            source=Path(host.__file__);relative=str(source.relative_to(host.ROOT))
            frozen=dict(status='W2_PAIR_READY_FOR_OWNER_REVIEW',pair_sha256=file_sha(candidate/'pair.json'),
                host_source_sha256=file_sha(source),guide_source_sha256=file_sha(Path(guide.__file__)),
                runtime_source_bindings={relative:file_sha(source)},qualification_bindings={'qualification.json':file_sha(evidence)})
            (base/'w2-host-freeze.json').write_text(json.dumps(frozen),encoding='utf-8')
            host.validate_execution_freeze(base,candidate)
            for field in ('host_source_sha256','guide_source_sha256','pair_sha256'):
                bad=copy.deepcopy(frozen);bad[field]='0'*64
                (base/'w2-host-freeze.json').write_text(json.dumps(bad),encoding='utf-8')
                must_reject(lambda:host.validate_execution_freeze(base,candidate))
            (base/'w2-host-freeze.json').write_text(json.dumps(frozen),encoding='utf-8')
            evidence.write_text('{"changed":true}',encoding='utf-8')
            must_reject(lambda:host.validate_execution_freeze(base,candidate))
    case('execution_freeze_rejects_source_pair_and_qualification_changes',freeze_bindings)
    def wrong_authorization():
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);candidate=base/'pair';candidate.mkdir()
            (candidate/'pair.json').write_bytes((pair/'pair.json').read_bytes())
            (base/'w2-host-freeze.json').write_text('{}',encoding='utf-8')
            host.durable_json(base/'w2-owner-authorization.json',dict(approved_stage='W1-identical-ciphertext'))
            with (patch.object(host,'validate_w2',lambda *a:actual),patch.object(host,'validate_execution_freeze',lambda *a:{}),
                patch.object(serial.tools.list_ports,'comports',side_effect=AssertionError('No enumeration allowed'))):
                must_reject(lambda:host.run(base,candidate,'marker',True))
            assert not list(base.glob('w2-*-session-*'))
    case('W1_authorization_does_not_release_W2_device_access',wrong_authorization)

    # Full host transactions use the actual run()/commit adapter. Serial, USB,
    # shared lock and disk are replaced only inside this temporary test fixture.
    def transaction(phase,fault=None):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);candidate=base/'pair';candidate.mkdir()
            (candidate/'pair.json').write_bytes((pair/'pair.json').read_bytes())
            (base/'w2-host-freeze.json').write_text('{}',encoding='utf-8')
            host.durable_json(base/'w2-owner-authorization.json',dict(approved_stage='W2-marker-cold-restore',
                pair_sha256=file_sha(candidate/'pair.json'),approved_phases=['marker','restore'],
                host_freeze_sha256=file_sha(base/'w2-host-freeze.json')))
            if phase=='restore':host.durable_json(base/'w2-marker-commit-attempted.json',dict(pair_sha256=file_sha(candidate/'pair.json')))
            synthetic=copy.deepcopy(plan);disk={}
            for row in synthetic['guards']:
                data=bytes([len(disk)])*512;disk[row['lba']]=data;row['raw_sha256']=hashlib.sha256(data).hexdigest()
            for row in plan['entries']:disk[row['lba']]=original[row['index']*512:(row['index']+1)*512]
            target=p['write_target_lba'];disk[target]=original[:512] if phase=='marker' else marker
            if fault=='guard':disk[synthetic['guards'][0]['lba']]=bytes(512)+b'x'
            if fault=='other_target':disk[plan['entries'][1]['lba']]=b'x'*512
            if fault=='marker_preimage':disk[target]=marker
            held=False;locks=0;reads=0
            @contextlib.contextmanager
            def lock(_):
                nonlocal held,locks
                assert not held;held=True;locks+=1
                try:yield
                finally:held=False
            def send():disk[target]=marker if phase=='marker' else original[:512]
            responses=receipt(phase)
            if fault=='receipt':responses[0]=b'INFOW2STAT 00000002 00000002 00000001 00000000'
            endpoint=Endpoint(responses,commit=send)
            @contextlib.contextmanager
            def connection(_):
                assert held;yield endpoint
            def query(_,command):
                assert held
                return {'okay':'wrong' if fault=='product' else host.PRODUCTS[phase]} if command=='getvar:product' else {'info':[]}
            live=copy.deepcopy(identity)
            if fault=='cache':live['cache_enabled']=True
            def read(_,target_name,lba,count):
                nonlocal reads
                assert held and target_name=='nflasha' and count==1
                if lba==target:
                    reads+=1
                    if fault=='double_read' and reads==2:return b'x'*512
                return disk[lba]
            fake_actual=(synthetic,p,identity,original,marker,manifests,payloads)
            with contextlib.ExitStack() as stack:
                for obj,name,value in ((host,'validate_w2',lambda *a:fake_actual),(host,'validate_execution_freeze',lambda *a:{}),
                    (host,'device_lock',lock),(host,'default_state_dir',lambda:base/'state'),
                    (serial,'Serial',lambda *a,**k:contextlib.nullcontext(object())),
                    (serial.tools.list_ports,'comports',lambda:[SimpleNamespace(vid=0x2e8a,pid=0x000a,device='MOCK')]),
                    (host,'Pico',lambda stream:object()),(host,'transmit',lambda *a,**k:None),
                    (usb.backend.libusb1,'get_backend',lambda **k:object()),(usb.core,'find',lambda **k:[object()]),
                    (host,'connect',connection),(host,'query',query),(host,'parse_info',lambda info:live),(host,'read_region',read)):
                    stack.enter_context(patch.object(obj,name,value))
                if fault=='deadline':
                    ticks=iter((0.0,76.0));stack.enter_context(patch.object(host.time,'monotonic',lambda:next(ticks)))
                with contextlib.redirect_stdout(io.StringIO()):
                    if fault:must_reject(lambda:host.run(base,candidate,phase,True))
                    else:host.run(base,candidate,phase,True)
            result_dirs=list(base.glob(f'w2-{phase}-session-*'));assert len(result_dirs)==1 and locks==2 and not held
            result=json.loads((result_dirs[0]/'result.json').read_text(encoding='utf-8'))
            if fault:
                assert result['status']=='STOPPED_NO_AUTOMATIC_RETRY'
                assert len(endpoint.writes)==(1 if fault=='receipt' else 0)
                assert (base/f'w2-{phase}-commit-attempted.json').exists()==(fault=='receipt')
            else:
                assert len(endpoint.writes)==1 and result['verified_bytes']==512 and result['unchanged_guard_count']==28
                assert disk[target]==(marker if phase=='marker' else original[:512])
                if phase=='restore':assert result['cold_marker_observed']
    for phase in ('marker','restore'):case('mock_complete_transaction_'+phase,lambda phase=phase:transaction(phase))
    for fault in ('guard','other_target','marker_preimage','product','cache','double_read','deadline','receipt'):
        case('mock_transaction_reject_'+fault,lambda fault=fault:transaction('marker',fault))

    # Synthetic closeout evidence must prove changed bytes survived one boot,
    # were restored by another, and stayed original in the final read-only boot.
    context=dict(pair=p,pair_sha256=file_sha(pair/'pair.json'),unit_sha256=identity['cid_sha256'],
        original=original,marker=marker,guide_source_sha256='a'*64,read_only_payload_sha256='b'*64)
    evidence={'guide':dict(status='W2_BOTH_CHILDREN_FINISHED',source_sha256='a'*64,events=[])}
    for phase,role,start,end,before,after in (('marker',2,1,2,original[:512],marker),('restore',3,4,5,marker,original[:512])):
        stamp=lambda n:f'2030-01-01T00:00:{n:02d}+00:00'
        result=dict(status='W2_MARKER_WRITTEN_AND_VERIFIED' if phase=='marker' else 'W2_ORIGINAL_RESTORED_AND_VERIFIED',
            phase=phase,storage_write_attempted=True,automatic_retries=0,pair_sha256=context['pair_sha256'],
            candidate_binary_sha256=p['roles'][phase]['binary_sha256'],unit_sha256=identity['cid_sha256'],verified_bytes=512,
            write_target_lba=p['write_target_lba'],independent_raw_double_read=True,unchanged_guard_count=28,
            other_eight_CP_sectors_unchanged=True,native_receipt=dict(stage=role,storage_write_calls=1,verified_mask=1,status_code=0),
            cold_marker_observed=phase=='restore',cold_preimage_kind='fixed_marker' if phase=='restore' else 'original',
            started_utc=stamp(start),finished_utc=stamp(end))
        evidence[phase]=dict(result=result,session=phase+'-mock',before=before,after=after,
            intent=dict(phase=phase,session=phase+'-mock',pair_sha256=context['pair_sha256'],target_lba=p['write_target_lba'],
                maximum_write_bytes=512,automatic_retries=0,utc=stamp(start)),
            ready=dict(lba=p['write_target_lba'],bytes=512,raw_before_sha256=hashlib.sha256(before).hexdigest(),
                expected_after_sha256=hashlib.sha256(after).hexdigest(),unit_sha256=identity['cid_sha256'],cache_enabled=False,guard_count=28))
        evidence['guide']['events'].extend([dict(phase=phase,event='operator_confirmed_cold_preparation_and_clicked_start',utc=stamp(start)),
            dict(phase=phase,exit_code=0,utc=stamp(end))])
    evidence['cold']=dict(result=dict(status='LIVE_READ_ONLY_QUALIFICATION_PASSED',storage_data_writes=0,
        live_targets_double_verified=9,live_raw_guards_verified=28,mismatched_raw_guard_or_target_lbas=[],payload_sha256='b'*64,
        private_live_identity=dict(cid_sha256=identity['cid_sha256']),started_utc=stamp(7)),raw=original,
        physical=dict(status='OWNER_CONFIRMED_PASSED',menu=True,photo_saved=True,playback=True,final_normal_shutdown=True,test_board_disconnected=True))
    def good_audit():assert check_evidence(context,evidence)['whole_device_restore_verified'] is False
    case('closeout_accepts_only_limited_changed_sector_claim',good_audit)
    for name,path,value in (
        ('no_cold_marker',('restore','result','cold_marker_observed'),False),
        ('no_restore_write',('restore','result','native_receipt','storage_write_calls'),0),
        ('restore_before_marker_finished',('restore','result','started_utc'),stamp(1)),
        ('changed_final_raw',('cold','raw'),b'x'*4608),
        ('wrong_final_identity',('cold','result','private_live_identity','cid_sha256'),'0'*64),
        ('wrong_probe',('cold','result','payload_sha256'),'0'*64),
        ('guard_count',('restore','result','unchanged_guard_count'),27),
        ('owner_photo_failed',('cold','physical','photo_saved'),False),
        ('wrong_saved_marker',('marker','after'),original[:512]),
        ('guide_unfinished',('guide','status'),'W2_GUIDE_CLOSED')):
        def bad_audit(path=path,value=value):
            damaged=copy.deepcopy(evidence);node=damaged
            for key in path[:-1]:node=node[key]
            node[path[-1]]=value;must_reject(lambda:check_evidence(context,damaged))
        case('closeout_reject_'+name,bad_audit)
    report=dict(status='W2_HOST_AND_CLOSEOUT_QUALIFICATION_PASSED',camera_access=False,physical_storage_writes=0,
        case_count=len(cases),cases=cases,host_source_sha256=file_sha(Path(host.__file__)),
        guide_source_sha256=file_sha(Path(guide.__file__)),audit_source_sha256=file_sha(Path(__file__).with_name('audit_w2_cold.py')),
        test_source_sha256=file_sha(Path(__file__)),pair_sha256=file_sha(pair/'pair.json'),automatic_retries=0,
        qualified_utc=datetime.now(timezone.utc).isoformat())
    save_json(output,report)
    print(json.dumps({k:report[k] for k in ('status','camera_access','physical_storage_writes','case_count')},ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--pair',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);a=p.parse_args();main(a.preparation,a.pair,a.output)
