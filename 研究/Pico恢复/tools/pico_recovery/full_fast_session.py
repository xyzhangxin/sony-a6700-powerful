"""Sealed full restore continuation. Inherit, prove and skip the first 99 rows."""
import argparse,hashlib,json,sys,time
from datetime import datetime,timezone
from pathlib import Path
from prepare import ROOT,file_sha
from prefix99 import validate_prefix
from full_backup_session import parse_full_info,USER_SECTORS,BOOT_SECTORS
from full_restore_session import source_data,compare_group,resume_fixed,stage_fixed,commit_fixed,pause_fixed
from w1_session import durable_json,device_lock,default_state_dir,LIBUSB,Pico,transmit,boot_records,connect,query
HERE=Path(__file__).resolve().parent
TOTAL_ROWS=3744
PREFIX_ROWS=99

def validate_plan(preparation,plan,full_snapshot=True):
    p,plan=Path(preparation).resolve(),Path(plan).resolve()
    old,snapshot,rows,audit=validate_prefix(p,full_snapshot)
    if plan.parent!=p:raise ValueError('Fast plan outside preparation')
    m=json.loads((plan/'plan.json').read_text(encoding='utf-8'));q=json.loads((plan/'native-qualification.json').read_text(encoding='utf-8'))
    if (m['schema']!='d6700/fixed-full-fast-plan/1' or m['rows']!=TOTAL_ROWS or m['remaining_rows']!=TOTAL_ROWS-PREFIX_ROWS
        or m['inherited_prefix_rows']!=PREFIX_ROWS or m['inherited_prefix_bytes']!=PREFIX_ROWS*512*1024
        or m['old_plan_sha256']!=audit['plan_sha256'] or m['snapshot_manifest_sha256']!=old['snapshot_manifest_sha256']
        or m['unit_sha256']!=old['unit_sha256'] or m['total_raw_bytes']!=old['total_raw_bytes']
        or m['already_completed_rows_replayed'] or not m['hardware_SHA2_required'] or m['automatic_write_retries']
        or m['RPMB_access'] or m['eMMC_persistent_configuration_changes'] or m['arbitrary_address_or_data']
        or m['prefix_audit_sha256']!=file_sha(p/'full-slow-prefix-audit.json')):raise ValueError('Fast continuation scope differs')
    if (q['status']!='FULL_FAST_NATIVE_PASSED' or q['camera_access'] or q['physical_storage_writes']
        or q['source_sha256']!=file_sha(HERE/'test_full_fast_native.py') or q['plan_sha256']!=file_sha(plan/'plan.json')
        or q['inherited_test_sha256']!=file_sha(HERE/'test_full_restore_native.py')):raise ValueError('Native fast qualification differs')
    if len(m['batches'])!=len(old['batches']):raise ValueError('Batch coverage changed')
    batches=[]
    for record,prior in zip(m['batches'],old['batches']):
        n=record['number'];d=plan/record['directory'];b=json.loads((d/'manifest.json').read_text(encoding='utf-8'))
        original=json.loads((p/audit['plan_directory']/prior['directory']/'manifest.json').read_text(encoding='utf-8'))
        if (n!=prior['number'] or file_sha(d/'manifest.json')!=record['manifest_sha256']
            or q['manifest_sha256'][str(n)]!=record['manifest_sha256'] or b['rows']!=original['rows']
            or b['minimum_resume_index']!=(PREFIX_ROWS if n==0 else 0) or b['product']!=f'A6700-RAW-FULL-F{n:02d}'
            or b['table_sha256']!=original['table_sha256'] or not b['hardware_SHA2_required']
            or b['arbitrary_address_or_data'] or b['maximum_storage_write_calls_per_row']!=1
            or b['boot_config_upper_bits']!=original['boot_config_upper_bits']):raise ValueError('Fixed fast batch changed')
        if (file_sha(d/'full-write.bin')!=record['binary_sha256'] or record['binary_sha256']!=b['binary']['sha256']
            or file_sha(d/'full-write.elf')!=b['ELF']['sha256'] or q['ELF_sha256'][str(n)]!=b['ELF']['sha256']):
            raise ValueError('Fast tested image changed')
        for name,digest in b['source_bindings'].items():
            if file_sha(ROOT/name)!=digest:raise ValueError('Fast build source changed')
        for name,digest in b['generated_source_bindings'].items():
            if file_sha(d/'source'/name)!=digest:raise ValueError('Fast generated source changed')
        batches.append((d,b))
    return m,snapshot,batches

