"""Sealed W2 marker/restore transactions; no arbitrary target or upload.

Default mode is offline validation. Real execution requires the owner-approved
pair, fresh cold preparation and the shared device lock for every access.
"""
import argparse,hashlib,json,re,sys,time
from datetime import datetime,timezone
from pathlib import Path
from prepare import ROOT,file_sha,save_json
from build_w2 import PRODUCTS,ROLES,checked_w1
from w1_session import durable_json,durable_bytes,LIBUSB,parse_info,device_lock,default_state_dir
from w1_session import Pico,transmit,boot_records,connect,query,read_region

def validate_w2(preparation,pair):
    preparation,pair=Path(preparation).resolve(),Path(pair).resolve()
    if pair.parent!=preparation:raise ValueError('W2 pair outside private preparation')
    plan,w1,identity,original,marker=checked_w1(preparation)
    p=json.loads((pair/'pair.json').read_text(encoding='utf-8'))
    if (p['schema']!='d6700/pico-recovery-W2-pair/1' or not p['prepared_original_restore_first']
        or p['write_target_lba']!=plan['entries'][0]['lba'] or p['write_bytes_per_phase']!=512
        or p['maximum_total_storage_writes']!=2 or p['ordinary_camera_boot_between_marker_and_restore']
        or p['w1_audit_sha256']!=file_sha(preparation/'w1-cold-independent-audit.json')
        or p['preparation_sha256']!=file_sha(preparation/'plan.json')):
        raise ValueError('W2 scope/baseline binding differs')
    q=json.loads((preparation/'w2-native-qualification-accepted/qualification.json').read_text(encoding='utf-8'))
    if (q['status']!='W2_NATIVE_PAIR_QUALIFICATION_PASSED' or q['camera_access']
        or q['physical_storage_write_commands']!=0 or q['case_count']!=44
        or q['pair_sha256']!=file_sha(pair/'pair.json') or not q['ELF_bytes_match_injectable_images']
        or q['source_sha256']!=file_sha(Path(__file__).with_name('test_w2.py'))):
        raise ValueError('W2 native qualification missing/changed')
    manifests={};payloads={}
    for phase in ('marker','restore'):
        directory=pair/phase;m=json.loads((directory/'manifest.json').read_text(encoding='utf-8'))
        if (file_sha(directory/'manifest.json')!=p['roles'][phase]['manifest_sha256']
            or q['role_manifests_sha256'][phase]!=file_sha(directory/'manifest.json')
            or m['product']!=PRODUCTS[phase] or m['phase']!=phase or m['native_stage']!=ROLES[phase]
            or m['write_target_lba']!=p['write_target_lba'] or m['maximum_write_bytes']!=512
            or m['maximum_storage_write_commands']!=1 or m['arbitrary_address_or_data_allowed']):
            raise ValueError('W2 role mismatch')
        for name,digest in m['source_bindings'].items():
            if file_sha(ROOT/name)!=digest:raise ValueError('W2 input source changed')
        for name,digest in m['generated_source_bindings'].items():
            if file_sha(directory/'source'/name)!=digest:raise ValueError('W2 generated source changed')
        if (file_sha(directory/'w2.bin')!=m['binary']['sha256']
            or m['binary']['sha256']!=p['roles'][phase]['binary_sha256']
            or (directory/'w2.bin').stat().st_size!=m['binary']['bytes']
            or file_sha(directory/'w2.elf')!=m['ELF']['sha256']
            or q['role_ELF_sha256'][phase]!=m['ELF']['sha256']):
            raise ValueError('W2 role binary or tested ELF changed')
        manifests[phase]=m;payloads[phase]=(directory/'w2.bin').read_bytes()
    return plan,p,identity,original,marker,manifests,payloads

def validate_execution_freeze(preparation,pair):
    preparation,pair=Path(preparation).resolve(),Path(pair).resolve()
    frozen=json.loads((preparation/'w2-host-freeze.json').read_text(encoding='utf-8'))
    if (frozen.get('status')!='W2_PAIR_READY_FOR_OWNER_REVIEW'
        or frozen.get('pair_sha256')!=file_sha(pair/'pair.json')
        or frozen.get('host_source_sha256')!=file_sha(Path(__file__))
        or frozen.get('guide_source_sha256')!=file_sha(Path(__file__).with_name('w2_guide.py'))):
        raise ValueError('W2 execution package changed after review')
    for name,digest in frozen['runtime_source_bindings'].items():
        source=(ROOT/name).resolve()
        if not source.is_relative_to(ROOT) or file_sha(source)!=digest:
            raise ValueError('W2 shared runtime source changed')
    for name,digest in frozen['qualification_bindings'].items():
        evidence=(preparation/name).resolve()
        if not evidence.is_relative_to(preparation) or file_sha(evidence)!=digest:
            raise ValueError('W2 qualification evidence changed')
    return frozen

