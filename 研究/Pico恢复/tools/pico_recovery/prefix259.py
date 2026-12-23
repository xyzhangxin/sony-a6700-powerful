"""Prove and preserve the 259 already committed, independently verified rows."""
import json,hashlib
from pathlib import Path
from prepare import file_sha,save_json
from prefix99 import validate_prefix
from full_fast_session import validate_package
from full_restore_session import source_data
FAST_SESSION='full-fast-restore-session-20261123T181122813144Z'
def validate(preparation,create=False):
    p=Path(preparation).resolve();old,snapshot,old_rows,audit=validate_prefix(p)
    plan,snapshot,batches,_=validate_package(p,p/'full-fast-candidate',False)
    rows=[row for _,b in batches for row in b['rows']];d=p/FAST_SESSION
    report=json.loads((d/'result.json').read_text(encoding='utf-8'))
    if (report['status']!='STOPPED_NO_AUTOMATIC_RETRY' or report['storage_write_attempts']!=160
        or report['confirmed_storage_write_calls']!=160 or report['independently_double_read_rows']!=160
        or report['verified_written_bytes']!=160*512*1024 or len(report['boots'])!=1):raise ValueError('Uncertain completed second prefix')
    boot=report['boots'][0]
    if (boot['batch']!=0 or boot['first_index']!=99 or boot['next_index']!=259 or boot['confirmed_write_calls']!=160):raise ValueError('Second prefix boot changed')
    digest=file_sha(p/'full-fast-candidate/plan.json');prefix='full-fast-intent-'+digest[:16]+'-'
    if {f.name for f in p.glob(prefix+'*.json')}!={prefix+f'{i:04d}.json' for i in range(99,259)}:raise ValueError('Unexpected fast intents')
    evidence=[d/'result.json',p/'full-fast-host-freeze.json',p/'full-slow-prefix-audit.json']
    for i in range(99,259):
        row=rows[i];ip=p/(prefix+f'{i:04d}.json');np=d/f'native-{i:04d}.json'
        intent=json.loads(ip.read_text(encoding='utf-8'));native=json.loads(np.read_text(encoding='utf-8'))
        if (intent['session']!=d.name or intent['plan_sha256']!=digest or intent['global_index']!=i or intent['index']!=i
            or intent['dev']!=row['dev'] or intent['start_sector']!=row['start'] or intent['source_sha256']!=row['sha256']
            or intent['sectors']!=1024 or intent['maximum_storage_write_commands']!=1 or intent['automatic_retries']
            or native!=dict(batch=0,next_index=i+1,storage_write_calls=i-98,status_code=0)):raise ValueError('Second prefix receipt/intent differs')
        evidence.extend([ip,np])
    ids=[]
    for g in report['groups']:
        selected=sorted((rows[i] for i in g['row_indexes']),key=lambda row:row['start']);h=hashlib.sha256();cursor=selected[0]['start']
        for row in selected:
            if row['dev']!=0 or row['start']!=cursor:raise ValueError('Prefix group gap/overlap')
            h.update(source_data(snapshot,row));cursor+=row['sectors']
        if (not g['independent_double_read'] or g['sha256']!=h.hexdigest() or g['start']!=selected[0]['start']
            or g['sectors']!=cursor-selected[0]['start']):raise ValueError('Prefix group source changed')
        gp=d/f'group-{g["row_indexes"][0]:04d}.json'
        if json.loads(gp.read_text(encoding='utf-8'))!=g:raise ValueError('Saved prefix group changed')
        evidence.append(gp);ids.extend(g['row_indexes'])
    if ids!=list(range(99,259)):raise ValueError('Second prefix group coverage differs')
    result=dict(status='PREFIX259_HOST_VERIFIED_COLD_CHECK_PENDING',prefix_rows=259,prefix_bytes=259*512*1024,
        snapshot_directory=snapshot.name,snapshot_manifest_sha256=old['snapshot_manifest_sha256'],unit_sha256=old['unit_sha256'],
        original_plan_sha256=audit['plan_sha256'],prefix99_rows=99,prefix160_rows=160,
        evidence_sha256={str(f.relative_to(p)):file_sha(f) for f in evidence})
    path=p/'full-prefix259-audit.json'
    if create:save_json(path,result)
    elif json.loads(path.read_text(encoding='utf-8'))!=result:raise ValueError('Prefix259 evidence changed')
    return old,snapshot,rows,result
