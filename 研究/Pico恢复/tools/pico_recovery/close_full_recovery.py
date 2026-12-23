"""Final local audit including the initial full pass and explicit drift repair."""
import argparse,json
from datetime import datetime,timezone
from pathlib import Path
from prepare import ROOT,file_sha
from w1_session import durable_json
from audit_drift_repair import inspect
from audit_table_recovery import audit as initial_chain_audit,cold_manifest

def run(preparation,repair,cold,output):
    p,d,cold,output=map(lambda v:Path(v).resolve(),(preparation,repair,cold,output))
    if output.parent!=p or cold.parent!=p:raise ValueError('Closeout paths outside preparation')
    f=json.loads((p/'cold-closeout-host-freeze.json').read_text(encoding='utf-8'))
    for name,digest in f['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Qualified cold auditor source changed')
    for name,digest in f['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Qualified cold auditor evidence changed')
    repair_proof=inspect(p,d);c,_=cold_manifest(cold)
    if (c['status']!='FULL_COLD_COMPARE_COMPLETE' or not c['literal_byte_comparison_complete']
        or c['changed_chunks'] or datetime.fromisoformat(c['started_utc'])<=datetime.fromisoformat(repair_proof['finished_utc'])):
        raise ValueError('Independent full cold image does not follow the last storage repair')
    base=p/('full-initial-pass-final-audit-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json')
    initial_chain_audit(p,p/'table-restore-qualified-v2',p/'full-table-restore-session-20261124T123648753115Z',base,cold)
    r=json.loads(base.read_text(encoding='utf-8'))
    if r['status']!='FULL_USER_AND_BOTH_BOOT_RESTORE_COLD_COMPARE_AND_NORMAL_ACCEPTANCE_PASSED':raise ValueError('Base full recovery did not pass')
    calls=repair_proof['confirmed_storage_write_calls'];extra_bytes=repair_proof['verified_written_bytes']
    r.update(status='FULL_RECOVERY_AND_DRIFT_REPAIR_COLD_COMPARE_AND_NORMAL_ACCEPTANCE_PASSED',
        audited_utc=datetime.now(timezone.utc).isoformat(),initial_full_restore_write_calls=3744,
        additional_drift_repair_write_calls=calls,full_restore_and_repair_write_calls=3744+calls,
        raw_unique_scope_bytes=1962934272,total_bytes_written_including_drift_repair=1962934272+extra_bytes,
        drift_repair=repair_proof,final_full_cold_read_after_last_storage_write=True,literal_all_byte_comparison=True,
        historical_normal_OS_drift_found_and_repaired=True,automatic_write_retries=0,
        failed_normal_boot_recovery_verified=False,RPMB_restored=False,other_independent_flash_restored=False)
    evidence=[base,d/'result.json',d/'run-start.json',d/'write-journal.jsonl',p/'cold-drift-repair-plan.json',
        p/'cold-drift-repair-freeze.json',p/'cold-drift-repair-host-qualification.json',p/'repair-closeout-qualification.json',
        p/'post-repair-full-read-freeze.json',p/'post-repair-full-read-owner-preparation.json',p/'cold-closeout-host-freeze.json']
    r['evidence_sha256'].update({str(v.relative_to(p)):file_sha(v) for v in evidence})
    r['closeout_source_sha256']=file_sha(Path(__file__))
    durable_json(output,r)
    print(json.dumps({k:r[k] for k in ('status','raw_unique_scope_bytes','full_restore_and_repair_write_calls','final_full_cold_read_after_last_storage_write','owner_normal_camera_acceptance')}),flush=True)

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--preparation',type=Path,required=True);a.add_argument('--repair-session',type=Path,required=True);a.add_argument('--cold',type=Path,required=True);a.add_argument('--output',type=Path,required=True);v=a.parse_args();run(v.preparation,v.repair_session,v.cold,v.output)
