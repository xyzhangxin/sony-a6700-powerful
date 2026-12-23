"""One sealed repair of drift found by the independent full cold image.

Reuses the frozen catalog, Pico transport and native commit/read protocol.
No arbitrary sector/data or automatic retry is accepted.
"""
import argparse,hashlib,json,os,sys,time
from datetime import datetime,timezone
from pathlib import Path
from prepare import ROOT,file_sha,save_json
from w1_session import durable_json,device_lock,default_state_dir,LIBUSB,Pico,boot_records,connect,query,read_region
from a6700_unlock.host_io import open_exclusive
from full_backup_session import validate_snapshot,parse_full_info
from table_restore_session import validate as validate_writer,append_event
from table_protocol import manifest_fixed,resume_fixed
from full_restore_session import source_data,stage_fixed,commit_fixed,pause_fixed,compare_group
from prebattery_gate import transmit

HERE=Path(__file__).resolve().parent
COLD='full-three-backup-session-20261124T124543011621Z'
SOURCE='full-three-backup-session-20261123T171120628896Z'
PLAN='cold-drift-repair-plan.json'

def raw_row(directory,row):
    directory=Path(directory).resolve();path=(directory/row['file']).resolve()
    if path.parent!=directory or row['file_offset']!=row['start']*512:raise ValueError('Raw row path or offset differs')
    with path.open('rb') as f:f.seek(row['file_offset']);data=f.read(row['sectors']*512)
    if len(data)!=row['sectors']*512:raise ValueError('Short cold row')
    return data

def layout(plan,m):
    first,end=plan['first_index'],plan['last_index_exclusive'];ids=list(range(first,end))
    if (plan['schema']!='d6700/cold-drift-repair/1' or not 259<=first<end<3728 or end-first>32
        or plan['maximum_storage_write_calls']!=len(ids) or plan['rows']!=m['rows'][first:end]
        or any(r['dev']!=0 or r['sectors']!=1024 for r in plan['rows'])
        or plan['guard_indexes']!=[first-1,end] or not plan['changed_indexes']
        or any(i not in ids for i in plan['changed_indexes']) or sorted(set(plan['changed_indexes']))!=plan['changed_indexes']
        or plan['source_snapshot']!=SOURCE or plan['cold_acquisition']!=COLD):raise ValueError('Drift repair layout differs')
    observed=plan['observed_rows']
    if [r['index'] for r in observed]!=[first-1,*ids,end]:raise ValueError('Cold before-image coverage differs')
    changed=[r['index'] for r in observed if r['sha256']!=m['rows'][r['index']]['sha256']]
    if changed!=plan['changed_indexes']:raise ValueError('Drift outside the sealed repair interval')

def prepare(preparation):
    p=Path(preparation).resolve();m,snapshot=validate_writer(p,p/'table-restore-qualified-v2');cold=p/COLD
    comparison=json.loads((cold/'final-cold-comparison.json').read_text(encoding='utf-8'))
    if (comparison['status']!='FULL_COLD_COMPARE_DIFFERENCES_FOUND' or comparison['compared_bytes']!=1962934272
        or comparison['cold_acquisition_manifest_sha256']!=file_sha(cold/'manifest.json')
        or comparison['reference_manifest_sha256']!=m['snapshot_manifest_sha256']):raise ValueError('Complete matching cold difference proof missing')
    validate_snapshot(cold,comparison['identity']);changed=[]
    for part in comparison['changed_chunks']:
        if part['target']!='nflasha':raise ValueError('This repair does not cover boot-partition drift')
        for i,row in enumerate(m['rows']):
            if row['dev']==0 and part['start_sector']<=row['start']<part['start_sector']+part['sectors']:
                if hashlib.sha256(raw_row(cold,row)).hexdigest()!=row['sha256']:changed.append(i)
    changed=sorted(set(changed));first,end=min(changed),max(changed)+1
    plan=dict(schema='d6700/cold-drift-repair/1',source_snapshot=SOURCE,cold_acquisition=COLD,
        source_manifest_sha256=m['snapshot_manifest_sha256'],candidate_manifest_sha256=file_sha(p/'table-restore-qualified-v2/manifest.json'),
        cold_manifest_sha256=file_sha(cold/'manifest.json'),cold_comparison_sha256=file_sha(cold/'final-cold-comparison.json'),
        unit_sha256=m['unit_sha256'],first_index=first,last_index_exclusive=end,maximum_storage_write_calls=end-first,
        changed_indexes=changed,rows=m['rows'][first:end],guard_indexes=[first-1,end],
        observed_rows=[dict(index=i,sha256=hashlib.sha256(raw_row(cold,m['rows'][i])).hexdigest()) for i in [first-1,*range(first,end),end]],
        automatic_retries=0,final_independent_full_cold_comparison_required=True)
    layout(plan,m);save_json(p/PLAN,plan)
    print(json.dumps(dict(status='COLD_DRIFT_REPAIR_PLAN_PREPARED',changed_rows=len(changed),write_rows=end-first,write_MiB=(end-first)/2,camera_access=False)))

