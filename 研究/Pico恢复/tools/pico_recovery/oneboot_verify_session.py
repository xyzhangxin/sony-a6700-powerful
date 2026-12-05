"""One continuous independent cold read of user+boot0+boot1, zero writes."""
import argparse,hashlib,json,os,shutil,sys,time
from datetime import datetime,timezone
from pathlib import Path
from prepare import ROOT,file_sha
from w1_session import durable_json,durable_bytes,device_lock,default_state_dir,LIBUSB,Pico,boot_records,connect,query,read_region
from full_backup_session import validate_snapshot,parse_full_info,jobs
from darwin_runtime_session import validate as validate_reader
from darwin_fixed_query import query_state
from oneboot_restore_session import same_state
from prebattery_gate import transmit
from prebattery_full_read import compare_chunk_files
from audit_oneboot_restore import inspect
from build_darwin_read import PRODUCT

SOURCE='full-three-backup-session-20261123T171120628896Z'

def collect(device,d,reference,ordered,r,sent,clock=time.monotonic):
    expected={(v['target'],v['start_sector'],v['sectors']):v for v in reference['chunks']}
    if len(ordered)!=len(expected) or set(ordered)!=set(expected):raise ValueError('Full read interval coverage differs')
    qualified=dict(counters=[0]*4,reloads=[10]*3);last_query=-100
    for index,(target,start,count) in enumerate(ordered,1):
        if clock()-sent>=840 or (d/'STOP').exists():raise TimeoutError('Continuous full read time/stop guard')
        if clock()-last_query>=4:
            state=query_state(device);same_state(state,qualified);r['MCU_reads'].append(state);last_query=clock()
        a=read_region(device,target,start,count);b=read_region(device,target,start,count)
        if a!=b or len(a)!=count*512:raise ValueError('Continuous full double read unstable')
        name=f'{target}-{start:08x}-{count:08x}.raw';digest=hashlib.sha256(a).hexdigest();durable_bytes(d/name,a)
        if file_sha(d/name)!=digest:raise ValueError('Stored continuous read changed')
        row=dict(target=target,start_sector=start,sectors=count,file=name,sha256=digest,double_read_match=True,stored_file_verified=True,source_match=digest==expected[(target,start,count)]['sha256'])
        r['chunks'].append(row);durable_json(d/f'chunk-{index:03d}.json',row)
        print(f'FULL_PROGRESS {index}/{len(ordered)} continuous full-read intervals; source_match={row["source_match"]}',flush=True)

def validate(preparation,writer):
    p=Path(preparation).resolve();f=json.loads((p/'oneboot-verify-host-freeze.json').read_text(encoding='utf-8'))
    for name,digest in f['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Continuous reader source changed')
    for name,digest in f['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Continuous reader evidence changed')
    proof=inspect(p,writer);m=validate_reader(p,p/'darwin-read-candidate')
    source=json.loads((p/SOURCE/'manifest.json').read_text(encoding='utf-8'));source=validate_snapshot(p/SOURCE,source['identity'])
    if source['identity']['cid_sha256']!=m['unit_sha256']:raise ValueError('Reference source unit differs')
    prep=json.loads((p/'oneboot-verify-owner-preparation.json').read_text(encoding='utf-8'))
    if not prep['prepared_cold_camera'] or datetime.fromisoformat(prep['utc'])<=datetime.fromisoformat(proof['finished_utc']):raise ValueError('Fresh verification cold preparation missing')
    return m,source

