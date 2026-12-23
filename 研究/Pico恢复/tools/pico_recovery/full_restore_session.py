"""Sealed same-unit complete raw restore, with durable one-attempt intents.

Default is offline validation. Every native chunk is fixed by the compiled
snapshot hash; groups are independently double-read using the published reader.
"""
import argparse,hashlib,json,re,sys,time
from datetime import datetime,timezone
from pathlib import Path
from prepare import ROOT,file_sha
from build_full_restore import snapshot_material
from full_backup_session import validate_reader,parse_full_info,jobs,PRODUCT,USER_SECTORS,BOOT_SECTORS
from w1_session import durable_json,device_lock,default_state_dir,LIBUSB,Pico,transmit,boot_records,connect,query,read_region
FULL_ROW_COUNT=(USER_SECTORS+2*BOOT_SECTORS)//1024

def reply(device,okay,expected_state):
    info=[]
    for _ in range(8):
        response=bytes(device.read(0x81,64,timeout=20000));tag,body=response[:4],response[4:]
        if tag==b'INFO':info.append(body.decode('ascii'));continue
        if tag==b'FAIL':raise RuntimeError('Full restore stopped; never resend: '+body.decode(errors='replace'))
        if tag!=b'OKAY' or body!=okay or len(info)!=1:raise ValueError('Full restore completion differs')
        if not re.fullmatch(r'FULLSTAT [0-9a-f]{8} [0-9a-f]{8} [0-9a-f]{8} [0-9a-f]{8}',info[0]):
            raise ValueError('Full restore state format differs')
        state=tuple(int(word,16) for word in info[0].split()[1:])
        if state!=expected_state:raise ValueError('Full restore counters differ')
        return dict(batch=state[0],next_index=state[1],storage_write_calls=state[2],status_code=state[3])
    raise ValueError('Full restore response budget exceeded')

def send_literal(device,command):
    if device.write(1,command,timeout=5000)!=len(command):raise IOError('Incomplete full restore command; never resend')

def resume_fixed(device,batch,index):
    if not 0<=index<512:raise ValueError('Fixed batch index outside maximum')
    send_literal(device,f'oem full resume {index:08x}'.encode('ascii'))
    return reply(device,b'full resume fixed index accepted',(batch,index,0,0))

def stage_fixed(device,batch,index,writes,data):
    if not data or len(data)>512*1024 or len(data)%512:raise ValueError('Invalid fixed chunk size')
    send_literal(device,b'oem full stage')
    response=bytes(device.read(0x81,64,timeout=15000))
    if response!=f'DATA{len(data):08x}'.encode('ascii'):raise ValueError('Fixed staging length/response differs')
    if device.write(1,data,timeout=30000)!=len(data):raise IOError('Incomplete fixed snapshot data; never resend')
    return reply(device,b'full fixed chunk staged',(batch,index,writes,0))

def commit_fixed(device,batch,next_index,writes):
    send_literal(device,b'oem full commit')
    return reply(device,b'full raw chunk written verified',(batch,next_index,writes,0))

def pause_fixed(device,batch,index,writes):
    send_literal(device,b'oem full pause')
    return reply(device,b'full boot batch closed ready',(batch,index,writes,0))