def live_identity(live,ext,m):
    if (live['cid_sha256']!=m['unit_sha256'] or live['cache_enabled'] or live['user_capacity_sectors']!=3817472
        or live['boot_partition_bytes']!=4194304 or ext[171] or ext[173] or ext[174] or (ext[179]&0xf8)!=8):
        raise ValueError('Live repair unit/cache/protection differs')

def validate(preparation):
    p=Path(preparation).resolve();f=json.loads((p/'cold-drift-repair-freeze.json').read_text(encoding='utf-8'))
    if f['status']!='COLD_DRIFT_REPAIR_FROZEN':raise ValueError('Drift repair is not frozen')
    for name,digest in f['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Repair workflow source changed')
    for name,digest in f['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Repair evidence changed')
    m,snapshot=validate_writer(p,p/'table-restore-qualified-v2');plan=json.loads((p/PLAN).read_text(encoding='utf-8'));layout(plan,m)
    if (plan['candidate_manifest_sha256']!=file_sha(p/'table-restore-qualified-v2/manifest.json')
        or plan['source_manifest_sha256']!=m['snapshot_manifest_sha256'] or plan['unit_sha256']!=m['unit_sha256']):raise ValueError('Repair source differs')
    prep=json.loads((p/'cold-drift-repair-owner-preparation.json').read_text(encoding='utf-8'))
    if not prep['prepared_cold_camera'] or not prep['no_normal_OS_during_or_after_full_read']:raise ValueError('Fresh cold preparation missing')
    if any(p.glob('full-drift-repair-session-*')):raise ValueError('Previous repair attempt exists; inspect it, never automatically repeat')
    for before in plan['observed_rows']:
        if hashlib.sha256(raw_row(p/COLD,m['rows'][before['index']])).hexdigest()!=before['sha256']:raise ValueError('Stored cold before-image changed')
    return plan,m,snapshot

def check_rows(device,m,observed):
    for item in observed:
        row=m['rows'][item['index']];a=read_region(device,'nflasha',row['start'],row['sectors']);b=read_region(device,'nflasha',row['start'],row['sectors'])
        if a!=b or len(a)!=row['sectors']*512 or hashlib.sha256(a).hexdigest()!=item['sha256']:raise ValueError('Live cold before-image or guard differs')

def transaction(device,p,plan,m,snapshot,d,r,sent,clock=time.monotonic):
    manifest_fixed(device,(p/'table-restore-qualified-v2/fixed-table.bin').read_bytes());resume_fixed(device,plan['first_index'])
    check_rows(device,m,plan['observed_rows']);r['cold_before_image_double_read_match']=True
    print('DRIFT_PREFLIGHT_MATCHED; fixed target and both guards matched the complete cold image',flush=True)
    with os.fdopen(open_exclusive(d/'write-journal.jsonl'),'w',encoding='utf-8',newline='\n') as journal:
        for row in plan['rows']:
            i=row['global_index']
            if clock()-sent>=75 or (d/'STOP').exists():raise TimeoutError('No new repair stage after time/stop guard')
            stage_fixed(device,0,i,r['confirmed_storage_write_calls'],source_data(snapshot,row))
            if clock()-sent>=90 or (d/'STOP').exists():raise TimeoutError('No repair commit after time/stop guard')
            append_event(journal,dict(type='intent',index=i,dev=row['dev'],start=row['start'],sectors=row['sectors'],sha256=row['sha256']))
            r['storage_write_attempts']+=1
            if r['storage_write_attempts']==1:print('FULL_COMMITTING; sealed cold-drift interval only',flush=True)
            receipt=commit_fixed(device,0,i+1,r['confirmed_storage_write_calls']+1)
            append_event(journal,dict(type='receipt',index=i,native=receipt));r['confirmed_storage_write_calls']+=1
        r['group']=compare_group(device,snapshot,plan['rows']);r['independently_double_read_rows']=len(plan['rows'])
        guards=[v for v in plan['observed_rows'] if v['index'] in plan['guard_indexes']];check_rows(device,m,guards);r['guards_after_double_read_match']=True
        r['pause_receipt']=pause_fixed(device,0,plan['last_index_exclusive'],r['confirmed_storage_write_calls'])
    r['journal_sha256']=file_sha(d/'write-journal.jsonl')

