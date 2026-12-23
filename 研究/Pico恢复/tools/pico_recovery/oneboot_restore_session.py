"""One cold boot, one uninterrupted fixed full-image restoration attempt."""
import argparse,hashlib,json,os,sys,time
from datetime import datetime,timezone
from pathlib import Path
from prepare import ROOT,file_sha
from full_restore_session import send_literal,reply,source_data,stage_fixed,commit_fixed,pause_fixed,compare_group
from full_backup_session import parse_full_info
from table_restore_session import validate as validate_base,append_event
from w1_session import durable_json,device_lock,default_state_dir,LIBUSB,Pico,boot_records,connect,query
from a6700_unlock.host_io import open_exclusive
from prebattery_gate import transmit
from darwin_fixed_query import query_state
from build_oneboot_restore import PRODUCT

HERE=Path(__file__).resolve().parent

def manifest_and_start(device,data):
    if len(data)!=164736:raise ValueError('Wrong fixed whole-image catalog size')
    send_literal(device,b'oem full manifest')
    if bytes(device.read(0x81,64,timeout=15000))!=b'DATA00028380':raise ValueError('Wrong full catalog receive length')
    if device.write(1,data,timeout=15000)!=len(data):raise IOError('Short catalog write; no retry')
    reply(device,b'fixed full catalog authenticated',(0,0,0,0))
    send_literal(device,b'oem full resume 00000000');reply(device,b'full resume fixed index accepted',(0,0,0,0))

def same_state(state,qualified):
    if state['counters']!=qualified['counters'] or state['reloads']!=qualified['reloads']:raise ValueError('Live MCU state differs from long runtime qualification')

