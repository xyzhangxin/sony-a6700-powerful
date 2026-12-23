"""Fixed, explicitly approved W1 transaction. Default mode is local plan only.

Reuses the published Pico transport, RAM-record framing, USB connect and raw
read path. The only additional protocol message is the literal W1 commit.
"""
from __future__ import annotations
import argparse
from datetime import datetime,timezone
import hashlib,json,os
from pathlib import Path
import sys,time
from prepare import ROOT,REPO,file_sha,save_json
from build_w1 import PRODUCT,checked_live
from probe_session import LIBUSB,parse_info

sys.path[:0]=[str(REPO/'应用/src'),str(REPO/'源码')]
from a6700_unlock.operations import device_lock,default_state_dir
from a6700_unlock.host_io import open_exclusive
from 核心.Pico通信 import Pico
from 核心.注入入口 import transmit
from 核心.记录协议 import boot_records
from 核心.设备查询 import connect,query
from 核心.扇区备份 import read_region

def durable_json(path,value):
    with os.fdopen(open_exclusive(path),'w',encoding='utf-8') as f:
        json.dump(value,f,ensure_ascii=False,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())

def durable_bytes(path,value):
    with os.fdopen(open_exclusive(path),'wb') as f:f.write(value);f.flush();os.fsync(f.fileno())

