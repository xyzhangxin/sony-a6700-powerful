"""Shared read-only speed harness; only published transport and raw reads."""
import json,time
from pathlib import Path
from datetime import datetime,timezone
from full_backup_session import parse_full_info
from full_restore_session import compare_group
from w1_session import durable_json,device_lock,default_state_dir,LIBUSB,Pico,transmit,boot_records,connect,query
def execute(preparation,candidate,product,validate,prefix,benchmark):
    p,candidate=Path(preparation).resolve(),Path(candidate).resolve();validate(p,candidate)
    plan,snapshot,rows,audit=prefix(p)
    d=p/('full-aligned-check-session-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));d.mkdir()
    r=dict(status='PREPARING',storage_data_writes=0,automatic_retries=0,groups=[],prefix_rows=259,
        started_utc=datetime.now(timezone.utc).isoformat(),snapshot_manifest_sha256=plan['snapshot_manifest_sha256'],prefix_audit_sha256=__import__('prepare').file_sha(p/'full-prefix259-audit.json'))
    print('PRIVATE_REPORT '+str(d),flush=True)
    try:
        with device_lock(default_state_dir()):
            import serial
            from serial.tools import list_ports
            ports=[v.device for v in list_ports.comports() if (v.vid,v.pid)==(0x2e8a,0x000a)]
            if len(ports)!=1:raise ValueError('Expected one fixed Pico')
            def pause(seconds):
                if (d/'STOP').exists():raise RuntimeError('Owner stopped before probe')
                time.sleep(seconds)
            with serial.Serial(ports[0],115200,timeout=5,write_timeout=5,exclusive=True) as stream:
                transmit(Pico(stream),boot_records((candidate/'cache-probe.bin').read_bytes()),180,sleep=pause)
            sent=time.monotonic()
        print('WAITING_RAM_USB_ENUMERATION; swap now, preserving battery and ON',flush=True)
        with device_lock(default_state_dir()):
            import usb.core,usb.backend.libusb1
            backend=usb.backend.libusb1.get_backend(find_library=lambda _:str(LIBUSB))
            while True:
                found=list(usb.core.find(find_all=True,idVendor=0x18d1,idProduct=0x4ee0,backend=backend))
                if len(found)==1:break
                if len(found)>1 or time.monotonic()-sent>60 or (d/'STOP').exists():raise TimeoutError('Speed probe handoff stopped')
                time.sleep(.2)
            with connect(LIBUSB) as device:
                if query(device,'getvar:product')['okay']!=product:raise ValueError('Wrong fixed speed probe')
                live,ext=parse_full_info(query(device,'oem partition')['info'])
                if live['cid_sha256']!=plan['unit_sha256'] or live['cache_enabled']:raise ValueError('Wrong unit/cache')
                r['unit_sha256']=live['cid_sha256'];r['benchmark']=benchmark(device);durable_json(d/'timing.json',r['benchmark'])
                print('SPEED_TIMING '+json.dumps(r['benchmark']),flush=True)
                for i in range(0,259,32):
                    if time.monotonic()-sent>110 or (d/'STOP').exists():raise TimeoutError('Speed probe cold read stopped')
                    group=compare_group(device,snapshot,rows[i:min(i+32,259)]);r['groups'].append(group)
                    durable_json(d/f'prefix-{i:03d}.json',group);print(f'FULL_PROGRESS cold prefix {min(i+32,259)}/259',flush=True)
        r.update(status='ALIGNED_SPEED_AND_PREFIX259_COLD_CHECK_PASSED',independent_cold_check_complete=True,
            prefix_bytes=259*512*1024,USB_released=True,elapsed_seconds=round(time.monotonic()-sent,3))
        print(json.dumps({k:r[k] for k in ('status','storage_data_writes','elapsed_seconds')}),flush=True)
    except BaseException as exc:r.update(status='STOPPED_NO_AUTOMATIC_RETRY',error=str(exc));raise
    finally:r['finished_utc']=datetime.now(timezone.utc).isoformat();durable_json(d/'result.json',r)
