"""Full user/boot raw snapshot or comparison using the published read protocol.

Default is offline. No storage data write operation is present in this file.
"""
import argparse,hashlib,json,shutil,sys,time
from datetime import datetime,timezone
from pathlib import Path
from prepare import ROOT,file_sha
from w1_session import durable_json,durable_bytes,device_lock,default_state_dir,LIBUSB
from w1_session import Pico,transmit,boot_records,connect,query,read_region,parse_info
from w2_session import validate_w2
from build_full_read import PRODUCT,USER_SECTORS,BOOT_SECTORS

def jobs():
    user=[('nflasha',i,min(0x8000,USER_SECTORS-i)) for i in range(0,USER_SECTORS,0x8000)]
    return [('nflashaB0',0,BOOT_SECTORS),('nflashaB1',0,BOOT_SECTORS)]+sorted(user,key=lambda row:(row[1]+row[2]<=0x379000,row[1]))

def parse_full_info(lines):
    identity=parse_info(lines);ext=bytearray(512);covered=set()
    for line in lines:
        if not line.startswith('FEXT '):continue
        words=line.split()
        if len(words)!=3:raise ValueError('Invalid EXT_CSD fragment')
        off=int(words[1],16);data=bytes.fromhex(words[2]);indexes=set(range(off,off+len(data)))
        if not data or not 0<=off<512 or off+len(data)>512 or covered&indexes:raise ValueError('Overlapping/out-of-range EXT_CSD')
        ext[off:off+len(data)]=data;covered.update(indexes)
    if len(covered)!=512:raise ValueError('Incomplete EXT_CSD image')
    if (int.from_bytes(ext[212:216],'little')!=identity['user_capacity_sectors']
        or ext[226]*128*1024!=identity['boot_partition_bytes'] or bool(ext[33])!=identity['cache_enabled']):
        raise ValueError('EXT_CSD geometry differs from identity report')
    return identity,bytes(ext)

def validate_reader(preparation,candidate):
    preparation,candidate=Path(preparation).resolve(),Path(candidate).resolve()
    if candidate.parent!=preparation:raise ValueError('Reader outside private preparation')
    identity=validate_w2(preparation,preparation/'w2-pair-candidate')[2]
    m=json.loads((candidate/'manifest.json').read_text(encoding='utf-8'))
    q=json.loads((preparation/'full-read-native-qualification.json').read_text(encoding='utf-8'))
    if (m['product']!=PRODUCT or m['storage_data_writes'] is not False or m['user_sectors']!=USER_SECTORS
        or m['boot_partition_sectors']!=BOOT_SECTORS or m['unit_sha256']!=identity['cid_sha256']
        or m['requires_valid_SDM2_table'] or m['RPMB_access'] or not m['raw_ciphertext_only']
        or m['reference_W2_audit_sha256']!=file_sha(preparation/'w2-cold-independent-audit.json')
        or m['Q1_manifest_sha256']!=file_sha(preparation/'probe-build/manifest.json')):
        raise ValueError('Full reader scope/baseline differs')
    if (q['status']!='FULL_READ_NATIVE_QUALIFICATION_PASSED' or q['camera_access']
        or q['physical_storage_writes'] or q['case_count']!=30 or not q['ELF_matches_injectable_bytes']
        or q['manifest_sha256']!=file_sha(candidate/'manifest.json')
        or q['source_sha256']!=file_sha(Path(__file__).with_name('test_full_read.py'))):
        raise ValueError('Full reader native qualification differs')
    for name,digest in m['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Full reader build source changed')
    for name,digest in m['generated_source_bindings'].items():
        if file_sha(candidate/'source'/name)!=digest:raise ValueError('Full reader generated source changed')
    payload=candidate/'full-read.bin'
    if (file_sha(payload)!=m['binary']['sha256'] or payload.stat().st_size!=m['binary']['bytes']
        or q['binary_sha256']!=m['binary']['sha256'] or q['ELF_sha256']!=file_sha(candidate/'full-read.elf')):
        raise ValueError('Full reader binary/ELF changed')
    return m,identity,payload.read_bytes()