def validate(preparation,candidate):
    p,c=Path(preparation).resolve(),Path(candidate).resolve();f=json.loads((p/'oneboot-restore-host-freeze.json').read_text(encoding='utf-8'))
    if f['status']!='ONEBOOT_FULL_RESTORE_FROZEN':raise ValueError('One-boot writer is not frozen')
    for name,digest in f['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('One-boot writer source changed')
    for name,digest in f['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('One-boot qualification/evidence changed')
    m=json.loads((c/'manifest.json').read_text(encoding='utf-8'));q=json.loads((c/'native-qualification.json').read_text(encoding='utf-8'))
    controls=json.loads((p/'oneboot-native-controls-qualification.json').read_text(encoding='utf-8'));base,snapshot=validate_base(p,p/'table-restore-qualified-v2')
    if (c.parent!=p or m['product']!=PRODUCT or not m['storage_data_writes'] or m['rows']!=base['rows']
        or m['minimum_resume_index']!=0 or not m['start_only_at_zero'] or m['partial_pause_allowed'] or m['maximum_storage_write_calls']!=3744
        or m['snapshot_manifest_sha256']!=base['snapshot_manifest_sha256'] or m['unit_sha256']!=base['unit_sha256']
        or m['watchdog_control_writes'] or m['maximum_native_commit_age_ms']!=900000 or not m['native_deadline_latched_before_timer_wrap']
        or q['status']!='ONEBOOT_FIXED_RESTORE_NATIVE_PASSED' or q['case_count']!=41 or q['manifest_sha256']!=file_sha(c/'manifest.json')
        or controls['status']!='ONEBOOT_NATIVE_CONTROLS_PASSED' or controls['case_count']!=10
        or controls['manifest_sha256']!=file_sha(c/'manifest.json') or q['ELF_sha256']!=file_sha(c/'table-payload.elf')
        or controls['ELF_sha256']!=q['ELF_sha256'] or file_sha(c/'table-payload.bin')!=m['binary']['sha256']
        or file_sha(c/'fixed-table.bin')!=base['fixed_table_sha256']):raise ValueError('Unqualified or changed whole-image writer')
    for name,digest in m['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('One-boot native build source changed')
    for name,digest in m['generated_source_bindings'].items():
        if file_sha(c/'source'/name)!=digest:raise ValueError('Generated whole-image source changed')
    life=json.loads((p/f['runtime_session']/'result.json').read_text(encoding='utf-8'))
    if (life['status']!='READ_ONLY_1000_SECOND_DARWIN_RUNTIME_PASSED' or life['continuous_USB_seconds']<1000
        or life['storage_data_writes'] or life['watchdog_control_writes'] or life['automatic_retries'] or not life['USB_released']
        or not life['samples'] or any(v['counters']!=[0,0,0,0] or v['reloads']!=[10,10,10] for v in life['samples'])):
        raise ValueError('No successful matching 1000-second hardware runtime proof')
    prep=json.loads((p/'oneboot-restore-owner-preparation.json').read_text(encoding='utf-8'))
    if not prep['prepared_cold_camera'] or datetime.fromisoformat(prep['utc'])<=datetime.fromisoformat(life['finished_utc']):raise ValueError('Fresh one-boot cold preparation missing')
    if any(p.glob('oneboot-full-restore-session-*')):raise ValueError('A one-boot attempt exists; inspect it, never automatically replay')
    return m,snapshot,life['samples'][-1]

def transfer(device,p,c,m,snapshot,d,r,sent,qualified,clock=time.monotonic):
    state=query_state(device);same_state(state,qualified);r['MCU_reads']=[state];last_query=clock()
    manifest_and_start(device,(c/'fixed-table.bin').read_bytes());current=[]
    def finish():
        if not current:return
        g=compare_group(device,snapshot,current);r['groups'].append(g);r['independently_double_read_rows']+=len(current)
        durable_json(d/f'group-{current[0]["global_index"]:04d}.json',g);current.clear()
        print(f'FULL_PROGRESS {r["independently_double_read_rows"]}/3744 verified chunks; elapsed {clock()-sent:.1f}s',flush=True)
    with os.fdopen(open_exclusive(d/'write-journal.jsonl'),'w',encoding='utf-8',newline='\n') as journal:
        for i,row in enumerate(m['rows']):
            if i!=row['global_index']:raise ValueError('Whole-image row order differs')
            if clock()-sent>=840 or (d/'STOP').exists():raise TimeoutError('One-boot stage time/stop guard; no automatic resume')
            if current and row['dev']!=current[-1]['dev']:finish()
            if clock()-last_query>=4:
                state=query_state(device);same_state(state,qualified);r['MCU_reads'].append(state);last_query=clock()
            stage_fixed(device,0,i,i,source_data(snapshot,row))
            if clock()-sent>=880 or (d/'STOP').exists():raise TimeoutError('One-boot commit guard; staged data not committed')
            append_event(journal,dict(type='intent',index=i,dev=row['dev'],start=row['start'],sectors=row['sectors'],sha256=row['sha256']))
            r['storage_write_attempts']+=1
            if i==0:print('FULL_COMMITTING; one uninterrupted full image, no between-batch unplugging',flush=True)
            receipt=commit_fixed(device,0,i+1,i+1)
            append_event(journal,dict(type='receipt',index=i,native=receipt));r['confirmed_storage_write_calls']+=1;current.append(row)
            if len(current)==32:finish()
        finish();r['pause_receipt']=pause_fixed(device,0,3744,3744)
    r['journal_sha256']=file_sha(d/'write-journal.jsonl')

def run(preparation,candidate):
    p,c=Path(preparation).resolve(),Path(candidate).resolve();m,snapshot,qualified=validate(p,c)
    d=p/('oneboot-full-restore-session-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));d.mkdir()
    r=dict(status='PREPARING',started_utc=datetime.now(timezone.utc).isoformat(),candidate_manifest_sha256=file_sha(c/'manifest.json'),
        snapshot_manifest_sha256=m['snapshot_manifest_sha256'],storage_write_attempts=0,confirmed_storage_write_calls=0,
        independently_double_read_rows=0,groups=[],automatic_retries=0,cold_boots=1)
    durable_json(d/'run-start.json',dict(candidate_manifest_sha256=r['candidate_manifest_sha256'],source_manifest_sha256=r['snapshot_manifest_sha256']))
    print('PRIVATE_REPORT '+str(d),flush=True)
    try:
        with device_lock(default_state_dir()):
            import serial
            from serial.tools import list_ports
            ports=[v.device for v in list_ports.comports() if (v.vid,v.pid)==(0x2e8a,0x000a)]
            if len(ports)!=1:raise ValueError('Expected one fixed Pico')
            def pause(seconds):
                if (d/'STOP').exists():raise RuntimeError('Owner stopped before whole-image boot')
                time.sleep(seconds)
            with serial.Serial(ports[0],115200,timeout=5,write_timeout=5,exclusive=True) as stream:
                transmit(Pico(stream),boot_records((c/'table-payload.bin').read_bytes()),180,sleep=pause)
            sent=time.monotonic();r['RAM_stream_finished_utc']=datetime.now(timezone.utc).isoformat()
        print('WAITING_RAM_USB_ENUMERATION; remove breakout and connect camera data cable once',flush=True)
        with device_lock(default_state_dir()):
            import usb.core,usb.backend.libusb1
            backend=usb.backend.libusb1.get_backend(find_library=lambda _:str(LIBUSB))
            while True:
                found=list(usb.core.find(find_all=True,idVendor=0x18d1,idProduct=0x4ee0,backend=backend))
                if len(found)==1:break
                if len(found)>1 or time.monotonic()-sent>60 or (d/'STOP').exists():raise TimeoutError('Whole-image USB handoff stopped')
                time.sleep(.2)
            with connect(LIBUSB) as device:
                if query(device,'getvar:product')['okay']!=PRODUCT:raise ValueError('Wrong one-boot writer')
                live,ext=parse_full_info(query(device,'oem partition')['info'])
                if (live['cid_sha256']!=m['unit_sha256'] or live['cache_enabled'] or ext[171] or ext[173] or ext[174] or (ext[179]&0xf8)!=8):raise ValueError('Wrong unit/cache/protection')
                transfer(device,p,c,m,snapshot,d,r,sent,qualified)
        if any(r[k]!=3744 for k in ('storage_write_attempts','confirmed_storage_write_calls','independently_double_read_rows')):raise ValueError('Whole-image restoration incomplete')
        r.update(status='ONEBOOT_FULL_USER_AND_BOTH_BOOT_RESTORE_VERIFIED',USB_released=True,verified_written_bytes=1962934272,elapsed_since_records_seconds=time.monotonic()-sent)
        print(json.dumps({k:r[k] for k in ('status','verified_written_bytes','cold_boots','elapsed_since_records_seconds')}),flush=True)
    except BaseException as exc:r.update(status='STOPPED_NO_AUTOMATIC_RETRY',error=str(exc));raise
    finally:r['finished_utc']=datetime.now(timezone.utc).isoformat();durable_json(d/'result.json',r)

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--preparation',type=Path,required=True);a.add_argument('--candidate',type=Path,required=True);a.add_argument('--guide',action='store_true');a.add_argument('--execute',action='store_true');a.add_argument('--prepared-cold-camera',action='store_true');v=a.parse_args()
    if v.guide:
        validate(v.preparation,v.candidate)
        from prebattery_gate_guide import run as guide
        command=[sys.executable,'-X','utf8','-u','-B',str(Path(__file__)),'--preparation',str(v.preparation.resolve()),'--candidate',str(v.candidate.resolve()),'--execute','--prepared-cold-camera']
        guide(v.preparation,'单次整盘恢复（1872 MiB）',command,False)
    elif v.execute:
        if not v.prepared_cold_camera:a.error('Fresh owner cold preparation required')
        run(v.preparation,v.candidate)
    else:validate(v.preparation,v.candidate);print(json.dumps(dict(status='ONEBOOT_FULL_RESTORE_OFFLINE_VALIDATED',camera_access=False)))
