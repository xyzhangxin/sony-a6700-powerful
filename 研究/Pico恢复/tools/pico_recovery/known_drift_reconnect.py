"""Deliberate full-source restoration of a fully observed, closed-write drift.

The original one-boot attempt guard remains unchanged. This distinct sealed plan
requires its completed journal, a later full cold image, and exact live before
images before calling the already qualified, unchanged whole-image transfer.
"""
import argparse,hashlib,json,os,sys,time
from datetime import datetime,timezone
from pathlib import Path
from prepare import ROOT,file_sha,save_json
from w1_session import durable_json,device_lock,default_state_dir,LIBUSB,Pico,boot_records,connect,query,read_region
from full_backup_session import validate_snapshot,parse_full_info
from audit_oneboot_restore import inspect,verify_records
from oneboot_restore_session import transfer,same_state
from darwin_fixed_query import query_state
from prebattery_gate import transmit
from build_oneboot_restore import PRODUCT
from prebattery_full_read import compare_chunk_files

SOURCE='full-three-backup-session-20261123T171120628896Z'
PRIOR='oneboot-full-restore-session-20261124T134746009647Z'
COLD='oneboot-full-verify-session-20261124T144325984206Z'
PLAN='known-drift-full-restore-plan.json'
PREFIX='full-known-drift-reconnect-session-'
EXPECTED_CHANGED=[2623,2627,2631,2640,2644,2648,3657,3658,3659,3660,3662,3663,3664]


