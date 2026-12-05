"""Fresh, read-only verification of every completed row after a normal boot."""
import argparse,hashlib,json,sys,time
from pathlib import Path
from datetime import datetime,timezone
from prepare import ROOT,file_sha
from table_protocol import validate_candidate,manifest_fixed,stats
from table_restore_session import validate as validate_writer,resume_history
from full_backup_session import parse_full_info
from full_restore_session import source_data
from w1_session import durable_json,device_lock,default_state_dir,LIBUSB,Pico,transmit,boot_records,connect,query,read_region
HERE=Path(__file__).resolve().parent
def read_group(device,snapshot,rows):
    selected=sorted(rows,key=lambda r:r['start']);start=selected[0]['start'];count=len(rows)*1024;dev=selected[0]['dev']
    if len({r['dev'] for r in rows})!=1 or any(r['start']!=start+i*1024 for i,r in enumerate(selected)):raise ValueError('Noncontiguous completed group')
    target={0:'nflasha',1:'nflashaB0',2:'nflashaB1'}[dev]
    a=read_region(device,target,start,count);b=read_region(device,target,start,count)
    if a!=b or len(a)!=count*512:raise ValueError('Completed-prefix reads are unstable')
    changes=[]
    for row in selected:
        offset=(row['start']-start)*512;actual=hashlib.sha256(a[offset:offset+512*1024]).hexdigest()
        if actual!=row['sha256']:changes.append(dict(index=row['global_index'],expected=row['sha256'],actual=actual))
    return dict(dev=dev,start=start,sectors=count,row_indexes=[r['global_index'] for r in rows],sha256=hashlib.sha256(a).hexdigest(),independent_double_read=True,changes=changes)
def validate(preparation,candidate,checkpoint):
    p,candidate,checkpoint=Path(preparation).resolve(),Path(candidate).resolve(),Path(checkpoint).resolve()
    reader,_=validate_candidate(p,candidate,False);m,snapshot=validate_writer(p,p/'table-restore-qualified-v2');m['_manifest_sha256']=file_sha(p/'table-restore-qualified-v2/manifest.json')
    end=resume_history(p,m,snapshot,checkpoint)
    f=json.loads((p/'checkpoint-read-host-freeze.json').read_text(encoding='utf-8'))
    if end!=771 or checkpoint.parent!=p or f['checkpoint_result_sha256']!=file_sha(checkpoint/'result.json'):raise ValueError('Wrong frozen completed prefix')
    for name,digest in f['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Checkpoint reader source changed')
    for name,digest in f['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Checkpoint evidence changed')
    return reader,m,snapshot,end
def run(preparation,candidate,checkpoint):
    p,candidate=Path(preparation).resolve(),Path(candidate).resolve();reader,m,snapshot,end=validate(p,candidate,checkpoint)
    d=p/('full-checkpoint-read-session-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));d.mkdir()
    r=dict(status='PREPARING',storage_data_writes=0,automatic_retries=0,groups=[],changed_rows=[],prefix_rows=end,
        checkpoint_directory=Path(checkpoint).name,checkpoint_result_sha256=file_sha(Path(checkpoint)/'result.json'),
        snapshot_manifest_sha256=m['snapshot_manifest_sha256'],started_utc=datetime.now(timezone.utc).isoformat())
    print('PRIVATE_REPORT '+str(d),flush=True)
    try:
        with device_lock(default_state_dir()):
            import serial
            from serial.tools import list_ports
            ports=[v.device for v in list_ports.comports() if (v.vid,v.pid)==(0x2e8a,0x000a)]
            if len(ports)!=1:raise ValueError('Expected one fixed Pico')
            def pause(seconds):
                if (d/'STOP').exists():raise RuntimeError('Owner stopped prefix read')
                time.sleep(seconds)
            with serial.Serial(ports[0],115200,timeout=5,write_timeout=5,exclusive=True) as stream:
                transmit(Pico(stream),boot_records((candidate/'table-payload.bin').read_bytes()),180,sleep=pause)
            sent=time.monotonic()
        print('WAITING_RAM_USB_ENUMERATION; unplug breakout, attach second camera cable; keep Pico USB connected',flush=True)
        with device_lock(default_state_dir()):
            import usb.core,usb.backend.libusb1
            backend=usb.backend.libusb1.get_backend(find_library=lambda _:str(LIBUSB))
            while True:
                devices=list(usb.core.find(find_all=True,idVendor=0x18d1,idProduct=0x4ee0,backend=backend))
                if len(devices)==1:break
                if len(devices)>1 or time.monotonic()-sent>60 or (d/'STOP').exists():raise TimeoutError('Completed-prefix handoff stopped')
                time.sleep(.2)
            with connect(LIBUSB) as device:
                if query(device,'getvar:product')['okay']!=reader['product']:raise ValueError('Wrong completed-prefix reader')
                live,ext=parse_full_info(query(device,'oem partition')['info'])
                if live['cid_sha256']!=m['unit_sha256'] or live['cache_enabled']:raise ValueError('Wrong completed-prefix unit')
                r['unit_sha256']=live['cid_sha256'];manifest_fixed(device,(candidate/'fixed-table.bin').read_bytes())
                for i in range(0,end,32):
                    if time.monotonic()-sent>130 or (d/'STOP').exists():raise TimeoutError('Prefix read budget stopped')
                    group=read_group(device,snapshot,m['rows'][i:min(i+32,end)]);r['groups'].append(group);r['changed_rows'].extend(group['changes'])
                    durable_json(d/f'group-{i:04d}.json',group);print(f'FULL_PROGRESS completed prefix {min(i+32,end)}/{end}; changed {len(r["changed_rows"])}',flush=True)
                r['native_status']=stats(device)
        r.update(status='COMPLETED_PREFIX_COLD_CHECK_PASSED' if not r['changed_rows'] else 'COMPLETED_PREFIX_CHANGED_REPAIR_REQUIRED',
            USB_released=True,all_completed_rows_match_source=not r['changed_rows'],verified_prefix_bytes=end*512*1024)
        print(json.dumps({k:r[k] for k in ('status','prefix_rows','storage_data_writes')}),flush=True)
    except BaseException as exc:r.update(status='STOPPED_NO_AUTOMATIC_RETRY',error=str(exc));raise
    finally:r['finished_utc']=datetime.now(timezone.utc).isoformat();durable_json(d/'result.json',r)
def main(preparation,candidate,checkpoint,guide):
    if guide:
        validate(preparation,candidate,checkpoint)
        from dual_cable_guide import run as guide_run
        cmd=[sys.executable,'-X','utf8','-u','-B',str(Path(__file__)),'--preparation',str(Path(preparation).resolve()),'--candidate',str(Path(candidate).resolve()),'--checkpoint',str(Path(checkpoint).resolve()),'--prepared-cold-camera']
        guide_run(preparation,'已完成进度只读核对（双线）',cmd,True)
    else:run(preparation,candidate,checkpoint)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True);p.add_argument('--checkpoint',type=Path,required=True)
    p.add_argument('--guide',action='store_true');p.add_argument('--prepared-cold-camera',action='store_true');a=p.parse_args()
    if not a.guide and not a.prepared_cold_camera:p.error('Owner cold preparation required')
    main(a.preparation,a.candidate,a.checkpoint,a.guide)
