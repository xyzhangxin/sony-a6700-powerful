"""Large fixed-catalog restore batches, with a durable append-only journal."""
import argparse,hashlib,json,os,sys,time
from pathlib import Path
from datetime import datetime,timezone
from prepare import ROOT,file_sha
from table_protocol import validate_candidate,manifest_fixed,resume_fixed
from full_backup_session import parse_full_info
from full_restore_session import source_data,compare_group,stage_fixed,commit_fixed,pause_fixed
from w1_session import durable_json,device_lock,default_state_dir,LIBUSB,Pico,transmit,boot_records,connect,query
from a6700_unlock.host_io import open_exclusive
HERE=Path(__file__).resolve().parent

def append_event(stream,value):
    stream.write(json.dumps(value,separators=(',',':'))+'\n');stream.flush();os.fsync(stream.fileno())

def validate(preparation,candidate):
    p,d=Path(preparation).resolve(),Path(candidate).resolve();m,snapshot=validate_candidate(p,d,True)
    f=json.loads((p/'table-restore-host-freeze.json').read_text(encoding='utf-8'))
    if f['candidate_manifest_sha256']!=file_sha(d/'manifest.json'):raise ValueError('Wrong large batch candidate')
    for name,digest in f['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Large batch source changed')
    for name,digest in f['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Large batch evidence changed')
    life=json.loads((p/f['lifetime_session']/'result.json').read_text(encoding='utf-8'))
    if (life['status']!='TABLE_180_SECOND_LIFETIME_AND_PREFIX259_COLD_CHECK_PASSED' or life['storage_data_writes']
        or life['qualified_native_age_ms']<180000 or life['unit_sha256']!=m['unit_sha256']
        or life['snapshot_manifest_sha256']!=m['snapshot_manifest_sha256'] or not life['independent_cold_check_complete']):
        raise ValueError('No matching continuous lifetime/cold-prefix qualification')
    return m,snapshot

def inspect_batch(directory,m,snapshot):
    d=Path(directory);r=json.loads((d/'result.json').read_text(encoding='utf-8'))
    start=r['first_index'];end=r['next_index'];n=end-start;journal=d/'write-journal.jsonl'
    if (r['candidate_manifest_sha256']!=m['_manifest_sha256'] or not 259<=start<=end<=3744
        or r['storage_write_attempts']!=n or r['confirmed_storage_write_calls']!=n or r['independently_double_read_rows']!=n
        or r['verified_written_bytes']!=n*512*1024):raise ValueError('Uncertain large-batch result')
    if n==0:
        if journal.exists() and journal.stat().st_size:raise ValueError('Uncertain zero-write journal')
        if r['status']!='STOPPED_NO_AUTOMATIC_RETRY':raise ValueError('Unexpected empty batch')
        return r
    if r['status'] not in ('TABLE_RESTORE_BATCH_VERIFIED','TABLE_RESTORE_COMPLETE'):raise ValueError('Unclosed large batch')
    if file_sha(journal)!=r['journal_sha256']:raise ValueError('Journal changed')
    events=[json.loads(line) for line in journal.read_text(encoding='utf-8').splitlines()]
    if len(events)!=2*n:raise ValueError('Unmatched write intent or receipt')
    for j in range(n):
        row=m['rows'][start+j];intent,receipt=events[j*2:j*2+2]
        if intent!=dict(type='intent',index=start+j,dev=row['dev'],start=row['start'],sectors=row['sectors'],sha256=row['sha256']):
            raise ValueError('Journal source or target differs')
        if receipt!=dict(type='receipt',index=start+j,native=dict(batch=0,next_index=start+j+1,storage_write_calls=j+1,status_code=0)):
            raise ValueError('Journal native counters differ')
    covered=[]
    for group in r['groups']:
        ids=group['row_indexes'];selected=sorted((m['rows'][i] for i in ids),key=lambda v:v['start']);h=hashlib.sha256();cursor=selected[0]['start']
        if len(ids)>32 or not group['independent_double_read']:raise ValueError('Invalid group')
        for row in selected:
            if row['start']!=cursor or row['dev']!=selected[0]['dev']:raise ValueError('Group range differs')
            h.update(source_data(snapshot,row));cursor+=row['sectors']
        if (group['sha256']!=h.hexdigest() or group['dev']!=selected[0]['dev'] or group['start']!=selected[0]['start']
            or group['sectors']!=cursor-selected[0]['start']):raise ValueError('Group double-read digest differs')
        covered.extend(ids)
    if covered!=list(range(start,end)) or r['pause_receipt']!=dict(batch=0,next_index=end,storage_write_calls=n,status_code=0):
        raise ValueError('Batch incomplete or not paused ready')
    return r