def load(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def utc():return datetime.now(timezone.utc).isoformat()


def check_comparison(source,cold,proof):
    if (proof['status']!='FULL_COLD_COMPARE_DIFFERENCES_FOUND' or proof['compared_bytes']!=1962934272
        or not proof['literal_byte_comparison_complete'] or proof['storage_data_writes'] or proof['watchdog_control_writes']
        or proof['cold_boots']!=1 or not proof['USB_released'] or len(proof['chunks'])!=119
        or proof['reference_manifest_sha256']!=file_sha(source/'manifest.json')
        or proof['cold_acquisition_manifest_sha256']!=file_sha(cold/'manifest.json')
        or not all(v['double_read_match'] and v['stored_file_verified'] for v in proof['chunks'])
        or len(proof['changed_chunks'])!=4 or any(v['target']!='nflasha' for v in proof['changed_chunks'])):
        raise ValueError('A complete independent full cold difference proof is required')
    owner=load(cold/'owner-cold-read-observation.json')
    if not owner['prepared_cold_camera'] or not owner['no_normal_OS_during_or_after_cold_read']:
        raise ValueError('Cold image ownership/normal-boot observation missing')


def discover(p,m):
    source,cold=p/SOURCE,p/COLD;proof=load(cold/'final-cold-comparison.json')
    check_comparison(source,cold,proof)
    ref=validate_snapshot(source,proof['identity']);actual=validate_snapshot(cold,proof['identity'])
    if compare_chunk_files(source,cold,ref,actual)['changed_chunks']!=proof['changed_chunks']:
        raise ValueError('Saved full cold comparison does not match its raw bytes')
    sectors=[]
    for item in proof['changed_chunks']:
        name=f"{item['target']}-{item['start_sector']:08x}-{item['sectors']:08x}.raw"
        a=(source/name).read_bytes();b=(cold/name).read_bytes()
        sectors.extend(item['start_sector']+i//512 for i in range(0,len(a),512) if a[i:i+512]!=b[i:i+512])
    changed=sorted({3727-i//1024 for i in sectors})
    if len(sectors)!=109 or changed!=EXPECTED_CHANGED:raise ValueError('Drift is outside this specific reviewed observation')
    keys={(v['target'],v['start_sector'],v['sectors']) for v in proof['changed_chunks']}
    # Include both boot images and partition table as identity/layout guards.
    selected=[v for v in actual['chunks'] if (v['target'],v['start_sector'],v['sectors']) in keys
              or v['target']!='nflasha' or v['start_sector']==0]
    if len(selected)!=7:raise ValueError('Before-image guard coverage differs')
    return proof,selected,changed


def prepare(p):
    p=Path(p).resolve();prior=inspect(p,p/PRIOR);c=p/'oneboot-restore-candidate';m=load(c/'manifest.json')
    proof,observed,changed=discover(p,m)
    if datetime.fromisoformat(proof['started_utc'])<=datetime.fromisoformat(prior['finished_utc']):
        raise ValueError('Difference proof predates the completed writer')
    evidence=[p/PRIOR/'result.json',p/PRIOR/'run-start.json',p/PRIOR/'write-journal.jsonl',
              p/COLD/'manifest.json',p/COLD/'final-cold-comparison.json',p/COLD/'owner-cold-read-observation.json',
              p/SOURCE/'manifest.json',c/'manifest.json',c/'table-payload.bin',c/'table-payload.elf',c/'fixed-table.bin',
              p/'oneboot-restore-host-freeze.json',p/'oneboot-verify-host-freeze.json']
    plan=dict(schema='d6700/known-closed-drift-full-restore/1',created_utc=utc(),source_snapshot=SOURCE,
              prior_closed_write=PRIOR,observed_cold_image=COLD,native_candidate=c.name,
              storage_scope_bytes=1962934272,maximum_storage_write_calls=3744,start_index=0,end_index_exclusive=3744,
              changed_rows=changed,changed_sectors=109,before_images=observed,automatic_retries=0,
              qualified_state=dict(counters=[0]*4,reloads=[10]*3),
              evidence_bindings={str(v.relative_to(p)):file_sha(v) for v in evidence})
    save_json(p/PLAN,plan)
    print(json.dumps(dict(status='KNOWN_DRIFT_FULL_PLAN_PREPARED',changed_rows=len(changed),camera_access=False)))


def check_plan(p,plan):
    if (plan['schema']!='d6700/known-closed-drift-full-restore/1' or plan['source_snapshot']!=SOURCE
        or plan['prior_closed_write']!=PRIOR or plan['observed_cold_image']!=COLD
        or plan['native_candidate']!='oneboot-restore-candidate' or plan['start_index']!=0
        or plan['end_index_exclusive']!=3744 or plan['maximum_storage_write_calls']!=3744
        or plan['storage_scope_bytes']!=1962934272 or plan['automatic_retries']
        or plan['changed_rows']!=EXPECTED_CHANGED or plan['changed_sectors']!=109
        or plan['qualified_state']!=dict(counters=[0]*4,reloads=[10]*3)):
        raise ValueError('This is not the sealed known-drift full-image plan')
    for name,digest in plan['evidence_bindings'].items():
        path=(p/name).resolve()
        if not path.is_relative_to(p) or file_sha(path)!=digest:raise ValueError('Known-drift evidence changed')
    prior=inspect(p,p/PRIOR);m=load(p/'oneboot-restore-candidate/manifest.json')
    proof,observed,changed=discover(p,m)
    if observed!=plan['before_images'] or changed!=plan['changed_rows']:raise ValueError('Before-image scope changed')
    return m,p/SOURCE,prior


def check_freeze(p):
    from prearm_reconnect_proof import validate_reconnect
    validate_reconnect(p)
    f=load(p/'known-drift-full-restore-freeze.json')
    if f['status']!='KNOWN_DRIFT_FULL_WORKFLOW_FROZEN':raise ValueError('Workflow is not frozen')
    for name,digest in f['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Known-drift host source changed')
    for name,digest in f['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Known-drift host qualification changed')


def check_fresh_owner(p,after):
    owner=load(p/'known-drift-full-owner-preparation.json')
    if (not owner['prepared_cold_camera'] or not owner['no_normal_OS_during_or_after_cold_read']
        or datetime.fromisoformat(owner['utc'])<=datetime.fromisoformat(after)):
        raise ValueError('Fresh owner cold preparation is required')


def refuse_replay(p):
    if any(p.glob(PREFIX+'*')):raise ValueError('A known-drift attempt exists; inspect its journal, never replay automatically')


def validate(p):
    p=Path(p).resolve();check_freeze(p);plan=load(p/PLAN);m,snapshot,_=check_plan(p,plan)
    check_fresh_owner(p,load(p/COLD/'final-cold-comparison.json')['finished_utc']);refuse_replay(p)
    return plan,m,snapshot


def preflight(device,plan,report,d,sent,clock=time.monotonic):
    report['live_before_images']=[]
    for index,row in enumerate(plan['before_images']):
        if clock()-sent>=110 or (d/'STOP').exists():raise TimeoutError('No write after before-image time/stop guard')
        same_state(query_state(device),plan['qualified_state'])
        a=read_region(device,row['target'],row['start_sector'],row['sectors'])
        b=read_region(device,row['target'],row['start_sector'],row['sectors'])
        if a!=b or len(a)!=row['sectors']*512 or hashlib.sha256(a).hexdigest()!=row['sha256']:
            raise ValueError('Live before image differs; no storage write is allowed')
        report['live_before_images'].append(dict(row,live_double_read_match=True))
        print(f'PREFLIGHT_PROGRESS {index+1}/7 exact before-images and guards matched',flush=True)
    report['live_before_images_verified']=True


def run(p):
    p=Path(p).resolve();plan,m,snapshot=validate(p);c=p/plan['native_candidate']
    d=p/(PREFIX+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));d.mkdir()
    r=dict(status='PREPARING',started_utc=utc(),plan_sha256=file_sha(p/PLAN),candidate_manifest_sha256=file_sha(c/'manifest.json'),
           snapshot_manifest_sha256=m['snapshot_manifest_sha256'],storage_write_attempts=0,confirmed_storage_write_calls=0,
           independently_double_read_rows=0,groups=[],automatic_retries=0,cold_boots=1)
    durable_json(d/'run-start.json',dict(plan_sha256=r['plan_sha256'],candidate_manifest_sha256=r['candidate_manifest_sha256'],source_manifest_sha256=r['snapshot_manifest_sha256']))
    print('PRIVATE_REPORT '+str(d),flush=True)
    try:
        with device_lock(default_state_dir()):
            import serial
            from serial.tools import list_ports
            ports=[v.device for v in list_ports.comports() if (v.vid,v.pid)==(0x2e8a,0x000a)]
            if len(ports)!=1:raise ValueError('Expected one fixed Pico')
            def pause(seconds):
                if (d/'STOP').exists():raise RuntimeError('Owner stopped before boot')
                time.sleep(seconds)
            with serial.Serial(ports[0],115200,timeout=5,write_timeout=5,exclusive=True) as stream:
                transmit(Pico(stream),boot_records((c/'table-payload.bin').read_bytes()),180,sleep=pause)
            sent=time.monotonic();r['RAM_stream_finished_utc']=utc()
        print('WAITING_RAM_USB_ENUMERATION; remove whole breakout, attach second data cable',flush=True)
        with device_lock(default_state_dir()):
            import usb.core,usb.backend.libusb1
            backend=usb.backend.libusb1.get_backend(find_library=lambda _:str(LIBUSB))
            while True:
                found=list(usb.core.find(find_all=True,idVendor=0x18d1,idProduct=0x4ee0,backend=backend))
                if len(found)==1:break
                if len(found)>1 or time.monotonic()-sent>60 or (d/'STOP').exists():raise TimeoutError('Known-drift USB handoff stopped')
                time.sleep(.2)
            with connect(LIBUSB) as device:
                if query(device,'getvar:product')['okay']!=PRODUCT:raise ValueError('Wrong qualified one-boot writer')
                live,ext=parse_full_info(query(device,'oem partition')['info'])
                if (live['cid_sha256']!=m['unit_sha256'] or live['cache_enabled'] or live['user_capacity_sectors']!=3817472
                    or live['boot_partition_bytes']!=4194304 or ext[171] or ext[173] or ext[174] or (ext[179]&0xf8)!=8):
                    raise ValueError('Wrong unit/cache/protection')
                preflight(device,plan,r,d,sent)
                transfer(device,p,c,m,snapshot,d,r,sent,plan['qualified_state'])
        if any(r[k]!=3744 for k in ('storage_write_attempts','confirmed_storage_write_calls','independently_double_read_rows')):
            raise ValueError('Whole-image restoration incomplete')
        r.update(status='ONEBOOT_FULL_USER_AND_BOTH_BOOT_RESTORE_VERIFIED',USB_released=True,verified_written_bytes=1962934272,
                 elapsed_since_records_seconds=time.monotonic()-sent)
        print('WRITE_USB_RELEASED; OFF and disconnect now',flush=True)
        print(json.dumps({k:r[k] for k in ('status','verified_written_bytes','cold_boots','elapsed_since_records_seconds')}),flush=True)
    except BaseException as exc:r.update(status='STOPPED_NO_AUTOMATIC_RETRY',error=str(exc));raise
    finally:r['finished_utc']=utc();durable_json(d/'result.json',r)


def audit(p,d):
    p,d=Path(p).resolve(),Path(d).resolve();check_freeze(p);plan=load(p/PLAN);m,snapshot,prior=check_plan(p,plan)
    if d.parent!=p or {x.name for x in p.glob(PREFIX+'*')}!={d.name}:raise ValueError('Ambiguous known-drift write attempts')
    r=load(d/'result.json');start=load(d/'run-start.json')
    if (r['plan_sha256']!=file_sha(p/PLAN) or start['plan_sha256']!=r['plan_sha256']
        or r['candidate_manifest_sha256']!=file_sha(p/'oneboot-restore-candidate/manifest.json')
        or start['candidate_manifest_sha256']!=r['candidate_manifest_sha256']
        or r['snapshot_manifest_sha256']!=m['snapshot_manifest_sha256']
        or start['source_manifest_sha256']!=r['snapshot_manifest_sha256']
        or r['journal_sha256']!=file_sha(d/'write-journal.jsonl')
        or not r['live_before_images_verified']
        or r['live_before_images']!=[dict(x,live_double_read_match=True) for x in plan['before_images']]):
        raise ValueError('Known-drift write evidence differs')
    events=[json.loads(v) for v in (d/'write-journal.jsonl').read_text(encoding='utf-8').splitlines()]
    verify_records(m,r,events)
    from full_restore_session import source_data
    for group in r['groups']:
        ids=group['row_indexes'];rows=[m['rows'][i] for i in ids];ordered=sorted(rows,key=lambda v:v['start'])
        if (not ids or len(ids)>32 or len({v['dev'] for v in rows})!=1 or not group['independent_double_read']
            or group['dev']!=ordered[0]['dev'] or group['start']!=ordered[0]['start'] or group['sectors']!=len(ids)*1024
            or any(b['start']!=a['start']+1024 for a,b in zip(ordered,ordered[1:]))
            or group['sha256']!=hashlib.sha256(b''.join(source_data(snapshot,row) for row in ordered)).hexdigest()
            or load(d/f'group-{ids[0]:04d}.json')!=group):raise ValueError('Known-drift double-read group differs')
    return dict(status='KNOWN_DRIFT_SINGLE_BOOT_FULL_WRITE_AUDITED',directory=d.name,confirmed_storage_write_calls=3744,
                verified_written_bytes=1962934272,cold_boots=1,automatic_retries=0,finished_utc=r['finished_utc'],
                elapsed_since_records_seconds=r['elapsed_since_records_seconds'],prior_closed_write=PRIOR,
                result_sha256=file_sha(d/'result.json'),journal_sha256=r['journal_sha256'],plan_sha256=r['plan_sha256'])


if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--preparation',type=Path,required=True)
    a.add_argument('--prepare',action='store_true');a.add_argument('--guide',action='store_true');a.add_argument('--execute',action='store_true')
    a.add_argument('--prepared-cold-camera',action='store_true');a.add_argument('--audit',type=Path);v=a.parse_args()
    if v.prepare:prepare(v.preparation)
    elif v.audit:print(json.dumps(audit(v.preparation,v.audit)))
    elif v.guide:
        validate(v.preparation)
        from prebattery_full_read_guide import run as guide
        command=[sys.executable,'-X','utf8','-u','-B',str(Path(__file__)),'--preparation',str(v.preparation.resolve()),'--execute','--prepared-cold-camera']
        guide(v.preparation,'连续完整恢复（原程序与原备份）',command,False)
    elif v.execute:
        if not v.prepared_cold_camera:a.error('Fresh cold preparation required')
        run(v.preparation)
    else:validate(v.preparation);print(json.dumps(dict(status='KNOWN_DRIFT_FULL_PLAN_VALIDATED',camera_access=False)))