def validate_w1(preparation,candidate):
    preparation,candidate=Path(preparation).resolve(),Path(candidate).resolve()
    if candidate.parent!=preparation:raise ValueError('W1 candidate outside the private preparation directory')
    m=json.loads((candidate/'manifest.json').read_text(encoding='utf-8'))
    if (m['product']!=PRODUCT or m['stage']!='W1-identical-ciphertext'
        or m['maximum_storage_data_write_commands']!=1 or m['write_bytes']!=512
        or m['general_flash_or_download_available'] or m['challenge_write_available']):
        raise ValueError('Candidate is not the fixed identical-sector W1 stage')
    session=preparation/m['live_probe_directory']
    plan,probe,identity,baseline=checked_live(preparation,session)
    if (file_sha(preparation/'plan.json')!=m['preparation_sha256']
        or file_sha(session/'result.json')!=m['live_probe_sha256']
        or file_sha(session/'physical-acceptance.json')!=m['physical_acceptance_sha256']
        or m['write_target_lba']!=plan['entries'][0]['lba']
        or m['expected_before_and_after_sha256']!=plan['entries'][0]['raw_sha256']):
        raise ValueError('W1 baseline/live identity binding changed')
    for name,digest in m['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('W1 source changed')
    for name,digest in m['generated_source_bindings'].items():
        if file_sha(candidate/'source'/name)!=digest:raise ValueError('W1 generated source changed')
    binary=candidate/m['binary']['file'];elf=candidate/m['ELF']['file']
    if (binary.parent!=candidate or file_sha(binary)!=m['binary']['sha256']
        or binary.stat().st_size!=m['binary']['bytes'] or file_sha(elf)!=m['ELF']['sha256']):
        raise ValueError('W1 binary/ELF binding differs')
    qualified=json.loads((preparation/'w1-native-qualification/qualification.json').read_text(encoding='utf-8'))
    if (qualified['status']!='W1_NATIVE_INTEGRATION_PASSED' or qualified['case_count']!=21
        or qualified['camera_access'] or qualified['hardware_storage_write_commands']!=0
        or not qualified['ELF_matches_injectable_bytes']
        or qualified['binary_sha256']!=m['binary']['sha256']
        or qualified['tested_ELF_sha256']!=m['ELF']['sha256']
        or qualified['manifest_sha256']!=file_sha(candidate/'manifest.json')
        or qualified['source_sha256']!=file_sha(Path(__file__).with_name('test_w1.py'))):
        raise ValueError('W1 native qualification no longer matches')
    return plan,m,identity,baseline,binary.read_bytes()

def commit_fixed(device):
    """One command adapter; never accepts a caller-supplied command or data."""
    command=b'oem recovery commit'
    if device.write(0x01,command,timeout=5000)!=len(command):raise IOError('Incomplete W1 commit send; do not resend')
    info=[]
    for _ in range(16):
        response=bytes(device.read(0x81,64,timeout=15000))
        tag,body=response[:4],response[4:]
        if tag==b'INFO':info.append(body.decode('ascii'));continue
        if tag==b'FAIL':raise RuntimeError('W1 device stopped: '+body.decode(errors='replace'))
        if tag==b'OKAY':
            if (body!=b'W1 identical raw sector written and verified'
                or info!=['RWSTAT 00000001 00000001 00000000']):
                raise ValueError('Unexpected W1 write count/verification response; do not resend')
            return dict(storage_write_calls=1,verified_mask=1,status_code=0)
        raise ValueError('Unexpected W1 response type; do not resend')
    raise ValueError('Too many W1 responses; do not resend')

def run(preparation,candidate,execute):
    preparation,candidate=Path(preparation).resolve(),Path(candidate).resolve()
    plan,m,identity,baseline,payload=validate_w1(preparation,candidate)
    if not execute:
        print(json.dumps(dict(status='W1_LOCAL_PLAN_VALIDATED',camera_access=False,
            product=PRODUCT,binary_sha256=m['binary']['sha256'],write_target_lba=m['write_target_lba'],
            maximum_write_bytes=512,maximum_storage_write_commands=1,changed_content=False),ensure_ascii=False));return
    # Created only after the owner approves this exact reviewable stage.
    authorization=json.loads((preparation/'w1-owner-authorization.json').read_text(encoding='utf-8'))
    if (authorization.get('approved_stage')!='W1-identical-ciphertext'
        or authorization.get('candidate_manifest_sha256')!=file_sha(candidate/'manifest.json')
        or authorization.get('binary_sha256')!=m['binary']['sha256']):
        raise ValueError('The exact W1 stage has not been authorized')
    freeze=json.loads((preparation/'w1-host-freeze.json').read_text(encoding='utf-8'))
    if freeze['host_source_sha256']!=file_sha(Path(__file__)):raise ValueError('W1 host changed after freezing')
    if (preparation/'w1-commit-attempted.json').exists():
        raise ValueError('A W1 commit has already been attempted; inspect the saved result, never automatically resend')
    directory=preparation/('w1-session-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    directory.mkdir();r=dict(status='PREPARING',product=PRODUCT,storage_write_attempted=False,
        automatic_retries=0,started_utc=datetime.now(timezone.utc).isoformat(),candidate_binary_sha256=m['binary']['sha256'])
    print('PRIVATE_REPORT '+str(directory),flush=True)
    try:
        with device_lock(default_state_dir()):
            validate_w1(preparation,candidate)
            import serial
            from serial.tools import list_ports
            ports=[p.device for p in list_ports.comports() if (p.vid,p.pid)==(0x2e8a,0x000a)]
            if len(ports)!=1:raise ValueError('Expected one fixed Pico port')
            def pause(seconds):
                if (directory/'STOP').exists():raise RuntimeError('Operator stopped before any storage commit')
                time.sleep(seconds)
            with serial.Serial(ports[0],115200,timeout=5,write_timeout=5,exclusive=True) as stream:
                transmit(Pico(stream),boot_records(payload),180,sleep=pause)
            sent=time.monotonic()
            r['RAM_stream_finished_utc']=datetime.now(timezone.utc).isoformat()
        print('WAITING_RAM_USB_ENUMERATION; swap now, preserving battery and ON',flush=True)
        with device_lock(default_state_dir()):
            import usb.core,usb.backend.libusb1
            backend=usb.backend.libusb1.get_backend(find_library=lambda _:str(LIBUSB))
            if backend is None:raise RuntimeError('libusb unavailable')
            while True:
                devices=list(usb.core.find(find_all=True,idVendor=0x18d1,idProduct=0x4ee0,backend=backend))
                if len(devices)==1:break
                if len(devices)>1:raise ValueError('Multiple RAM interfaces')
                if time.monotonic()-sent>=60 or (directory/'STOP').exists():raise TimeoutError('W1 handoff exceeded the prewrite budget; no storage commit')
                time.sleep(.2)
            with connect(LIBUSB) as device:
                if query(device,'getvar:product')['okay']!=PRODUCT:raise ValueError('Wrong W1 RAM identity; no commit')
                live=parse_info(query(device,'oem partition')['info'])
                if (live['cid_register_bytes']!=identity['cid_register_bytes']
                    or live['user_capacity_sectors']!=identity['user_capacity_sectors'] or live['cache_enabled']):
                    raise ValueError('W1 live unit/capacity/cache state changed; no commit')
                for guard in plan['guards']:
                    data=read_region(device,'nflasha',guard['lba'],1)
                    if hashlib.sha256(data).hexdigest()!=guard['raw_sha256']:raise ValueError('W1 live raw guard changed; no commit')
                lba=m['write_target_lba'];before=read_region(device,'nflasha',lba,1)
                if before!=baseline[:512] or before!=read_region(device,'nflasha',lba,1):raise ValueError('W1 current target differs; no commit')
                if time.monotonic()-sent>=75 or (directory/'STOP').exists():raise TimeoutError('W1 prewrite time/stop guard; no commit')
                durable_bytes(directory/'before-raw-sector.bin',before)
                durable_json(directory/'ready.json',dict(lba=lba,bytes=512,raw_sha256=hashlib.sha256(before).hexdigest(),
                    unit_sha256=live['cid_sha256'],cache_enabled=False,guard_count=len(plan['guards'])))
                durable_json(preparation/'w1-commit-attempted.json',dict(session=directory.name,
                    utc=datetime.now(timezone.utc).isoformat(),candidate_manifest_sha256=file_sha(candidate/'manifest.json'),
                    write_target_lba=lba,maximum_write_bytes=512,automatic_retries=0))
                r['storage_write_attempted']=True
                print('W1_COMMITTING_ONE_IDENTICAL_SECTOR; preserve all power and connections',flush=True)
                r['native_receipt']=commit_fixed(device)
                first=read_region(device,'nflasha',lba,1);second=read_region(device,'nflasha',lba,1)
                if first!=before or second!=before:raise ValueError('W1 post-write independent raw double reads differ')
                durable_bytes(directory/'after-raw-sector.bin',first)
                for guard in plan['guards']:
                    data=read_region(device,'nflasha',guard['lba'],1)
                    if hashlib.sha256(data).hexdigest()!=guard['raw_sha256']:raise ValueError('W1 post-write raw guard differs')
                r.update(status='W1_WRITTEN_AND_DOUBLE_READ_VERIFIED',write_target_lba=lba,
                    written_bytes=512,native_receipt_verified=True,independent_raw_double_read=True,
                    unchanged_guard_count=len(plan['guards']),cold_persistence_verified=False)
        print(json.dumps({k:r[k] for k in ('status','written_bytes','independent_raw_double_read','cold_persistence_verified')},ensure_ascii=False),flush=True)
    except BaseException as exc:
        r.update(status='STOPPED_NO_AUTOMATIC_RETRY',error_type=type(exc).__name__,error=str(exc));raise
    finally:
        r['finished_utc']=datetime.now(timezone.utc).isoformat();durable_json(directory/'result.json',r)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--execute-approved-w1',action='store_true');p.add_argument('--prepared-cold-camera',action='store_true')
    a=p.parse_args()
    if a.execute_approved_w1 and not a.prepared_cold_camera:p.error('Fresh cold camera preparation is required')
    run(a.preparation,a.candidate,a.execute_approved_w1)