def validate_plan(preparation,plan,verify_snapshot_bytes=True):
    preparation,plan=Path(preparation).resolve(),Path(plan).resolve()
    if plan.parent!=preparation:raise ValueError('Restore plan outside private preparation')
    p=json.loads((plan/'plan.json').read_text(encoding='utf-8'))
    if (p['schema']!='d6700/fixed-full-restore-plan/1' or p['total_raw_bytes']!=1962934272 or p['rows']!=FULL_ROW_COUNT
        or p['user_sectors']!=USER_SECTORS or p['boot_partition_sectors']!=BOOT_SECTORS
        or p['RPMB_access'] or p['eMMC_persistent_configuration_changes'] or p['arbitrary_address_or_data']
        or p['automatic_write_retries'] or not p['all_sectors_rewritten_even_if_already_equal']
        or p['owner_request_sha256']!=file_sha(preparation/'full-owner-request.json')):
        raise ValueError('Full restore scope differs')
    snapshot=(preparation/p['snapshot_directory']).resolve()
    if snapshot.parent!=preparation or file_sha(snapshot/'manifest.json')!=p['snapshot_manifest_sha256']:
        raise ValueError('Full restore snapshot manifest differs')
    if verify_snapshot_bytes:snapshot_material(preparation,snapshot)
    q=json.loads((plan/'native-qualification.json').read_text(encoding='utf-8'))
    if (q['status']!='FULL_RESTORE_NATIVE_QUALIFICATION_PASSED' or q['camera_access']
        or q['physical_storage_writes'] or not q['all_ELF_bytes_match_injectable_images']
        or q['plan_sha256']!=file_sha(plan/'plan.json')
        or q['source_sha256']!=file_sha(Path(__file__).with_name('test_full_restore_native.py'))):
        raise ValueError('Full restore native qualification differs')
    batches=[];rows=[]
    for record in p['batches']:
        d=plan/record['directory'];m=json.loads((d/'manifest.json').read_text(encoding='utf-8'))
        if (file_sha(d/'manifest.json')!=record['manifest_sha256']
            or q['manifest_sha256'][str(record['number'])]!=record['manifest_sha256']
            or m['product']!=f'A6700-RAW-FULL-W{record["number"]:02d}'
            or m['arbitrary_address_or_data'] or m['maximum_storage_write_calls_per_row']!=1):
            raise ValueError('Fixed batch manifest differs')
        for name,digest in m['source_bindings'].items():
            if file_sha(ROOT/name)!=digest:raise ValueError('Full restore build source changed')
        for name,digest in m['generated_source_bindings'].items():
            if file_sha(d/'source'/name)!=digest:raise ValueError('Full restore generated source changed')
        if (file_sha(d/'full-write.bin')!=m['binary']['sha256'] or m['binary']['sha256']!=record['binary_sha256']
            or file_sha(d/'full-write.elf')!=m['ELF']['sha256']
            or q['ELF_sha256'][str(record['number'])]!=m['ELF']['sha256']):
            raise ValueError('Tested full restore binary/ELF changed')
        batches.append((d,m));rows.extend(m['rows'])
    if len(rows)!=FULL_ROW_COUNT or [row['global_index'] for row in rows]!=list(range(FULL_ROW_COUNT)):
        raise ValueError('Full restore row sequence differs')
    for dev,bound in ((0,USER_SECTORS),(1,BOOT_SECTORS),(2,BOOT_SECTORS)):
        cursor=0
        for row in sorted((row for row in rows if row['dev']==dev),key=lambda row:row['start']):
            if row['start']!=cursor or not 0<row['sectors']<=1024:raise ValueError('Full restore coverage hole/overlap')
            cursor+=row['sectors']
        if cursor!=bound:raise ValueError('Incomplete physical restore coverage')
    return p,snapshot,batches

def validate_execution(preparation,plan):
    p,plan=Path(preparation).resolve(),Path(plan).resolve()
    f=json.loads((p/'full-restore-host-freeze.json').read_text(encoding='utf-8'))
    if f['plan_sha256']!=file_sha(plan/'plan.json') or f['host_source_sha256']!=file_sha(Path(__file__)):
        raise ValueError('Full restore execution package differs')
    for name,digest in f['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Full restore runtime source changed')
    for name,digest in f['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Full restore qualification evidence changed')
    return f

def source_data(snapshot,row):
    path=(snapshot/row['file']).resolve()
    if path.parent!=snapshot or row['file_offset']!=row['start']*512:raise ValueError('Raw source path/position differs')
    with path.open('rb') as src:src.seek(row['file_offset']);data=src.read(row['sectors']*512)
    if len(data)!=row['sectors']*512 or hashlib.sha256(data).hexdigest()!=row['sha256']:
        raise ValueError('Fixed snapshot chunk changed')
    return data

def compare_group(device,snapshot,rows):
    if not rows or len(rows)>32 or len({row['dev'] for row in rows})!=1:raise ValueError('Invalid verification group')
    ordered=sorted(rows,key=lambda row:row['start']);start=ordered[0]['start'];cursor=start
    for row in ordered:
        if row['start']!=cursor:raise ValueError('Noncontiguous verification group')
        cursor+=row['sectors']
    count=cursor-start
    if count>0x8000:raise ValueError('Verification group exceeds published reader')
    target={0:'nflasha',1:'nflashaB0',2:'nflashaB1'}[ordered[0]['dev']]
    expected=b''.join(source_data(snapshot,row) for row in ordered)
    first=read_region(device,target,start,count);second=read_region(device,target,start,count)
    if first!=expected or second!=expected:raise ValueError('Independent full restore group double read differs')
    return dict(dev=ordered[0]['dev'],start=start,sectors=count,sha256=hashlib.sha256(first).hexdigest(),
        row_indexes=[row['global_index'] for row in rows],independent_double_read=True)