def run(preparation):
    p=Path(preparation).resolve();plan,m,snapshot=validate(p);candidate=p/'table-restore-qualified-v2'
    d=p/('full-drift-repair-session-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));d.mkdir();gates=[]
    r=dict(status='PREPARING',started_utc=datetime.now(timezone.utc).isoformat(),plan_sha256=file_sha(p/PLAN),
        storage_write_attempts=0,confirmed_storage_write_calls=0,independently_double_read_rows=0,automatic_retries=0)
    durable_json(d/'run-start.json',dict(plan_sha256=r['plan_sha256']));print('PRIVATE_REPORT '+str(d),flush=True)
    try:
        with device_lock(default_state_dir()):
            import serial
            from serial.tools import list_ports
            ports=[v.device for v in list_ports.comports() if (v.vid,v.pid)==(0x2e8a,0x000a)]
            if len(ports)!=1:raise ValueError('Expected one fixed Pico')
            def pause(seconds):
                if (d/'STOP').exists():raise RuntimeError('Owner stopped before repair')
                time.sleep(seconds)
            def gate_factory(device,**kwargs):
                from prebattery_gate import BoardGate
                gate=BoardGate(device,**kwargs);gates.append(gate);return gate
            with serial.Serial(ports[0],115200,timeout=5,write_timeout=5,exclusive=True) as stream:
                transmit(Pico(stream),boot_records((candidate/'table-payload.bin').read_bytes()),180,sleep=pause,gate_factory=gate_factory)
            sent=time.monotonic()
        print('WAITING_RAM_USB_ENUMERATION; remove breakout, attach second camera data cable',flush=True)
        with device_lock(default_state_dir()):
            import usb.core,usb.backend.libusb1
            backend=usb.backend.libusb1.get_backend(find_library=lambda _:str(LIBUSB))
            while True:
                found=list(usb.core.find(find_all=True,idVendor=0x18d1,idProduct=0x4ee0,backend=backend))
                if len(found)==1:break
                if len(found)>1 or time.monotonic()-sent>60 or (d/'STOP').exists():raise TimeoutError('Repair RAM USB handoff stopped')
                time.sleep(.2)
            with connect(LIBUSB) as device:
                if query(device,'getvar:product')['okay']!=m['product']:raise ValueError('Wrong fixed repair writer')
                live,ext=parse_full_info(query(device,'oem partition')['info']);live_identity(live,ext,m)
                transaction(device,p,plan,m,snapshot,d,r,sent)
        n=plan['maximum_storage_write_calls']
        if r['storage_write_attempts']!=n or r['confirmed_storage_write_calls']!=n or r['independently_double_read_rows']!=n:raise ValueError('Repair transaction incomplete')
        r.update(status='COLD_DRIFT_REPAIR_WRITTEN_AND_DOUBLE_READ',USB_released=True,verified_written_bytes=n*524288,elapsed_since_records_seconds=time.monotonic()-sent)
        print(json.dumps(dict(status=r['status'],write_rows=n,verified_written_bytes=r['verified_written_bytes'])),flush=True)
    except BaseException as exc:r.update(status='STOPPED_NO_AUTOMATIC_RETRY',error=str(exc));raise
    finally:
        r['activation']=[dict(board_confirmed_utc=g.confirmed_utc,stable_low_utc=g.low_ready_utc,low_ready=g.low_ready,records_sent=g.records_sent) for g in gates]
        r['finished_utc']=datetime.now(timezone.utc).isoformat();durable_json(d/'result.json',r)

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--preparation',type=Path,required=True);a.add_argument('--prepare-plan',action='store_true');a.add_argument('--guide',action='store_true');a.add_argument('--execute',action='store_true');a.add_argument('--prepared-cold-camera',action='store_true');v=a.parse_args()
    if v.prepare_plan:prepare(v.preparation)
    elif v.guide:
        validate(v.preparation)
        from prebattery_gate_guide import run as guide
        command=[sys.executable,'-X','utf8','-u','-B',str(Path(__file__)),'--preparation',str(v.preparation.resolve()),'--execute','--prepared-cold-camera']
        guide(v.preparation,'恢复冷读发现的差异（13 MiB）',command,False)
    elif v.execute:
        if not v.prepared_cold_camera:a.error('Fresh owner cold preparation required')
        run(v.preparation)
    else:
        plan,_,_=validate(v.preparation);print(json.dumps(dict(status='COLD_DRIFT_REPAIR_PLAN_VALIDATED',camera_access=False,write_rows=plan['maximum_storage_write_calls'])))