def resume_history(preparation,m,snapshot,previous=None):
    p=Path(preparation).resolve();chain=[];visited=set();cursor=Path(previous).resolve() if previous else None
    while cursor is not None:
        if cursor.parent!=p or cursor.name in visited:raise ValueError('Invalid resume chain')
        visited.add(cursor.name);r=inspect_batch(cursor,m,snapshot);chain.append((cursor,r))
        link=r.get('previous_session')
        if link:
            next_dir=p/link['directory']
            if file_sha(next_dir/'result.json')!=link['result_sha256']:raise ValueError('Earlier checkpoint changed')
            cursor=next_dir
        else:cursor=None
    end=259
    for directory,r in reversed(chain):
        if r['first_index']!=end:raise ValueError('Resume gap or overlap')
        end=r['next_index']
    known={d.name for d in p.glob('full-table-restore-session-*') if (d/'result.json').exists()
        and json.loads((d/'result.json').read_text(encoding='utf-8')).get('candidate_manifest_sha256')==m['_manifest_sha256']}
    if known!=visited:raise ValueError('Existing sessions must be explicitly chained; never replay')
    for d in p.glob('full-table-restore-session-*'):
        if (d/'run-start.json').exists() and d.name not in visited and not (d/'result.json').exists():raise ValueError('Unfinished previous write session')
    return end

