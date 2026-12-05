"""Short independent Pico read cycles; no normal OS between snapshot batches.

The earlier 205-second single-session reader remains frozen as evidence. This
runner uses its qualified reader and core protocol, with 40 jobs/130 seconds per
boot and explicit owner cold-preparation acknowledgments between boots.
"""
import argparse,hashlib,json,os,shutil,sys,time
from datetime import datetime,timezone
from pathlib import Path
from prepare import ROOT,file_sha
from full_backup_session import (validate_reader,validate_host,jobs,parse_full_info,validate_snapshot,
    durable_json,durable_bytes,device_lock,default_state_dir,LIBUSB,Pico,transmit,boot_records,
    connect,query,read_region,PRODUCT,USER_SECTORS,BOOT_SECTORS)

JOBS_PER_BOOT=40
READ_START_LIMIT=130
MAX_BOOTS=3

def validate_cycle_host(preparation):
    validate_host(preparation);p=Path(preparation)
    frozen=json.loads((p/'full-three-host-freeze.json').read_text(encoding='utf-8'))
    if frozen['host_source_sha256']!=file_sha(Path(__file__)):raise ValueError('Cycle reader changed')
    for name,digest in frozen['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Cycle reader shared source changed')
    for name,digest in frozen['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Cycle reader qualification changed')