def commit_fixed(device,phase):
    if phase not in ROLES:raise ValueError('Unknown W2 role')
    command=b'oem recovery commit'
    if device.write(1,command,timeout=5000)!=len(command):raise IOError('Incomplete W2 command; never resend')
    info=[]
    for _ in range(16):
        data=bytes(device.read(0x81,64,timeout=15000));tag,body=data[:4],data[4:]
        if tag==b'INFO':info.append(body.decode('ascii'));continue
        if tag==b'FAIL':raise RuntimeError('W2 stopped: '+body.decode(errors='replace'))
        if tag==b'OKAY':
            text=b'W2 marker written verified' if phase=='marker' else b'W2 original restored verified'
            if body!=text or len(info)!=1:raise ValueError('W2 completion receipt differs')
            if not re.fullmatch(r'W2STAT [0-9a-f]{8} [0-9a-f]{8} [0-9a-f]{8} [0-9a-f]{8}',info[0]):
                raise ValueError('Invalid W2 status receipt')
            fields=info[0].split()
            role,writes,mask,rc=map(lambda n:int(n,16),fields[1:])
            if role!=ROLES[phase] or mask!=1 or rc or writes not in ((1,) if phase=='marker' else (0,1)):
                raise ValueError('W2 write/verification counters differ')
            return dict(stage=role,storage_write_calls=writes,verified_mask=mask,status_code=rc)
        raise ValueError('Unexpected W2 response; never resend')
    raise ValueError('W2 reply budget exceeded; never resend')

