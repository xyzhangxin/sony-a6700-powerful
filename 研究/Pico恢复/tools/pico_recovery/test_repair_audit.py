"""Reject tampering and incomplete receipts in actual repair evidence."""
import argparse,copy,json
from pathlib import Path
from audit_drift_repair import inspect,verify_records
from prepare import save_json,file_sha

def main(preparation,directory,output):
    p,d=Path(preparation).resolve(),Path(directory).resolve();proof=inspect(p,d);cases=['actual_repair_audit_passed']
    plan=json.loads((p/'cold-drift-repair-plan.json').read_text(encoding='utf-8'));m=json.loads((p/'table-restore-qualified-v2/manifest.json').read_text(encoding='utf-8'))
    r=json.loads((d/'result.json').read_text(encoding='utf-8'));events=[json.loads(v) for v in (d/'write-journal.jsonl').read_text(encoding='utf-8').splitlines()]
    for key,value in [('storage_write_attempts',27),('confirmed_storage_write_calls',25),('independently_double_read_rows',25),('guards_after_double_read_match',False),('cold_before_image_double_read_match',False),('pause_receipt',{}),('automatic_retries',1),('activation',[])]:
        bad=copy.deepcopy(r);bad[key]=value
        try:verify_records(plan,m,bad,events)
        except ValueError:pass
        else:raise AssertionError('Accepted '+key)
        cases.append('reject_'+key)
    for kind in ('missing_receipt','wrong_target','wrong_counter'):
        bad=copy.deepcopy(events)
        if kind=='missing_receipt':bad.pop()
        elif kind=='wrong_target':bad[0]['start']+=1
        else:bad[1]['native']['next_index']+=1
        try:verify_records(plan,m,r,bad)
        except ValueError:pass
        else:raise AssertionError('Accepted '+kind)
        cases.append('reject_'+kind)
    save_json(output,dict(status='REPAIR_CLOSEOUT_QUALIFICATION_PASSED',case_count=len(cases),cases=cases,camera_access=False,physical_storage_writes=0,
        audit_source_sha256=file_sha(Path(__file__).with_name('audit_drift_repair.py')),test_source_sha256=file_sha(Path(__file__)),repair_audit=proof))
    print(json.dumps(dict(status='REPAIR_CLOSEOUT_QUALIFICATION_PASSED',case_count=len(cases))))

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--preparation',type=Path,required=True);a.add_argument('--repair-session',type=Path,required=True);a.add_argument('--output',type=Path,required=True);v=a.parse_args();main(v.preparation,v.repair_session,v.output)