def run(preparation,candidate,arm,verify_from=None):
    preparation,candidate=Path(preparation).resolve(),Path(candidate).resolve()
    m,expected_identity,payload=validate_reader(preparation,candidate);ordered=jobs()
    reference=validate_snapshot(verify_from,expected_identity) if verify_from else None
    if not arm:
        print(json.dumps(dict(status='FULL_SHORT_CYCLE_LOCAL_PLAN_VALIDATED',camera_access=False,storage_data_writes=0,
            jobs=len(ordered),jobs_per_boot=JOBS_PER_BOOT,read_start_limit_seconds=READ_START_LIMIT,
            expected_minimum_cold_boots=(len(ordered)+JOBS_PER_BOOT-1)//JOBS_PER_BOOT,
            compare_to_snapshot=reference is not None),ensure_ascii=False));return
    validate_cycle_host(preparation)
    if shutil.disk_usage(preparation).free<8*1024**3:raise ValueError('Insufficient snapshot space')
    directory=preparation/('full-three-'+('verify' if reference else 'backup')+'-session-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    directory.mkdir();r=dict(status='PREPARING',started_utc=datetime.now(timezone.utc).isoformat(),storage_data_writes=0,
        automatic_retries=0,chunks=[],boots=[],user_sectors=USER_SECTORS,boot_partition_sectors=BOOT_SECTORS,
        all_chunks_double_read=False,owner_no_normal_boot_between_batches_required=True,
        reader_manifest_sha256=file_sha(candidate/'manifest.json'))
    print('PRIVATE_REPORT '+str(directory),flush=True)
    ref_rows={(row['target'],row['start_sector'],row['sectors']):row for row in reference['chunks']} if reference else {}
    try:
        while len(r['chunks'])<len(ordered):
            if len(r['boots'])>=MAX_BOOTS:raise RuntimeError('Three-boot backup limit reached; incomplete snapshot, no additional boot')
            if r['boots']:
                print('PREPARE_NEXT_PICO_BOOT; USB released; OFF, disconnect, remove battery; no normal OS',flush=True)
                if sys.stdin.readline().strip()!='PREPARED_NO_NORMAL_BOOT':raise RuntimeError('Owner did not confirm cold preparation without normal boot')
            if (directory/'STOP').exists():raise RuntimeError('Owner stopped before next read boot')
            boot=dict(index=len(r['boots'])+1,started_utc=datetime.now(timezone.utc).isoformat(),owner_confirmed_cold_preparation=True,jobs=0)
            r['boots'].append(boot)
            with device_lock(default_state_dir()):
                validate_reader(preparation,candidate);validate_cycle_host(preparation)
                import serial
                from serial.tools import list_ports
                ports=[port.device for port in list_ports.comports() if (port.vid,port.pid)==(0x2e8a,0x000a)]
                if len(ports)!=1:raise ValueError('Expected one fixed Pico')
                def pause(seconds):
                    if (directory/'STOP').exists():raise RuntimeError('Owner stopped before full read')
                    time.sleep(seconds)
                with serial.Serial(ports[0],115200,timeout=5,write_timeout=5,exclusive=True) as stream:
                    transmit(Pico(stream),boot_records(payload),180,sleep=pause)
                sent=time.monotonic();boot['RAM_stream_finished_utc']=datetime.now(timezone.utc).isoformat()
            print('WAITING_RAM_USB_ENUMERATION; swap now, preserving battery and ON',flush=True)
            with device_lock(default_state_dir()):
                import usb.core,usb.backend.libusb1
                backend=usb.backend.libusb1.get_backend(find_library=lambda _:str(LIBUSB))
                if backend is None:raise RuntimeError('libusb unavailable')
                while True:
                    found=list(usb.core.find(find_all=True,idVendor=0x18d1,idProduct=0x4ee0,backend=backend))
                    if len(found)==1:break
                    if len(found)>1:raise ValueError('Multiple RAM USB devices')
                    if time.monotonic()-sent>90 or (directory/'STOP').exists():raise TimeoutError('Short-cycle handoff timeout')
                    time.sleep(.2)
                with connect(LIBUSB) as device:
                    if query(device,'getvar:product')['okay']!=PRODUCT:raise ValueError('Wrong full-reader product')
                    live,ext=parse_full_info(query(device,'oem partition')['info'])
                    if (live['cid_sha256']!=expected_identity['cid_sha256'] or live['user_capacity_sectors']!=USER_SECTORS
                        or live['boot_partition_bytes']!=BOOT_SECTORS*512 or live['cache_enabled']):
                        raise ValueError('Fresh full-reader identity differs')
                    if 'identity' not in r:
                        r['identity']=live;r['EXT_CSD_sha256']=hashlib.sha256(ext).hexdigest();durable_bytes(directory/'EXT_CSD.bin',ext)
                    durable_bytes(directory/f'EXT_CSD-boot-{boot["index"]:02d}.bin',ext)
                    remaining=ordered[len(r['chunks']):len(r['chunks'])+JOBS_PER_BOOT]
                    for target,start,count in remaining:
                        if (directory/'STOP').exists():raise RuntimeError('Owner stopped short read cycle')
                        if time.monotonic()-sent>=READ_START_LIMIT:break
                        first=read_region(device,target,start,count);second=read_region(device,target,start,count)
                        if len(first)!=count*512 or first!=second:raise ValueError('Short-cycle double read differs')
                        digest=hashlib.sha256(first).hexdigest();key=(target,start,count)
                        if reference and digest!=ref_rows[key]['sha256']:raise ValueError('Full snapshot comparison differs at '+str(key))
                        name=f'{target}-{start:08x}-{count:08x}.raw';path=directory/name;durable_bytes(path,first)
                        if file_sha(path)!=digest:raise ValueError('Stored short-cycle bytes differ')
                        row=dict(target=target,start_sector=start,sectors=count,file=name,sha256=digest,
                            double_read_match=True,stored_file_verified=True,boot_index=boot['index'])
                        r['chunks'].append(row);boot['jobs']+=1;durable_json(directory/f'chunk-{len(r["chunks"]):03d}.json',row)
                        print(f'FULL_PROGRESS {len(r["chunks"])}/{len(ordered)} {target} {start:08x} {count:08x}',flush=True)
            boot.update(USB_released_utc=datetime.now(timezone.utc).isoformat(),elapsed_since_records_seconds=round(time.monotonic()-sent,3))
            if not boot['jobs']:raise RuntimeError('No progress before short-cycle time limit')
            durable_json(directory/f'boot-{boot["index"]:02d}.json',boot)
        merged=directory/'nflasha-full-00000000-003a4000.raw'
        with merged.open('xb') as out:
            for row in sorted((row for row in r['chunks'] if row['target']=='nflasha'),key=lambda row:row['start_sector']):
                with (directory/row['file']).open('rb') as src:shutil.copyfileobj(src,out,1024*1024)
            out.flush();os.fsync(out.fileno())
        if merged.stat().st_size!=USER_SECTORS*512:raise ValueError('Merged full user size differs')
        r['merged_user_area']=dict(file=merged.name,bytes=merged.stat().st_size,sha256=file_sha(merged))
        r.update(status='FULL_COLD_COMPARE_COMPLETE' if reference else 'FULL_PHYSICAL_BACKUP_COMPLETE',
            all_chunks_double_read=True,verified_raw_bytes=sum(row[2]*512 for row in ordered),
            user_and_both_boot_areas_complete=True,RPMB_included=False,restore_verified=False,
            independent_all_byte_comparison_complete=reference is not None)
        if reference:r['reference_manifest_sha256']=file_sha(Path(verify_from)/'manifest.json')
        print(json.dumps({k:r[k] for k in ('status','verified_raw_bytes','storage_data_writes')},ensure_ascii=False),flush=True)
    except BaseException as exc:
        r.update(status='STOPPED_NO_AUTOMATIC_RETRY',error_type=type(exc).__name__,error=str(exc));raise
    finally:
        r['finished_utc']=datetime.now(timezone.utc).isoformat();durable_json(directory/'manifest.json',r)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--arm-full-read',action='store_true');p.add_argument('--prepared-cold-camera',action='store_true');p.add_argument('--verify-from',type=Path)
    a=p.parse_args()
    if a.arm_full_read and not a.prepared_cold_camera:p.error('Fresh owner cold preparation required')
    run(a.preparation,a.candidate,a.arm_full_read,a.verify_from)
