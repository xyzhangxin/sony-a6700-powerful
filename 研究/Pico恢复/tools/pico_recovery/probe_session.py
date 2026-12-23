"""Explicit read-only qualification session using the published Pico/USB core.

Default plan mode has no device access. There is no storage-writing mode.
"""
from __future__ import annotations
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import sys
import time
from prepare import ROOT,REPO,file_sha,save_json
from build_probe import PRODUCT

sys.path[:0]=[str(REPO/'应用/src'),str(REPO/'源码')]
from a6700_unlock.operations import device_lock,default_state_dir
from 核心.Pico通信 import Pico
from 核心.注入入口 import transmit
from 核心.记录协议 import boot_records
from 核心.设备查询 import connect,query
from 核心.扇区备份 import read_region

LIBUSB=ROOT/'.analysis-venv/Lib/site-packages/libusb_package/libusb-1.0.dll'

def validate(preparation):
    preparation=Path(preparation).resolve()
    plan=json.loads((preparation/'plan.json').read_text(encoding='utf-8'))
    build=preparation/'probe-build'
    manifest=json.loads((build/'manifest.json').read_text(encoding='utf-8'))
    evidence=json.loads((preparation/'native-qualification-v2/qualification.json').read_text(encoding='utf-8'))
    if (manifest['product']!=PRODUCT or manifest['storage_data_writes'] is not False
            or not plan['write_release_blocked'] or plan['hardware_write_executed']):
        raise ValueError('This launcher accepts only the fixed read-only qualification candidate')
    if (evidence['status']!='OFFLINE_NATIVE_QUALIFICATION_PASSED' or evidence['camera_access']
            or evidence['hardware_write_calls']!=0 or evidence['case_count']!=29
            or evidence['probe_manifest_sha256']!=file_sha(build/'manifest.json')
            or evidence['probe_binary_sha256']!=manifest['binary']['sha256']
            or not evidence['ELF_loadable_bytes_match_binary']
            or evidence['tested_ELF_sha256']!=file_sha(build/'recovery-probe.elf')
            or evidence['test_source_sha256']!=file_sha(Path(__file__).with_name('test_native.py'))):
        raise ValueError('Offline native qualification evidence changed or is missing')
    if file_sha(preparation/'plan.json')!=manifest['preparation_plan_sha256']:
        raise ValueError('Private baseline plan changed after the build')
    for name,digest in manifest['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Candidate source changed: '+name)
    for name,digest in manifest['generated_source_bindings'].items():
        if file_sha(build/'source'/name)!=digest:raise ValueError('Generated source changed')
    payload=build/manifest['binary']['file']
    if payload.parent!=build or file_sha(payload)!=manifest['binary']['sha256'] or payload.stat().st_size!=manifest['binary']['bytes']:
        raise ValueError('Fixed qualification payload hash/length differs')
    for field in ('healthy_payload','challenge_payload'):
        item=plan[field];path=(preparation/item['file']).resolve()
        if path.parent!=preparation or file_sha(path)!=item['sha256'] or path.stat().st_size!=item['bytes']:
            raise ValueError('Private baseline material changed')
    return plan,manifest,payload.read_bytes()

def parse_info(info):
    values={}
    for line in info:
        words=line.split()
        if words and words[0] in ('RCID','REMMC','RCACHE'):
            if words[0] in values:raise ValueError('Duplicate live identity field')
            values[words[0]]=words[1:]
        if line.startswith('RPROBE-FAIL'):raise ValueError('Live eMMC identity reader failed')
    if set(values)!= {'RCID','REMMC','RCACHE'} or [len(values[k]) for k in ('RCID','REMMC','RCACHE')]!=[1,2,3]:
        raise ValueError('Missing live eMMC qualification fields')
    unit=bytes.fromhex(values['RCID'][0])
    if len(unit)!=16 or unit in (bytes(16),bytes([255])*16):raise ValueError('Empty live CID')
    capacity,boot_multi=map(lambda s:int(s,16),values['REMMC'])
    cache_ctrl,cache_kib,reliable_param=map(lambda s:int(s,16),values['RCACHE'])
    if capacity<0x379000 or cache_ctrl not in (0,1) or not 0<boot_multi<256:
        raise ValueError('Unsupported live capacity/cache state')
    if cache_ctrl and not cache_kib:raise ValueError('Cache enabled with zero declared size')
    return dict(cid_register_bytes=unit.hex(),cid_sha256=hashlib.sha256(unit).hexdigest(),
        user_capacity_sectors=capacity,user_capacity_bytes=capacity*512,
        boot_partition_bytes=boot_multi*128*1024,cache_enabled=bool(cache_ctrl),
        cache_size_kib=cache_kib,reliable_write_parameter=reliable_param)

