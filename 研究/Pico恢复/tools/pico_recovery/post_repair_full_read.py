"""Fresh three-boot full reader guarded by the completed drift-repair evidence."""
import argparse,json,sys
from datetime import datetime,timezone
from pathlib import Path
from prepare import ROOT,file_sha
from w1_session import durable_json
from audit_drift_repair import inspect
import prebattery_full_read as base

def validate(preparation,repair):
    p,d=Path(preparation).resolve(),Path(repair).resolve();f=json.loads((p/'post-repair-full-read-freeze.json').read_text(encoding='utf-8'))
    if f['status']!='POST_REPAIR_FULL_READ_FROZEN' or d.name!=f['repair_directory']:raise ValueError('Wrong post-repair read scope')
    for name,digest in f['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Post-repair read source changed')
    for name,digest in f['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Post-repair read evidence changed')
    proof=inspect(p,d);prep=json.loads((p/'post-repair-full-read-owner-preparation.json').read_text(encoding='utf-8'))
    if (not prep['prepared_cold_camera'] or not prep['no_normal_OS_since_repair']
        or datetime.fromisoformat(prep['utc'])<=datetime.fromisoformat(proof['finished_utc'])):raise ValueError('Fresh post-repair cold preparation missing')
    return proof

def execute(preparation,repair):
    p=Path(preparation).resolve();proof=validate(p,repair);known={d.name for d in p.glob('full-three-backup-session-*')}
    result=dict(started_utc=datetime.now(timezone.utc).isoformat(),repair_audit=proof,completed=False,storage_data_writes=0)
    try:
        base.execute(p,p/'full-read-candidate')
        created=[d for d in p.glob('full-three-backup-session-*') if d.name not in known]
        if len(created)!=1:raise ValueError('Ambiguous post-repair cold image')
        c=json.loads((created[0]/'final-cold-comparison.json').read_text(encoding='utf-8'))
        if c['status']!='FULL_COLD_COMPARE_COMPLETE' or datetime.fromisoformat(c['started_utc'])<=datetime.fromisoformat(proof['finished_utc']):raise ValueError('No complete full cold comparison after repair')
        result.update(completed=True,status='POST_REPAIR_FULL_COLD_COMPARISON_PASSED',cold_acquisition=created[0].name)
        print(json.dumps(dict(status=result['status'],compared_bytes=c['compared_bytes'],storage_data_writes=0)),flush=True)
    except BaseException as exc:result.update(status='STOPPED_NO_AUTOMATIC_RETRY',error=str(exc));raise
    finally:
        result['finished_utc']=datetime.now(timezone.utc).isoformat();durable_json(p/('post-repair-full-read-execution-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json'),result)

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--preparation',type=Path,required=True);a.add_argument('--repair-session',type=Path,required=True);a.add_argument('--guide',action='store_true');a.add_argument('--execute',action='store_true');a.add_argument('--prepared-cold-camera',action='store_true');v=a.parse_args()
    if v.guide:
        validate(v.preparation,v.repair_session)
        from prebattery_full_read_guide import run
        command=[sys.executable,'-X','utf8','-u','-B',str(Path(__file__)),'--preparation',str(v.preparation.resolve()),'--repair-session',str(v.repair_session.resolve()),'--execute','--prepared-cold-camera']
        run(v.preparation,'差异修复后全量冷启动核验（三批）',command,True)
    elif v.execute:
        if not v.prepared_cold_camera:a.error('Fresh owner cold preparation required')
        execute(v.preparation,v.repair_session)
    else:print(json.dumps(validate(v.preparation,v.repair_session)))