def validate_source_comparison(preparation,p,snapshot,freeze):
    d=(Path(preparation)/freeze['source_comparison_directory']).resolve()
    if d.parent!=Path(preparation).resolve():raise ValueError('Source comparison outside preparation')
    r=json.loads((d/'manifest.json').read_text(encoding='utf-8'))
    source=json.loads((snapshot/'manifest.json').read_text(encoding='utf-8'))
    expected={(row['target'],row['start_sector'],row['sectors']):row['sha256'] for row in source['chunks']}
    actual={(row['target'],row['start_sector'],row['sectors']):row['sha256'] for row in r['chunks']}
    if (r['status']!='FULL_COLD_COMPARE_COMPLETE' or r['storage_data_writes'] or not r['all_chunks_double_read']
        or r['reference_manifest_sha256']!=p['snapshot_manifest_sha256'] or actual!=expected
        or r['identity']['cid_sha256']!=p['unit_sha256'] or (d/'owner-normal-boot-observed.json').exists()
        or file_sha(d/'manifest.json')!=freeze['source_comparison_manifest_sha256']):
        raise ValueError('Independent full source comparison incomplete')
    return d

def run(preparation,plan,execute):
    preparation,plan=Path(preparation).resolve(),Path(plan).resolve()
    p,snapshot,batches=validate_plan(preparation,plan)
    if not execute:
        print(json.dumps(dict(status='FULL_RESTORE_LOCAL_PLAN_VALIDATED',camera_access=False,
            total_raw_bytes=p['total_raw_bytes'],fixed_chunk_count=FULL_ROW_COUNT,compiled_batches=len(batches),
            arbitrary_address_or_data=False),ensure_ascii=False));return
    frozen=validate_execution(preparation,plan);validate_source_comparison(preparation,p,snapshot,frozen)
    plan_digest=file_sha(plan/'plan.json');intent_prefix='full-write-intent-'+plan_digest[:16]+'-'
    if any(preparation.glob(intent_prefix+'*.json')):raise ValueError('Full restore already has durable write intents; inspect, never automatically resend')
    directory=preparation/('full-restore-session-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    directory.mkdir();r=dict(status='PREPARING',started_utc=datetime.now(timezone.utc).isoformat(),plan_sha256=plan_digest,
        automatic_retries=0,storage_write_attempts=0,confirmed_storage_write_calls=0,
        independently_double_read_rows=0,verified_written_bytes=0,boots=[],groups=[])
    print('PRIVATE_REPORT '+str(directory),flush=True)
    first_boot=True
    try:
        for candidate,m in batches:
            index=0;rows=m['rows'];batch=m['number']
            while index<len(rows):
                if not first_boot:
                    print('PREPARE_NEXT_PICO_BOOT; USB released; OFF and remove battery; no normal OS',flush=True)
                    if sys.stdin.readline().strip()!='PREPARED_NO_NORMAL_BOOT':raise RuntimeError('Owner did not confirm fresh cold preparation')
                first_boot=False
                if (directory/'STOP').exists():raise RuntimeError('Owner stopped before next full restore boot')
                boot=dict(number=len(r['boots'])+1,batch=batch,first_index=index,owner_confirmed_cold_preparation=True,
                    started_utc=datetime.now(timezone.utc).isoformat(),confirmed_write_calls=0)
                r['boots'].append(boot)
                print(f'FULL_BATCH {batch+1}/{len(batches)} fixed-index {index}/{len(rows)}',flush=True)
                with device_lock(default_state_dir()):
                    validate_plan(preparation,plan,False);validate_execution(preparation,plan)
                    import serial
                    from serial.tools import list_ports
                    ports=[port.device for port in list_ports.comports() if (port.vid,port.pid)==(0x2e8a,0x000a)]
                    if len(ports)!=1:raise ValueError('Expected one fixed Pico')
                    def pause(seconds):
                        if (directory/'STOP').exists():raise RuntimeError('Owner stopped before full restore stream')
                        time.sleep(seconds)
                    with serial.Serial(ports[0],115200,timeout=5,write_timeout=5,exclusive=True) as stream:
                        transmit(Pico(stream),boot_records((candidate/'full-write.bin').read_bytes()),180,sleep=pause)
                    sent=time.monotonic();boot['RAM_stream_finished_utc']=datetime.now(timezone.utc).isoformat()
                print('WAITING_RAM_USB_ENUMERATION; swap now, preserving battery and ON',flush=True)
                with device_lock(default_state_dir()):
                    import usb.core,usb.backend.libusb1
                    backend=usb.backend.libusb1.get_backend(find_library=lambda _:str(LIBUSB))
                    if backend is None:raise RuntimeError('libusb unavailable')
                    while True:
                        devices=list(usb.core.find(find_all=True,idVendor=0x18d1,idProduct=0x4ee0,backend=backend))
                        if len(devices)==1:break
                        if len(devices)>1:raise ValueError('Multiple RAM interfaces')
                        if time.monotonic()-sent>60 or (directory/'STOP').exists():raise TimeoutError('Full restore prewrite handoff limit')
                        time.sleep(.2)
                    with connect(LIBUSB) as device:
                        if query(device,'getvar:product')['okay']!=m['product']:raise ValueError('Wrong full restore batch program')
                        live,ext=parse_full_info(query(device,'oem partition')['info'])
                        if (live['cid_sha256']!=p['unit_sha256'] or live['cache_enabled']
                            or live['user_capacity_sectors']!=USER_SECTORS or live['boot_partition_bytes']!=BOOT_SECTORS*512
                            or ext[171] or ext[173] or ext[174] or (ext[179]&0xf8)!=m['boot_config_upper_bits']):
                            raise ValueError('Full restore live unit/geometry/protection differs')
                        boot['unit_sha256']=live['cid_sha256'];resume_fixed(device,batch,index)
                        current=[];receipts=[]
                        def finish_group():
                            if not current:return
                            result=compare_group(device,snapshot,current)
                            result['native_receipts']=list(receipts)
                            durable_json(directory/f'group-{current[0]["global_index"]:04d}.json',result)
                            r['groups'].append(result);r['independently_double_read_rows']+=len(current)
                            r['verified_written_bytes']+=sum(row['sectors']*512 for row in current)
                            print(f'FULL_PROGRESS {r["independently_double_read_rows"]}/{FULL_ROW_COUNT} verified raw chunks',flush=True)
                            current.clear();receipts.clear()
                        while index<len(rows):
                            if (directory/'STOP').exists():
                                finish_group();pause_fixed(device,batch,index,boot['confirmed_write_calls'])
                                raise RuntimeError('Owner stopped after current full restore verification')
                            if time.monotonic()-sent>=60:break
                            row=rows[index]
                            if current and (row['dev']!=current[-1]['dev'] or row['start']+row['sectors']!=current[-1]['start']):finish_group()
                            data=source_data(snapshot,row)
                            stage_fixed(device,batch,index,boot['confirmed_write_calls'],data)
                            if time.monotonic()-sent>=75 or (directory/'STOP').exists():
                                raise TimeoutError('Full restore staged data but no new storage commit after time/stop guard')
                            intent=preparation/(intent_prefix+f'{row["global_index"]:04d}.json')
                            durable_json(intent,dict(session=directory.name,utc=datetime.now(timezone.utc).isoformat(),
                                plan_sha256=plan_digest,batch=batch,index=index,global_index=row['global_index'],
                                dev=row['dev'],start_sector=row['start'],sectors=row['sectors'],source_sha256=row['sha256'],
                                maximum_storage_write_commands=1,automatic_retries=0))
                            r['storage_write_attempts']+=1
                            if not boot['confirmed_write_calls']:print('FULL_COMMITTING; keep battery and all connections',flush=True)
                            receipt=commit_fixed(device,batch,index+1,boot['confirmed_write_calls']+1)
                            durable_json(directory/f'native-{row["global_index"]:04d}.json',receipt)
                            r['confirmed_storage_write_calls']+=1;boot['confirmed_write_calls']+=1
                            current.append(row);receipts.append(receipt);index+=1
                            if len(current)==32:finish_group()
                        finish_group();pause_fixed(device,batch,index,boot['confirmed_write_calls'])
                boot.update(USB_released_utc=datetime.now(timezone.utc).isoformat(),next_index=index,
                    elapsed_since_records_seconds=round(time.monotonic()-sent,3))
                durable_json(directory/f'boot-{boot["number"]:03d}.json',boot)
                if not boot['confirmed_write_calls']:raise RuntimeError('No full restore write started within this boot budget')
        if (r['confirmed_storage_write_calls']!=FULL_ROW_COUNT or r['independently_double_read_rows']!=FULL_ROW_COUNT
            or r['verified_written_bytes']!=p['total_raw_bytes']):raise ValueError('Incomplete full restore accounting')
        r.update(status='FULL_RESTORE_BATCHES_COMPLETE',all_user_and_boot_sectors_rewritten=True,
            independent_group_double_reads=True,final_cold_comparison_complete=False,normal_camera_acceptance_complete=False)
        print(json.dumps({k:r[k] for k in ('status','confirmed_storage_write_calls','verified_written_bytes')},ensure_ascii=False),flush=True)
    except BaseException as exc:
        r.update(status='STOPPED_NO_AUTOMATIC_RETRY',error_type=type(exc).__name__,error=str(exc));raise
    finally:
        r['finished_utc']=datetime.now(timezone.utc).isoformat();durable_json(directory/'result.json',r)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--plan',type=Path,required=True)
    p.add_argument('--execute-full-restore',action='store_true');p.add_argument('--prepared-cold-camera',action='store_true');a=p.parse_args()
    if a.execute_full_restore and not a.prepared_cold_camera:p.error('Fresh owner cold preparation required')
    run(a.preparation,a.plan,a.execute_full_restore)