def validate_benchmark(preparation,freeze,plan):
    p=Path(preparation).resolve();d=p/freeze['cold_prefix_directory'];r=json.loads((d/'result.json').read_text(encoding='utf-8'))
    if (d.parent!=p or file_sha(d/'result.json')!=freeze['cold_prefix_result_sha256']
        or r['status']!='HASH_BENCHMARK_AND_PREFIX_COLD_CHECK_PASSED' or r['storage_data_writes']
        or r['snapshot_manifest_sha256']!=plan['snapshot_manifest_sha256'] or r['identity_sha256']!=plan['unit_sha256']
        or not r['independent_cold_check_complete'] or r['prefix_rows']!=PREFIX_ROWS
        or r['prefix_audit_sha256']!=file_sha(p/'full-slow-prefix-audit.json')):raise ValueError('Independent cold prefix evidence differs')
    ids=[i for g in r['groups'] for i in g['row_indexes']]
    if sorted(ids)!=list(range(PREFIX_ROWS)) or any(not g['independent_double_read'] for g in r['groups']):
        raise ValueError('Cold prefix has a hole or overlap')
    bench=r['benchmark']
    if (not bench['SHA2_supported'] or not bench['hashes_match_python'] or bench['current_EL']!=3
        or bench['automatic_SHA_seconds']>=.12 or bench['receive_seconds']>=.1):raise ValueError('No qualified fast hardware timing')
    return d

def validate_package(preparation,plan,full_snapshot=True):
    p,plan=Path(preparation).resolve(),Path(plan).resolve();m,snapshot,batches=validate_plan(p,plan,full_snapshot)
    f=json.loads((p/'full-fast-host-freeze.json').read_text(encoding='utf-8'))
    if f['plan_sha256']!=file_sha(plan/'plan.json'):raise ValueError('Fast execution plan changed')
    for name,digest in f['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Fast runtime changed')
    for name,digest in f['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Fast evidence changed')
    validate_benchmark(p,f,m)
    return m,snapshot,batches,f

def write_intent(preparation,directory,plan_digest,batch,index,row):
    if not PREFIX_ROWS<=row['global_index']<TOTAL_ROWS:raise ValueError('Inherited or invalid row must never be rewritten')
    intent=Path(preparation)/('full-fast-intent-'+plan_digest[:16]+'-'+f'{row["global_index"]:04d}.json')
    durable_json(intent,dict(session=directory.name,utc=datetime.now(timezone.utc).isoformat(),plan_sha256=plan_digest,
        batch=batch,index=index,global_index=row['global_index'],dev=row['dev'],start_sector=row['start'],sectors=row['sectors'],
        source_sha256=row['sha256'],maximum_storage_write_commands=1,automatic_retries=0))