def run(preparation,pair,phase,execute):
    preparation,pair=Path(preparation).resolve(),Path(pair).resolve()
    plan,p,identity,original,marker,manifests,payloads=validate_w2(preparation,pair)
    if not execute:
        print(json.dumps(dict(status='W2_LOCAL_PAIR_VALIDATED',camera_access=False,phase=phase,
            both_directions_verified=True,write_bytes_per_phase=512,maximum_total_storage_writes=2,
            product=PRODUCTS[phase],binary_sha256=manifests[phase]['binary']['sha256']),ensure_ascii=False));return
    auth=json.loads((preparation/'w2-owner-authorization.json').read_text(encoding='utf-8'))
    validate_execution_freeze(preparation,pair)
    if (auth.get('approved_stage')!='W2-marker-cold-restore' or auth.get('pair_sha256')!=file_sha(pair/'pair.json')
        or auth.get('approved_phases')!=['marker','restore']
        or auth.get('host_freeze_sha256')!=file_sha(preparation/'w2-host-freeze.json')):
        raise ValueError('Exact W2 pair not authorized or host changed')
    intent_path=preparation/f'w2-{phase}-commit-attempted.json'
    if intent_path.exists():raise ValueError('This W2 direction already has an intent; inspect evidence, never automatically resend')
    marker_intent=preparation/'w2-marker-commit-attempted.json'
    if phase=='restore':
        recorded=json.loads(marker_intent.read_text(encoding='utf-8'))
        if recorded['pair_sha256']!=file_sha(pair/'pair.json'):raise ValueError('Restore not bound to this marker attempt')
    directory=preparation/(f'w2-{phase}-session-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    directory.mkdir();r=dict(status='PREPARING',phase=phase,product=PRODUCTS[phase],
        storage_write_attempted=False,automatic_retries=0,started_utc=datetime.now(timezone.utc).isoformat(),
        pair_sha256=file_sha(pair/'pair.json'),candidate_binary_sha256=manifests[phase]['binary']['sha256'])
    print('PRIVATE_REPORT '+str(directory),flush=True)
    try:
        with device_lock(default_state_dir()):
            validate_w2(preparation,pair)
            validate_execution_freeze(preparation,pair)
            import serial
            from serial.tools import list_ports
            ports=[p.device for p in list_ports.comports() if (p.vid,p.pid)==(0x2e8a,0x000a)]
            if len(ports)!=1:raise ValueError('Expected one fixed Pico')
            def pause(seconds):
                if (directory/'STOP').exists():raise RuntimeError('Operator stopped before W2 storage commit')
                time.sleep(seconds)
            with serial.Serial(ports[0],115200,timeout=5,write_timeout=5,exclusive=True) as stream:
                transmit(Pico(stream),boot_records(payloads[phase]),180,sleep=pause)
            sent=time.monotonic();r['RAM_stream_finished_utc']=datetime.now(timezone.utc).isoformat()
        print('WAITING_RAM_USB_ENUMERATION; swap now, preserving battery and ON',flush=True)
        with device_lock(default_state_dir()):
            import usb.core,usb.backend.libusb1
            backend=usb.backend.libusb1.get_backend(find_library=lambda _:str(LIBUSB))
            if backend is None:raise RuntimeError('libusb unavailable')
            while True:
                devices=list(usb.core.find(find_all=True,idVendor=0x18d1,idProduct=0x4ee0,backend=backend))
                if len(devices)==1:break
                if len(devices)>1:raise ValueError('Multiple RAM interfaces')
                if time.monotonic()-sent>=60 or (directory/'STOP').exists():raise TimeoutError('W2 handoff exceeded prewrite budget')
                time.sleep(.2)
            with connect(LIBUSB) as device:
                if query(device,'getvar:product')['okay']!=PRODUCTS[phase]:raise ValueError('Wrong W2 RAM program; no commit')
                live=parse_info(query(device,'oem partition')['info'])
                if (live['cid_register_bytes']!=identity['cid_register_bytes'] or live['cache_enabled']
                    or live['user_capacity_sectors']!=identity['user_capacity_sectors']):
                    raise ValueError('Unit/capacity/cache differs; no commit')
                r['unit_sha256']=live['cid_sha256']
                for guard in plan['guards']:
                    data=read_region(device,'nflasha',guard['lba'],1)
                    if hashlib.sha256(data).hexdigest()!=guard['raw_sha256']:raise ValueError('W2 raw guard differs; no commit')
                for row in plan['entries'][1:]:
                    data=read_region(device,'nflasha',row['lba'],1)
                    if data!=original[row['index']*512:(row['index']+1)*512]:raise ValueError('Another CP target differs; no commit')
                lba=p['write_target_lba'];before=read_region(device,'nflasha',lba,1)
                if before!=read_region(device,'nflasha',lba,1):raise ValueError('W2 preimage double read differs; no commit')
                if phase=='marker' and before!=original[:512]:raise ValueError('Marker requires exact original preimage')
                r['cold_preimage_kind']='fixed_marker' if before==marker else ('original' if before==original[:512] else 'other_damaged')
                if phase=='restore':
                    r['cold_marker_observed']=before==marker
                    if before==marker:print('W2_COLD_MARKER_VERIFIED; proceeding to fixed original restore',flush=True)
                if time.monotonic()-sent>=75 or (directory/'STOP').exists():raise TimeoutError('W2 prewrite time/stop guard')
                replacement=marker if phase=='marker' else original[:512]
                durable_bytes(directory/'before-raw-sector.bin',before)
                durable_json(directory/'ready.json',dict(lba=lba,bytes=512,raw_before_sha256=hashlib.sha256(before).hexdigest(),
                    expected_after_sha256=hashlib.sha256(replacement).hexdigest(),unit_sha256=live['cid_sha256'],
                    cache_enabled=False,guard_count=len(plan['guards']),cold_preimage_kind=r['cold_preimage_kind']))
                durable_json(intent_path,dict(session=directory.name,phase=phase,utc=datetime.now(timezone.utc).isoformat(),
                    pair_sha256=file_sha(pair/'pair.json'),target_lba=lba,maximum_write_bytes=512,automatic_retries=0))
                r['storage_write_attempted']=True
                print('W2_COMMITTING_'+phase.upper()+'; preserve all power and connections',flush=True)
                r['native_receipt']=commit_fixed(device,phase)
                if r['native_receipt']['storage_write_calls']==0 and before!=replacement:
                    raise ValueError('W2 receipt claimed no write for a changed preimage')
                first=read_region(device,'nflasha',lba,1);second=read_region(device,'nflasha',lba,1)
                if first!=replacement or second!=replacement:raise ValueError('W2 independent post-write double reads differ')
                durable_bytes(directory/'after-raw-sector.bin',first)
                for guard in plan['guards']:
                    data=read_region(device,'nflasha',guard['lba'],1)
                    if hashlib.sha256(data).hexdigest()!=guard['raw_sha256']:raise ValueError('W2 post-write guard differs')
                for row in plan['entries'][1:]:
                    if read_region(device,'nflasha',row['lba'],1)!=original[row['index']*512:(row['index']+1)*512]:
                        raise ValueError('W2 changed another CP target')
                r.update(status='W2_MARKER_WRITTEN_AND_VERIFIED' if phase=='marker' else 'W2_ORIGINAL_RESTORED_AND_VERIFIED',
                    write_target_lba=lba,verified_bytes=512,independent_raw_double_read=True,
                    unchanged_guard_count=len(plan['guards']),other_eight_CP_sectors_unchanged=True)
        print(json.dumps({k:r[k] for k in ('status','phase','verified_bytes','independent_raw_double_read')},ensure_ascii=False),flush=True)
    except BaseException as exc:
        r.update(status='STOPPED_NO_AUTOMATIC_RETRY',error_type=type(exc).__name__,error=str(exc));raise
    finally:
        r['finished_utc']=datetime.now(timezone.utc).isoformat();durable_json(directory/'result.json',r)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--pair',type=Path,required=True)
    p.add_argument('--phase',choices=['marker','restore'],required=True);p.add_argument('--execute-approved-w2',action='store_true')
    p.add_argument('--prepared-cold-camera',action='store_true');a=p.parse_args()
    if a.execute_approved_w2 and not a.prepared_cold_camera:p.error('Fresh physical cold preparation is required')
    run(a.preparation,a.pair,a.phase,a.execute_approved_w2)
