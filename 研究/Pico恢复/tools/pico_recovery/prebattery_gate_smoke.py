"""Read-only real-camera acceptance for board-first, automatic power-edge activation."""
import argparse,json,sys,time
from pathlib import Path
from datetime import datetime,timezone
from prepare import ROOT,file_sha,sha
from table_protocol import validate_candidate
from table_restore_session import validate as validate_writer,inspect_batch,resume_history
from full_backup_session import parse_full_info
from full_restore_session import source_data
from w1_session import durable_json,device_lock,default_state_dir,LIBUSB,Pico,boot_records,connect,query,read_region
from prebattery_gate import transmit
HERE=Path(__file__).resolve().parent
def validate(preparation,candidate):
    p=Path(preparation).resolve();m,snapshot=validate_candidate(p,candidate,False)
    f=json.loads((p/'prebattery-gate-smoke-freeze.json').read_text(encoding='utf-8'))
    for name,digest in f['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Power gate source changed')
    for name,digest in f['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Power gate evidence changed')
    return m,snapshot
def run(preparation,candidate):
    p,candidate=Path(preparation).resolve(),Path(candidate).resolve();reader,snapshot=validate(p,candidate)
    m,_=validate_writer(p,p/'table-restore-qualified-v2');m['_manifest_sha256']=file_sha(p/'table-restore-qualified-v2/manifest.json')
    checkpoint=p/'full-table-restore-session-20261124T115246059570Z'
    assert resume_history(p,m,snapshot,checkpoint)==3371
    d=p/('full-prebattery-gate-smoke-session-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));d.mkdir();gates=[]
    r=dict(status='PREPARING',storage_data_writes=0,automatic_retries=0,samples=[],started_utc=datetime.now(timezone.utc).isoformat())
    print('PRIVATE_REPORT '+str(d),flush=True)
    try:
        with device_lock(default_state_dir()):
            import serial
            from serial.tools import list_ports
            ports=[v.device for v in list_ports.comports() if (v.vid,v.pid)==(0x2e8a,0x000a)]
            if len(ports)!=1:raise ValueError('Expected one fixed Pico')
            def pause(seconds):
                if (d/'STOP').exists():raise RuntimeError('Owner stopped gate smoke test')
                time.sleep(seconds)
            def factory(device,**kwargs):
                from prebattery_gate import BoardGate as PowerGate
                gate=PowerGate(device,**kwargs);gates.append(gate);return gate
            with serial.Serial(ports[0],115200,timeout=5,write_timeout=5,exclusive=True) as stream:
                transmit(Pico(stream),boot_records((candidate/'table-payload.bin').read_bytes()),180,sleep=pause,gate_factory=factory)
            sent=time.monotonic()
        print('WAITING_RAM_USB_ENUMERATION; remove breakout and connect second camera cable',flush=True)
        with device_lock(default_state_dir()):
            import usb.core,usb.backend.libusb1
            backend=usb.backend.libusb1.get_backend(find_library=lambda _:str(LIBUSB))
            while True:
                found=list(usb.core.find(find_all=True,idVendor=0x18d1,idProduct=0x4ee0,backend=backend))
                if len(found)==1:break
                if len(found)>1 or time.monotonic()-sent>60 or (d/'STOP').exists():raise TimeoutError('Gate smoke handoff stopped')
                time.sleep(.2)
            with connect(LIBUSB) as device:
                if query(device,'getvar:product')['okay']!=reader['product']:raise ValueError('Wrong read-only gate payload')
                live,ext=parse_full_info(query(device,'oem partition')['info'])
                if live['cid_sha256']!=m['unit_sha256'] or live['cache_enabled']:raise ValueError('Wrong unit/cache in gate smoke')
                r['unit_sha256']=live['cid_sha256']
                for index in (0,3370):
                    row=m['rows'][index];expected=source_data(snapshot,row)
                    a=read_region(device,'nflasha',row['start'],1024);b=read_region(device,'nflasha',row['start'],1024)
                    if a!=b:raise ValueError('Read-only samples unstable')
                    r['samples'].append(dict(index=index,expected_sha256=row['sha256'],actual_sha256=sha(a),double_read_match=True,source_match=a==expected));print(f'POWER_GATE_SMOKE sample {index}: stable double read; source_match={a==expected}',flush=True)
        if len(gates)!=1 or gates[0].confirmed_utc is None or not gates[0].low_ready:raise ValueError('Power confirmation was not recorded')
        r.update(status='PREBATTERY_GATE_READ_ONLY_CAMERA_PASSED',USB_released=True,board_confirmed_utc=gates[0].confirmed_utc,stable_low_utc=gates[0].low_ready_utc,
            records_sent=gates[0].records_sent,held_polls=gates[0].held_polls,elapsed_since_records_seconds=time.monotonic()-sent)
        print(json.dumps({k:r[k] for k in ('status','storage_data_writes','records_sent','held_polls')}),flush=True)
    except BaseException as exc:r.update(status='STOPPED_NO_AUTOMATIC_RETRY',error=str(exc));raise
    finally:r['finished_utc']=datetime.now(timezone.utc).isoformat();durable_json(d/'result.json',r)
def main(preparation,candidate,guide):
    if guide:
        validate(preparation,candidate)
        from prebattery_gate_guide import run as guide_run
        cmd=[sys.executable,'-X','utf8','-u','-B',str(Path(__file__)),'--preparation',str(Path(preparation).resolve()),'--candidate',str(Path(candidate).resolve()),'--prepared-cold-camera']
        guide_run(preparation,'装电池前确认只读测试',cmd,True)
    else:run(preparation,candidate)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True);p.add_argument('--guide',action='store_true');p.add_argument('--prepared-cold-camera',action='store_true');a=p.parse_args()
    if not a.guide and not a.prepared_cold_camera:p.error('Cold preparation required')
    main(a.preparation,a.candidate,a.guide)