def run(preparation,plan,execute):
    p,plan=Path(preparation).resolve(),Path(plan).resolve();m,snapshot,batches,frozen=validate_package(p,plan)
    if not execute:
        print(json.dumps(dict(status='FAST_CONTINUATION_PACKAGE_VALIDATED',camera_access=False,remaining_rows=TOTAL_ROWS-PREFIX_ROWS,
            skipped_completed_rows=PREFIX_ROWS)));return
    digest=file_sha(plan/'plan.json');prefix='full-fast-intent-'+digest[:16]+'-'
    if any(p.glob(prefix+'*.json')):raise ValueError('Fast write intents already exist; inspect, never automatically resend')
    d=p/('full-fast-restore-session-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));d.mkdir()
    r=dict(status='PREPARING',plan_sha256=digest,inherited_prefix_rows=PREFIX_ROWS,inherited_prefix_bytes=PREFIX_ROWS*512*1024,
        inherited_prefix_cold_check_directory=frozen['cold_prefix_directory'],storage_write_attempts=0,confirmed_storage_write_calls=0,
        independently_double_read_rows=0,verified_written_bytes=0,boots=[],groups=[],automatic_retries=0,
        started_utc=datetime.now(timezone.utc).isoformat())
    print('PRIVATE_REPORT '+str(d),flush=True);first=True
    try:
        for candidate,b in batches:
            index=b['minimum_resume_index'];rows=b['rows'];batch=b['number']
            while index<len(rows):
                if not first:
                    print('PREPARE_NEXT_PICO_BOOT; USB released; OFF and remove battery; no normal OS',flush=True)
                    if sys.stdin.readline().strip()!='PREPARED_NO_NORMAL_BOOT':raise RuntimeError('Cold preparation not confirmed')
                first=False
                if (d/'STOP').exists():raise RuntimeError('Owner stopped before next continuation boot')
                boot=dict(number=len(r['boots'])+1,batch=batch,first_index=index,confirmed_write_calls=0,owner_confirmed_cold_preparation=True)
                r['boots'].append(boot);print(f'FULL_BATCH {batch+1}/{len(batches)} index {index}/{len(rows)}; inherited 99 skipped',flush=True)
                with device_lock(default_state_dir()):
                    validate_package(p,plan,False)
                    import serial
                    from serial.tools import list_ports
                    ports=[v.device for v in list_ports.comports() if (v.vid,v.pid)==(0x2e8a,0x000a)]
                    if len(ports)!=1:raise ValueError('Expected one fixed Pico')
                    def pause(seconds):
                        if (d/'STOP').exists():raise RuntimeError('Owner stopped before full stream')
                        time.sleep(seconds)
                    with serial.Serial(ports[0],115200,timeout=5,write_timeout=5,exclusive=True) as stream:
                        transmit(Pico(stream),boot_records((candidate/'full-write.bin').read_bytes()),180,sleep=pause)
                    sent=time.monotonic();boot['RAM_stream_finished_utc']=datetime.now(timezone.utc).isoformat()
                print('WAITING_RAM_USB_ENUMERATION; swap now, preserving battery and ON',flush=True)
                with device_lock(default_state_dir()):
                    import usb.core,usb.backend.libusb1
                    backend=usb.backend.libusb1.get_backend(find_library=lambda _:str(LIBUSB))
                    while True:
                        devices=list(usb.core.find(find_all=True,idVendor=0x18d1,idProduct=0x4ee0,backend=backend))
                        if len(devices)==1:break
                        if len(devices)>1 or time.monotonic()-sent>60 or (d/'STOP').exists():raise TimeoutError('Fast handoff stopped')
                        time.sleep(.2)
                    with connect(LIBUSB) as device:
                        if query(device,'getvar:product')['okay']!=b['product']:raise ValueError('Wrong continuation product')
                        live,ext=parse_full_info(query(device,'oem partition')['info'])
                        if (live['cid_sha256']!=m['unit_sha256'] or live['cache_enabled'] or live['user_capacity_sectors']!=USER_SECTORS
                            or live['boot_partition_bytes']!=BOOT_SECTORS*512 or ext[171] or ext[173] or ext[174]
                            or (ext[179]&0xf8)!=b['boot_config_upper_bits']):raise ValueError('Fast live unit/geometry/protection differs')
                        resume_fixed(device,batch,index);current=[];receipts=[]
                        def finish_group():
                            if not current:return
                            group=compare_group(device,snapshot,current);group['native_receipts']=list(receipts)
                            durable_json(d/f'group-{current[0]["global_index"]:04d}.json',group);r['groups'].append(group)
                            r['independently_double_read_rows']+=len(current);r['verified_written_bytes']+=sum(v['sectors']*512 for v in current)
                            print(f'FULL_PROGRESS {PREFIX_ROWS+r["independently_double_read_rows"]}/{TOTAL_ROWS} verified raw chunks',flush=True)
                            current.clear();receipts.clear()
                        while index<len(rows):
                            if (d/'STOP').exists():
                                finish_group();pause_fixed(device,batch,index,boot['confirmed_write_calls']);raise RuntimeError('Owner stopped after verification')
                            if time.monotonic()-sent>=60:break
                            row=rows[index]
                            if not PREFIX_ROWS<=row['global_index']<TOTAL_ROWS:raise ValueError('Prefix replay rejected before staging')
                            if current and (row['dev']!=current[-1]['dev'] or row['start']+row['sectors']!=current[-1]['start']):finish_group()
                            stage_fixed(device,batch,index,boot['confirmed_write_calls'],source_data(snapshot,row))
                            if time.monotonic()-sent>=75 or (d/'STOP').exists():raise TimeoutError('No commit after time/stop guard')
                            write_intent(p,d,digest,batch,index,row);r['storage_write_attempts']+=1
                            if not boot['confirmed_write_calls']:print('FULL_COMMITTING; keep battery and connections',flush=True)
                            receipt=commit_fixed(device,batch,index+1,boot['confirmed_write_calls']+1)
                            durable_json(d/f'native-{row["global_index"]:04d}.json',receipt)
                            r['confirmed_storage_write_calls']+=1;boot['confirmed_write_calls']+=1
                            current.append(row);receipts.append(receipt);index+=1
                            if len(current)==32:finish_group()
                        finish_group();pause_fixed(device,batch,index,boot['confirmed_write_calls'])
                boot.update(next_index=index,elapsed_since_records_seconds=round(time.monotonic()-sent,3),USB_released_utc=datetime.now(timezone.utc).isoformat())
                durable_json(d/f'boot-{boot["number"]:03d}.json',boot)
                if not boot['confirmed_write_calls']:raise RuntimeError('No write started within boot budget')
        if (r['confirmed_storage_write_calls']!=TOTAL_ROWS-PREFIX_ROWS or r['independently_double_read_rows']!=TOTAL_ROWS-PREFIX_ROWS
            or r['verified_written_bytes']+r['inherited_prefix_bytes']!=m['total_raw_bytes']):raise ValueError('Continuation accounting incomplete')
        r.update(status='FULL_FAST_RESTORE_BATCHES_COMPLETE',combined_verified_rows=TOTAL_ROWS,
            combined_verified_bytes=m['total_raw_bytes'],final_cold_comparison_complete=False,normal_camera_acceptance_complete=False)
        print(json.dumps({k:r[k] for k in ('status','confirmed_storage_write_calls','combined_verified_bytes')},ensure_ascii=False),flush=True)
    except BaseException as exc:r.update(status='STOPPED_NO_AUTOMATIC_RETRY',error_type=type(exc).__name__,error=str(exc));raise
    finally:r['finished_utc']=datetime.now(timezone.utc).isoformat();durable_json(d/'result.json',r)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--plan',type=Path,required=True)
    p.add_argument('--execute',action='store_true');p.add_argument('--prepared-cold-camera',action='store_true');a=p.parse_args()
    if a.execute and not a.prepared_cold_camera:p.error('Owner cold preparation required')
    run(a.preparation,a.plan,a.execute)