def run(preparation,port,arm):
    plan,manifest,payload=validate(preparation)
    records=boot_records(payload)
    if not arm:
        print(json.dumps(dict(status='READ_ONLY_QUALIFICATION_READY',product=PRODUCT,
            payload_sha256=manifest['binary']['sha256'],records=len(records),
            CP_sectors=len(plan['entries']),guard_sectors=len(plan['guards']),
            camera_access=False,storage_write_mode_available=False),ensure_ascii=False));return
    if not LIBUSB.is_file():raise ValueError('Verified libusb path unavailable')
    directory=Path(preparation)/('probe-session-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    directory.mkdir();report=dict(status='PREPARING',storage_data_writes=0,automatic_retries=0,
        product=PRODUCT,payload_sha256=manifest['binary']['sha256'],started_utc=datetime.now(timezone.utc).isoformat())
    print('PRIVATE_REPORT '+str(directory),flush=True)
    try:
        with device_lock(default_state_dir()):
            validate(preparation)
            import serial
            from serial.tools import list_ports
            ports=[p.device for p in list_ports.comports() if (p.vid,p.pid)==(0x2e8a,0x000a)]
            if ports!=[port]:raise ValueError('Pico serial identity differs from the explicitly selected unique port')
            def wait(seconds):
                if (directory/'STOP').exists():raise RuntimeError('Operator stop; no automatic retransmission')
                time.sleep(seconds)
            with serial.Serial(port,115200,timeout=5,write_timeout=5,exclusive=True) as stream:
                transmit(Pico(stream),records,180,sleep=wait)
            report['pico_stream_finished_utc']=datetime.now(timezone.utc).isoformat()
            report['pico_closed_after_core_gpio_release']=True
        print('WAITING_RAM_USB_ENUMERATION; unplug the full test board, move Pico data cable to camera',flush=True)
        with device_lock(default_state_dir()):
            import usb.core
            import usb.backend.libusb1
            backend=usb.backend.libusb1.get_backend(find_library=lambda _:str(LIBUSB))
            if backend is None:raise RuntimeError('libusb unavailable')
            deadline=time.monotonic()+90
            while True:
                matches=list(usb.core.find(find_all=True,idVendor=0x18d1,idProduct=0x4ee0,backend=backend))
                if len(matches)==1:break
                if len(matches)>1:raise ValueError('More than one RAM USB interface')
                if time.monotonic()>deadline or (directory/'STOP').exists():raise TimeoutError('Read-only RAM USB wait stopped')
                time.sleep(0.2)
            with connect(LIBUSB) as device:
                product=query(device,'getvar:product')['okay']
                if product!=PRODUCT:raise ValueError('RAM product differs; no further query sent')
                table=query(device,'oem partition')
                live=parse_info(table['info']);report['private_live_identity']=live
                raw_baseline=(Path(preparation)/plan['healthy_payload']['file']).read_bytes()
                mismatches=[]
                for guard in plan['guards']:
                    actual=read_region(device,'nflasha',guard['lba'],1)
                    if hashlib.sha256(actual).hexdigest()!=guard['raw_sha256']:mismatches.append(guard['lba'])
                live_rows=[]
                for row in plan['entries']:
                    first=read_region(device,'nflasha',row['lba'],1)
                    second=read_region(device,'nflasha',row['lba'],1)
                    if first!=second:raise ValueError('Live CP sector double reads differ')
                    expected=raw_baseline[row['index']*512:(row['index']+1)*512]
                    if first!=expected:mismatches.append(row['lba'])
                    live_rows.append(first)
                with (directory/'live-nine-raw.bin').open('xb') as f:f.write(b''.join(live_rows))
                report['mismatched_raw_guard_or_target_lbas']=mismatches
                if mismatches:raise ValueError('Fresh layout/target bytes differ; write release remains blocked')
                report.update(status='LIVE_READ_ONLY_QUALIFICATION_PASSED',
                    live_targets_double_verified=9,live_raw_guards_verified=len(plan['guards']))
        print(json.dumps(dict(status=report['status'],user_capacity_bytes=live['user_capacity_bytes'],
            cache_enabled=live['cache_enabled'],CP_sectors=9,hardware_write_calls=0),ensure_ascii=False),flush=True)
    except BaseException as exc:
        report.update(status='STOPPED_NO_AUTOMATIC_RETRY',error_type=type(exc).__name__,error=str(exc));raise
    finally:
        report['finished_utc']=datetime.now(timezone.utc).isoformat()
        save_json(directory/'result.json',report)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--preparation',type=Path,required=True);p.add_argument('--port',default='COM6')
    p.add_argument('--arm-read-only-probe',action='store_true')
    p.add_argument('--prepared-cold-camera',action='store_true')
    a=p.parse_args()
    if a.arm_read_only_probe and not a.prepared_cold_camera:p.error('Fresh physical cold-start preparation is required')
    run(a.preparation,a.port,a.arm_read_only_probe)
