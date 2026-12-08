"""180-second read-only catalog and USB lifetime qualification."""
import argparse,json,sys,time
from pathlib import Path
from datetime import datetime,timezone
from prepare import ROOT,file_sha
from table_protocol import validate_candidate,manifest_fixed,stats
from full_backup_session import parse_full_info
from full_restore_session import compare_group,source_data
from w1_session import durable_json,device_lock,default_state_dir,LIBUSB,Pico,transmit,boot_records,connect,query,read_region
HERE=Path(__file__).resolve().parent
def validate(preparation,candidate):
    p=Path(preparation).resolve();m,snapshot=validate_candidate(p,candidate,False)
    f=json.loads((p/'table-lifetime-host-freeze.json').read_text(encoding='utf-8'))
    for name,digest in f['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Lifetime source changed')
    for name,digest in f['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Lifetime evidence changed')
    return m,snapshot
def run(preparation,candidate):
    p,candidate=Path(preparation).resolve(),Path(candidate).resolve();m,snapshot=validate(p,candidate)
    d=p/('full-table-lifetime-session-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));d.mkdir()
    r=dict(status='PREPARING',storage_data_writes=0,automatic_retries=0,groups=[],samples=[],prefix_rows=259,
        candidate_manifest_sha256=file_sha(candidate/'manifest.json'),snapshot_manifest_sha256=m['snapshot_manifest_sha256'],
        prefix_audit_sha256=file_sha(p/'full-prefix259-audit.json'),started_utc=datetime.now(timezone.utc).isoformat())
    print('PRIVATE_REPORT '+str(d),flush=True)
    try:
        with device_lock(default_state_dir()):
            import serial
            from serial.tools import list_ports
            ports=[v.device for v in list_ports.comports() if (v.vid,v.pid)==(0x2e8a,0x000a)]
            if len(ports)!=1:raise ValueError('Expected one fixed Pico')
            def pause(seconds):
                if (d/'STOP').exists():raise RuntimeError('Owner stopped before lifetime probe')
                time.sleep(seconds)
            with serial.Serial(ports[0],115200,timeout=5,write_timeout=5,exclusive=True) as stream:
                transmit(Pico(stream),boot_records((candidate/'table-payload.bin').read_bytes()),180,sleep=pause)
            sent=time.monotonic()
        print('WAITING_RAM_USB_ENUMERATION; swap now, preserving battery and ON',flush=True)
        with device_lock(default_state_dir()):
            import usb.core,usb.backend.libusb1
            backend=usb.backend.libusb1.get_backend(find_library=lambda _:str(LIBUSB))
            while True:
                found=list(usb.core.find(find_all=True,idVendor=0x18d1,idProduct=0x4ee0,backend=backend))
                if len(found)==1:break
                if len(found)>1 or time.monotonic()-sent>60 or (d/'STOP').exists():raise TimeoutError('Lifetime handoff stopped')
                time.sleep(.2)
            with connect(LIBUSB) as device:
                if query(device,'getvar:product')['okay']!=m['product']:raise ValueError('Wrong read-only catalog program')
                live,ext=parse_full_info(query(device,'oem partition')['info'])
                if live['cid_sha256']!=m['unit_sha256'] or live['cache_enabled']:raise ValueError('Wrong lifetime unit')
                r['unit_sha256']=live['cid_sha256'];r['manifest_receipt']=manifest_fixed(device,(candidate/'fixed-table.bin').read_bytes())
                for i in range(0,259,32):
                    if (d/'STOP').exists():raise RuntimeError('Owner stopped cold prefix')
                    g=compare_group(device,snapshot,m['rows'][i:min(i+32,259)]);r['groups'].append(g)
                    durable_json(d/f'prefix-{i:03d}.json',g);print(f'FULL_PROGRESS cold prefix {min(i+32,259)}/259',flush=True)
                prior=-1;sample=source_data(snapshot,m['rows'][259])
                while True:
                    if (d/'STOP').exists():raise RuntimeError('Owner stopped lifetime probe')
                    s=stats(device);elapsed=time.monotonic()-sent
                    if s['age_ms']<prior or abs(s['age_ms']/1000-elapsed)>8:raise ValueError('Native/host lifetime clocks differ')
                    prior=s['age_ms'];s['host_elapsed_seconds']=elapsed
                    first=read_region(device,'nflasha',m['rows'][259]['start'],1024)
                    second=read_region(device,'nflasha',m['rows'][259]['start'],1024)
                    if first!=sample or second!=sample:raise ValueError('Lifetime read sample differs')
                    r['samples'].append(s);print(f'FULL_PROGRESS readonly lifetime {s["age_ms"]/1000:.1f}/180 seconds; writes 0',flush=True)
                    if s['age_ms']>=180000:break
                    time.sleep(min(15,max(.1,180-s['age_ms']/1000)))
        r.update(status='TABLE_180_SECOND_LIFETIME_AND_PREFIX259_COLD_CHECK_PASSED',USB_released=True,
            independent_cold_check_complete=True,prefix_bytes=259*512*1024,qualified_native_age_ms=prior,
            proposed_host_start_limit_seconds=120,proposed_host_commit_limit_seconds=135,proposed_native_commit_limit_ms=150000)
        print(json.dumps({k:r[k] for k in ('status','storage_data_writes','qualified_native_age_ms')}),flush=True)
    except BaseException as exc:r.update(status='STOPPED_NO_AUTOMATIC_RETRY',error=str(exc));raise
    finally:r['finished_utc']=datetime.now(timezone.utc).isoformat();durable_json(d/'result.json',r)
def main(preparation,candidate,guide):
    if guide:
        validate(preparation,candidate)
        from fixed_runner_guide import run as guide_run
        cmd=[sys.executable,'-X','utf8','-u','-B',str(Path(__file__)),'--preparation',str(Path(preparation).resolve()),'--candidate',str(Path(candidate).resolve()),'--prepared-cold-camera']
        guide_run(preparation,'三分钟只读持续运行测试',cmd,True)
    else:run(preparation,candidate)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--guide',action='store_true');p.add_argument('--prepared-cold-camera',action='store_true');a=p.parse_args()
    if not a.guide and not a.prepared_cold_camera:p.error('Owner cold preparation required')
    main(a.preparation,a.candidate,a.guide)