def run(preparation,writer):
    p=Path(preparation).resolve();m,reference=validate(p,writer);c=p/'darwin-read-candidate'
    if shutil.disk_usage(p).free<8*1024**3:raise ValueError('Insufficient verification space')
    d=p/('oneboot-full-verify-session-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));d.mkdir()
    r=dict(status='PREPARING',started_utc=datetime.now(timezone.utc).isoformat(),storage_data_writes=0,watchdog_control_writes=0,
        automatic_retries=0,cold_boots=1,chunks=[],MCU_reads=[],user_sectors=3817472,boot_partition_sectors=8192,
        reader_manifest_sha256=file_sha(c/'manifest.json'),reference_manifest_sha256=file_sha(p/SOURCE/'manifest.json'))
    print('PRIVATE_REPORT '+str(d),flush=True)
    try:
        with device_lock(default_state_dir()):
            import serial
            from serial.tools import list_ports
            ports=[v.device for v in list_ports.comports() if (v.vid,v.pid)==(0x2e8a,0x000a)]
            if len(ports)!=1:raise ValueError('Expected one fixed Pico')
            def pause(seconds):
                if (d/'STOP').exists():raise RuntimeError('Owner stopped continuous read')
                time.sleep(seconds)
            with serial.Serial(ports[0],115200,timeout=5,write_timeout=5,exclusive=True) as stream:
                transmit(Pico(stream),boot_records((c/'full-read.bin').read_bytes()),180,sleep=pause)
            sent=time.monotonic()
        print('WAITING_RAM_USB_ENUMERATION; remove breakout and connect second data cable once',flush=True)
        with device_lock(default_state_dir()):
            import usb.core,usb.backend.libusb1
            backend=usb.backend.libusb1.get_backend(find_library=lambda _:str(LIBUSB))
            while True:
                devices=list(usb.core.find(find_all=True,idVendor=0x18d1,idProduct=0x4ee0,backend=backend))
                if len(devices)==1:break
                if len(devices)>1 or time.monotonic()-sent>60 or (d/'STOP').exists():raise TimeoutError('Continuous reader handoff stopped')
                time.sleep(.2)
            with connect(LIBUSB) as device:
                if query(device,'getvar:product')['okay']!=PRODUCT:raise ValueError('Wrong continuous raw reader')
                live,ext=parse_full_info(query(device,'oem partition')['info'])
                if live['cid_sha256']!=m['unit_sha256'] or live['cache_enabled']:raise ValueError('Wrong continuous read unit/cache')
                r['identity']=live;durable_bytes(d/'EXT_CSD.bin',ext)
                collect(device,d,reference,jobs(),r,sent)
        print('COLD_READ_USB_RELEASED; OFF and disconnect now; offline comparison continues',flush=True)
        r['USB_released']=True;r['USB_released_utc']=datetime.now(timezone.utc).isoformat()
        merged=d/'nflasha-full-00000000-003a4000.raw'
        with merged.open('xb') as out:
            for row in sorted((v for v in r['chunks'] if v['target']=='nflasha'),key=lambda v:v['start_sector']):
                with (d/row['file']).open('rb') as source:shutil.copyfileobj(source,out,1024*1024)
            out.flush();os.fsync(out.fileno())
        if merged.stat().st_size!=1954545664:raise ValueError('Merged continuous full read size differs')
        r.update(status='FULL_PHYSICAL_BACKUP_COMPLETE',all_chunks_double_read=True,verified_raw_bytes=1962934272,
            user_and_both_boot_areas_complete=True,merged_user_area=dict(file=merged.name,bytes=merged.stat().st_size,sha256=file_sha(merged)),
            independent_all_byte_comparison_complete=False,finished_utc=datetime.now(timezone.utc).isoformat())
        durable_json(d/'manifest.json',r)
        comparison=compare_chunk_files(p/SOURCE,d,reference,r);proof=dict(r);proof.update(comparison,
            cold_acquisition_manifest_sha256=file_sha(d/'manifest.json'),independent_all_byte_comparison_complete=not comparison['changed_chunks'],
            status='FULL_COLD_COMPARE_DIFFERENCES_FOUND' if comparison['changed_chunks'] else 'FULL_COLD_COMPARE_COMPLETE')
        durable_json(d/'final-cold-comparison.json',proof)
        print(json.dumps(dict(status=proof['status'],compared_bytes=proof['compared_bytes'],changed_chunks=len(proof['changed_chunks']),cold_boots=1,storage_data_writes=0)),flush=True)
        if proof['changed_chunks']:raise ValueError('Independent continuous cold read differs; all data retained')
    except BaseException as exc:
        failure=dict(status='CONTINUOUS_READ_STOPPED_NO_AUTOMATIC_RETRY',error=str(exc),storage_data_writes=0,finished_utc=datetime.now(timezone.utc).isoformat())
        durable_json(d/'failure.json',failure)
        if not (d/'manifest.json').exists():r.update(failure);durable_json(d/'manifest.json',r)
        raise

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--preparation',type=Path,required=True);a.add_argument('--writer-session',type=Path,required=True);a.add_argument('--guide',action='store_true');a.add_argument('--execute',action='store_true');a.add_argument('--prepared-cold-camera',action='store_true');v=a.parse_args()
    if v.guide:
        validate(v.preparation,v.writer_session)
        from prebattery_full_read_guide import run as guide
        command=[sys.executable,'-X','utf8','-u','-B',str(Path(__file__)),'--preparation',str(v.preparation.resolve()),'--writer-session',str(v.writer_session.resolve()),'--execute','--prepared-cold-camera']
        guide(v.preparation,'单次全量冷读核验（1872 MiB）',command,True)
    elif v.execute:
        if not v.prepared_cold_camera:a.error('Fresh cold preparation required')
        run(v.preparation,v.writer_session)
    else:validate(v.preparation,v.writer_session);print(json.dumps(dict(status='CONTINUOUS_VERIFY_PLAN_VALIDATED',camera_access=False)))