def run(preparation,candidate,execute,previous=None):
    p,candidate=Path(preparation).resolve(),Path(candidate).resolve();m,snapshot=validate(p,candidate)
    m['_manifest_sha256']=file_sha(candidate/'manifest.json');first=resume_history(p,m,snapshot,previous)
    if not execute:
        print(json.dumps(dict(status='LARGE_BATCH_PLAN_VALIDATED',camera_access=False,first_index=first,remaining_rows=3744-first)));return
    if first==3744:raise ValueError('All rows already restored')
    d=p/('full-table-restore-session-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));d.mkdir()
    r=dict(status='PREPARING',candidate_manifest_sha256=m['_manifest_sha256'],first_index=first,next_index=first,
        previous_session=(dict(directory=Path(previous).name,result_sha256=file_sha(Path(previous)/'result.json')) if previous else None),
        storage_write_attempts=0,confirmed_storage_write_calls=0,independently_double_read_rows=0,verified_written_bytes=0,
        automatic_retries=0,groups=[],started_utc=datetime.now(timezone.utc).isoformat())
    durable_json(d/'run-start.json',dict(candidate_manifest_sha256=m['_manifest_sha256'],first_index=first))
    print('PRIVATE_REPORT '+str(d),flush=True)
    try:
        with device_lock(default_state_dir()):
            import serial
            from serial.tools import list_ports
            ports=[v.device for v in list_ports.comports() if (v.vid,v.pid)==(0x2e8a,0x000a)]
            if len(ports)!=1:raise ValueError('Expected one fixed Pico')
            def pause(seconds):
                if (d/'STOP').exists():raise RuntimeError('Owner stopped before write boot')
                time.sleep(seconds)
            with serial.Serial(ports[0],115200,timeout=5,write_timeout=5,exclusive=True) as stream:
                transmit(Pico(stream),boot_records((candidate/'table-payload.bin').read_bytes()),180,sleep=pause)
            sent=time.monotonic();r['RAM_stream_finished_utc']=datetime.now(timezone.utc).isoformat()
        print('WAITING_RAM_USB_ENUMERATION; swap now, preserving battery and ON',flush=True)
        with device_lock(default_state_dir()):
            import usb.core,usb.backend.libusb1
            backend=usb.backend.libusb1.get_backend(find_library=lambda _:str(LIBUSB))
            while True:
                devices=list(usb.core.find(find_all=True,idVendor=0x18d1,idProduct=0x4ee0,backend=backend))
                if len(devices)==1:break
                if len(devices)>1 or time.monotonic()-sent>60 or (d/'STOP').exists():raise TimeoutError('Large-batch handoff stopped')
                time.sleep(.2)
            with connect(LIBUSB) as device:
                if query(device,'getvar:product')['okay']!=m['product']:raise ValueError('Wrong fixed table writer')
                live,ext=parse_full_info(query(device,'oem partition')['info'])
                if (live['cid_sha256']!=m['unit_sha256'] or live['cache_enabled'] or ext[171] or ext[173] or ext[174] or (ext[179]&0xf8)!=8):raise ValueError('Live identity/protection differs')
                manifest_fixed(device,(candidate/'fixed-table.bin').read_bytes());resume_fixed(device,first)
                current=[];index=first
                def finish_group():
                    if not current:return
                    g=compare_group(device,snapshot,current);r['groups'].append(g);r['independently_double_read_rows']+=len(current)
                    r['verified_written_bytes']+=len(current)*512*1024;durable_json(d/f'group-{current[0]["global_index"]:04d}.json',g)
                    print(f'FULL_PROGRESS {first+r["independently_double_read_rows"]}/3744 verified chunks',flush=True);current.clear()
                with os.fdopen(open_exclusive(d/'write-journal.jsonl'),'w',encoding='utf-8',newline='\n') as journal:
                    while index<3744 and time.monotonic()-sent<120 and not (d/'STOP').exists():
                        row=m['rows'][index]
                        if current and (row['dev']!=current[-1]['dev'] or row['start']+1024!=current[-1]['start']):finish_group()
                        stage_fixed(device,0,index,r['confirmed_storage_write_calls'],source_data(snapshot,row))
                        if time.monotonic()-sent>=135 or (d/'STOP').exists():raise TimeoutError('No new commit after time/stop guard')
                        append_event(journal,dict(type='intent',index=index,dev=row['dev'],start=row['start'],sectors=row['sectors'],sha256=row['sha256']))
                        r['storage_write_attempts']+=1
                        if not r['confirmed_storage_write_calls']:print('FULL_COMMITTING; keep all connections',flush=True)
                        receipt=commit_fixed(device,0,index+1,r['confirmed_storage_write_calls']+1)
                        append_event(journal,dict(type='receipt',index=index,native=receipt));r['confirmed_storage_write_calls']+=1
                        current.append(row);index+=1;r['next_index']=index
                        if len(current)==32:finish_group()
                    finish_group();r['pause_receipt']=pause_fixed(device,0,index,r['confirmed_storage_write_calls'])
                r['journal_sha256']=file_sha(d/'write-journal.jsonl')
        n=r['next_index']-first
        if not n or n!=r['storage_write_attempts'] or n!=r['confirmed_storage_write_calls'] or n!=r['independently_double_read_rows']:
            raise RuntimeError('Incomplete or empty large batch')
        r.update(status='TABLE_RESTORE_COMPLETE' if r['next_index']==3744 else 'TABLE_RESTORE_BATCH_VERIFIED',USB_released=True,
            elapsed_since_records_seconds=round(time.monotonic()-sent,3),combined_verified_bytes=r['next_index']*512*1024)
        print(json.dumps({k:r[k] for k in ('status','next_index','combined_verified_bytes')}),flush=True)
    except BaseException as exc:r.update(status='STOPPED_NO_AUTOMATIC_RETRY',error=str(exc));raise
    finally:r['finished_utc']=datetime.now(timezone.utc).isoformat();durable_json(d/'result.json',r)
def main(preparation,candidate,execute,previous,guide):
    if guide:
        validate(preparation,candidate)
        from fixed_runner_guide import run as guide_run
        cmd=[sys.executable,'-X','utf8','-u','-B',str(Path(__file__)),'--preparation',str(Path(preparation).resolve()),'--candidate',str(Path(candidate).resolve()),'--prepared-cold-camera','--execute']
        if previous:cmd+=['--resume-from',str(Path(previous).resolve())]
        guide_run(preparation,'完整恢复大批次续传',cmd,False)
    else:run(preparation,candidate,execute,previous)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--execute',action='store_true');p.add_argument('--guide',action='store_true');p.add_argument('--prepared-cold-camera',action='store_true');p.add_argument('--resume-from',type=Path);a=p.parse_args()
    if a.execute and not a.prepared_cold_camera:p.error('Owner cold preparation required')
    main(a.preparation,a.candidate,a.execute,a.resume_from,a.guide)