def validate_host(preparation):
    p=Path(preparation);frozen=json.loads((p/'full-backup-host-freeze.json').read_text(encoding='utf-8'))
    if frozen['host_source_sha256']!=file_sha(Path(__file__)):raise ValueError('Full backup host changed')
    for name,digest in frozen['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Full backup shared source changed')
    for name,digest in frozen['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Full backup qualification changed')

def validate_snapshot(directory,identity):
    directory=Path(directory).resolve();m=json.loads((directory/'manifest.json').read_text(encoding='utf-8'))
    if (m['status']!='FULL_PHYSICAL_BACKUP_COMPLETE' or m['storage_data_writes']!=0
        or m['identity']['cid_sha256']!=identity['cid_sha256'] or not m['all_chunks_double_read']
        or m['user_sectors']!=USER_SECTORS or m['boot_partition_sectors']!=BOOT_SECTORS):
        raise ValueError('Incomplete or wrong-unit full snapshot')
    expected=set(jobs());seen=set()
    for row in m['chunks']:
        key=(row['target'],row['start_sector'],row['sectors']);path=(directory/row['file']).resolve()
        if (key not in expected or key in seen or path.parent!=directory or path.stat().st_size!=key[2]*512
            or file_sha(path)!=row['sha256']):raise ValueError('Full snapshot chunk differs')
        seen.add(key)
    if seen!=expected:raise ValueError('Incomplete physical range coverage')
    merged=directory/m['merged_user_area']['file']
    if merged.stat().st_size!=USER_SECTORS*512 or file_sha(merged)!=m['merged_user_area']['sha256']:
        raise ValueError('Merged full user image differs')
    return m

