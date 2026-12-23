"""Offline closure of the explicit cold-drift repair, separate from initial writes."""
import hashlib,json
from datetime import datetime
from pathlib import Path
from prepare import ROOT,file_sha
from cold_drift_repair import PLAN,layout
from table_restore_session import validate as validate_writer
from full_restore_session import source_data
from w1_session import boot_records

def verify_records(plan,m,result,events):
    layout(plan,m);n=plan['maximum_storage_write_calls'];first,end=plan['first_index'],plan['last_index_exclusive']
    if (result['status']!='COLD_DRIFT_REPAIR_WRITTEN_AND_DOUBLE_READ' or result['storage_write_attempts']!=n
        or result['confirmed_storage_write_calls']!=n or result['independently_double_read_rows']!=n
        or result['verified_written_bytes']!=n*524288 or result['automatic_retries']
        or not all(result.get(k) for k in ('cold_before_image_double_read_match','guards_after_double_read_match','USB_released'))
        or len(events)!=2*n):raise ValueError('Unclosed drift repair')
    for j,row in enumerate(plan['rows']):
        intent,receipt=events[j*2:j*2+2];i=row['global_index']
        if intent!=dict(type='intent',index=i,dev=row['dev'],start=row['start'],sectors=row['sectors'],sha256=row['sha256']):raise ValueError('Repair intent differs')
        if receipt!=dict(type='receipt',index=i,native=dict(batch=0,next_index=i+1,storage_write_calls=j+1,status_code=0)):raise ValueError('Repair receipt differs')
    if result['pause_receipt']!=dict(batch=0,next_index=end,storage_write_calls=n,status_code=0):raise ValueError('Repair was not paused ready')
    group=result['group'];ordered=sorted(plan['rows'],key=lambda r:r['start'])
    if (group['row_indexes']!=list(range(first,end)) or group['dev']!=0 or group['start']!=ordered[0]['start']
        or group['sectors']!=n*1024 or not group['independent_double_read']):raise ValueError('Repair double-read range differs')
    activation=result['activation']
    if (len(activation)!=1 or not activation[0]['low_ready'] or not activation[0]['records_sent']
        or datetime.fromisoformat(activation[0]['board_confirmed_utc'])>=datetime.fromisoformat(activation[0]['stable_low_utc'])):
        raise ValueError('Board-first activation proof missing')

def inspect(preparation,directory):
    p,d=Path(preparation).resolve(),Path(directory).resolve()
    if d.parent!=p or {v.name for v in p.glob('full-drift-repair-session-*')}!={d.name}:raise ValueError('Ambiguous or unfinished repair attempts')
    freeze=json.loads((p/'cold-drift-repair-freeze.json').read_text(encoding='utf-8'))
    if freeze['status']!='COLD_DRIFT_REPAIR_FROZEN':raise ValueError('Repair freeze missing')
    for name,digest in freeze['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Repair source changed')
    for name,digest in freeze['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Repair evidence changed')
    m,snapshot=validate_writer(p,p/'table-restore-qualified-v2');plan=json.loads((p/PLAN).read_text(encoding='utf-8'))
    r=json.loads((d/'result.json').read_text(encoding='utf-8'));start=json.loads((d/'run-start.json').read_text(encoding='utf-8'))
    if r['plan_sha256']!=file_sha(p/PLAN) or start['plan_sha256']!=r['plan_sha256']:raise ValueError('Repair plan binding differs')
    if file_sha(d/'write-journal.jsonl')!=r['journal_sha256']:raise ValueError('Repair journal changed')
    events=[json.loads(s) for s in (d/'write-journal.jsonl').read_text(encoding='utf-8').splitlines()];verify_records(plan,m,r,events)
    if r['group']['sha256']!=hashlib.sha256(b''.join(source_data(snapshot,row) for row in sorted(plan['rows'],key=lambda v:v['start']))).hexdigest():raise ValueError('Repair double-read source differs')
    if r['activation'][0]['records_sent']!=len(boot_records((p/'table-restore-qualified-v2/table-payload.bin').read_bytes())):raise ValueError('Repair record stream incomplete')
    return dict(status='COLD_DRIFT_REPAIR_OFFLINE_AUDIT_PASSED',camera_access=False,repair_directory=d.name,
        confirmed_storage_write_calls=plan['maximum_storage_write_calls'],verified_written_bytes=r['verified_written_bytes'],
        finished_utc=r['finished_utc'],result_sha256=file_sha(d/'result.json'),journal_sha256=r['journal_sha256'],plan_sha256=file_sha(p/PLAN))
