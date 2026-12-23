"""Tamper and omission rejection using the actual completed one-boot journal."""
import argparse,copy,json
from pathlib import Path
from audit_oneboot_restore import inspect,verify_records
from prepare import save_json,file_sha

def main(preparation,writer,output):
    p,d=Path(preparation).resolve(),Path(writer).resolve();proof=inspect(p,d);cases=['actual_oneboot_full_write_audited']
    m=json.loads((p/'oneboot-restore-candidate/manifest.json').read_text(encoding='utf-8'));r=json.loads((d/'result.json').read_text(encoding='utf-8'))
    events=[json.loads(s) for s in (d/'write-journal.jsonl').read_text(encoding='utf-8').splitlines()]
    for key,value in [('storage_write_attempts',3743),('confirmed_storage_write_calls',3743),('independently_double_read_rows',3743),('cold_boots',2),('automatic_retries',1),('pause_receipt',{}),('MCU_reads',[]),('groups',[])]:
        bad=copy.deepcopy(r);bad[key]=value
        try:verify_records(m,bad,events)
        except ValueError:pass
        else:raise AssertionError('Accepted '+key)
        cases.append('reject_'+key)
    for mode in ('missing_receipt','wrong_target','wrong_native_count'):
        bad=copy.deepcopy(events)
        if mode=='missing_receipt':bad.pop()
        elif mode=='wrong_target':bad[0]['start']+=1
        else:bad[-1]['native']['storage_write_calls']-=1
        try:verify_records(m,r,bad)
        except ValueError:pass
        else:raise AssertionError('Accepted '+mode)
        cases.append('reject_'+mode)
    save_json(output,dict(status='ONEBOOT_WRITE_AUDIT_QUALIFICATION_PASSED',case_count=len(cases),cases=cases,camera_access=False,physical_storage_writes=0,
        audit_source_sha256=file_sha(Path(__file__).with_name('audit_oneboot_restore.py')),test_source_sha256=file_sha(Path(__file__)),actual_write_audit=proof))
    print(json.dumps(dict(status='ONEBOOT_WRITE_AUDIT_QUALIFICATION_PASSED',case_count=len(cases))))

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--preparation',type=Path,required=True);a.add_argument('--writer-session',type=Path,required=True);a.add_argument('--output',type=Path,required=True);v=a.parse_args();main(v.preparation,v.writer_session,v.output)