def run(preparation,candidate,arm,verify_from=None):
    preparation,candidate=Path(preparation).resolve(),Path(candidate).resolve()
    m,expected_identity,payload=validate_reader(preparation,candidate)
    ordered=jobs();total=sum(row[2]*512 for row in ordered)
    reference=validate_snapshot(verify_from,expected_identity) if verify_from else None
    if not arm:
        print(json.dumps(dict(status='FULL_READ_LOCAL_PLAN_VALIDATED',camera_access=False,storage_data_writes=0,
            raw_bytes=total,chunks=len(ordered),user_bytes=USER_SECTORS*512,boot_bytes_each=BOOT_SECTORS*512,
            compare_to_full_snapshot=reference is not None),ensure_ascii=False));return
    validate_host(preparation)
    if shutil.disk_usage(preparation).free<8*1024**3:raise ValueError('Insufficient snapshot disk space')
    directory=preparation/('full-'+('verify' if reference else 'backup')+'-session-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    directory.mkdir();r=dict(status='PREPARING',started_utc=datetime.now(timezone.utc).isoformat(),storage_data_writes=0,
        automatic_retries=0,chunks=[],user_sectors=USER_SECTORS,boot_partition_sectors=BOOT_SECTORS,
        all_chunks_double_read=False,reader_manifest_sha256=file_sha(candidate/'manifest.json'))
    print('PRIVATE_REPORT '+str(directory),flush=True)
    ref_rows={(row['target'],row['start_sector'],row['sectors']):row for row in reference['chunks']} if reference else {}
    try:
        with device_lock(default_state_dir()):
            validate_reader(preparation,candidate);validate_host(preparation)
            import serial
            from serial.tools import list_ports
            ports=[port.device for port in list_ports.comports() if (port.vid,port.pid)==(0x2e8a,0x000a)]
            if len(ports)!=1:raise ValueError('Expected one fixed Pico')
            def pause(seconds):
                if (directory/'STOP').exists():raise RuntimeError('Owner stopped full read')
                time.sleep(seconds)
            with serial.Serial(ports[0],115200,timeout=5,write_timeout=5,exclusive=True) as stream:
                transmit(Pico(stream),boot_records(payload),180,sleep=pause)
            sent=time.monotonic();r['RAM_stream_finished_utc']=datetime.now(timezone.utc).isoformat()
        print('WAITING_RAM_USB_ENUMERATION; swap now, preserving battery and ON',flush=True)
        with device_lock(default_state_dir()):
            import usb.core,usb.backend.libusb1
            backend=usb.backend.libusb1.get_backend(find_library=lambda _:str(LIBUSB))
            if backend is None:raise RuntimeError('libusb unavailable')
            while True:
                found=list(usb.core.find(find_all=True,idVendor=0x18d1,idProduct=0x4ee0,backend=backend))
                if len(found)==1:break
                if len(found)>1:raise ValueError('Multiple RAM USB devices')
                if time.monotonic()-sent>60 or (directory/'STOP').exists():raise TimeoutError('Full read handoff timeout')
                time.sleep(.2)
            with connect(LIBUSB) as device:
                if query(device,'getvar:product')['okay']!=PRODUCT:raise ValueError('Wrong full reader product')
                live,ext=parse_full_info(query(device,'oem partition')['info'])
                if (live['cid_sha256']!=expected_identity['cid_sha256'] or live['user_capacity_sectors']!=USER_SECTORS
                    or live['boot_partition_bytes']!=BOOT_SECTORS*512 or live['cache_enabled']):
                    raise ValueError('Full read live identity/geometry differs')
                r['identity']=live;r['EXT_CSD_sha256']=hashlib.sha256(ext).hexdigest()
                durable_bytes(directory/'EXT_CSD.bin',ext)
                for index,(target,start,count) in enumerate(ordered,1):
                    if time.monotonic()-sent>205 or (directory/'STOP').exists():raise TimeoutError('Full read conservative lifetime/stop guard')
                    first=read_region(device,target,start,count);second=read_region(device,target,start,count)
                    if len(first)!=count*512 or first!=second:raise ValueError('Full read double read differs')
                    digest=hashlib.sha256(first).hexdigest();key=(target,start,count)
                    if reference and digest!=ref_rows[key]['sha256']:raise ValueError('Full cold comparison differs at '+str(key))
                    name=f'{target}-{start:08x}-{count:08x}.raw';path=directory/name
                    durable_bytes(path,first)
                    if file_sha(path)!=digest:raise ValueError('Saved full snapshot bytes differ')
                    row=dict(target=target,start_sector=start,sectors=count,file=name,sha256=digest,double_read_match=True,stored_file_verified=True)
                    r['chunks'].append(row);durable_json(directory/f'chunk-{index:03d}.json',row)
                    print(f'FULL_PROGRESS {index}/{len(ordered)} {target} {start:08x} {count:08x}',flush=True)
        r['USB_released_utc']=datetime.now(timezone.utc).isoformat();r['all_chunks_double_read']=True
        merged=directory/'nflasha-full-00000000-003a4000.raw'
        with merged.open('xb') as out:
            for row in sorted((row for row in r['chunks'] if row['target']=='nflasha'),key=lambda row:row['start_sector']):
                with (directory/row['file']).open('rb') as src:shutil.copyfileobj(src,out,1024*1024)
            out.flush();__import__('os').fsync(out.fileno())
        if merged.stat().st_size!=USER_SECTORS*512:raise ValueError('Full merged image size differs')
        r['merged_user_area']=dict(file=merged.name,bytes=merged.stat().st_size,sha256=file_sha(merged))
        r.update(status='FULL_COLD_COMPARE_COMPLETE' if reference else 'FULL_PHYSICAL_BACKUP_COMPLETE',verified_raw_bytes=total,
            user_and_both_boot_areas_complete=True,RPMB_included=False,restore_verified=False)
        if reference:r['reference_manifest_sha256']=file_sha(Path(verify_from)/'manifest.json')
        print(json.dumps({k:r[k] for k in ('status','verified_raw_bytes','storage_data_writes')},ensure_ascii=False),flush=True)
    except BaseException as exc:
        r.update(status='STOPPED_NO_AUTOMATIC_RETRY',error_type=type(exc).__name__,error=str(exc));raise
    finally:
        r['finished_utc']=datetime.now(timezone.utc).isoformat();durable_json(directory/'manifest.json',r)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--arm-full-read',action='store_true');p.add_argument('--prepared-cold-camera',action='store_true')
    p.add_argument('--verify-from',type=Path);a=p.parse_args()
    if a.arm_full_read and not a.prepared_cold_camera:p.error('Fresh owner cold preparation required')
    run(a.preparation,a.candidate,a.arm_full_read,a.verify_from)
