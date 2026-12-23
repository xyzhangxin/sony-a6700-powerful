"""Reject any reconnect history that might have reached RAM or storage."""
import argparse,copy,json
from pathlib import Path
from prepare import file_sha,save_json
import prearm_reconnect_proof as host


def main(p,out):
    p=Path(p);d=p/host.FAILED;r=json.loads((d/'result.json').read_text(encoding='utf-8'));start=json.loads((d/'run-start.json').read_text(encoding='utf-8'))
    host.check_result(r,start);cases=['actual_pre_ARM_no_Pico_failure']
    for key,value in [('status','OTHER'),('error','timeout'),('storage_write_attempts',1),('confirmed_storage_write_calls',1),
                      ('independently_double_read_rows',1),('RAM_stream_finished_utc',r['started_utc']),
                      ('live_before_images',[{}]),('MCU_reads',[{}]),('groups',[{}]),('plan_sha256','other'),
                      ('candidate_manifest_sha256','other'),('snapshot_manifest_sha256','other'),
                      ('finished_utc','2026-11-25T00:00:00+00:00')]:
        bad=copy.deepcopy(r);bad[key]=value
        try:host.check_result(bad,start)
        except ValueError:cases.append('reject_'+key)
        else:raise AssertionError('Accepted possible activity '+key)
    result=dict(status='PREARM_ONLY_RECONNECT_QUALIFICATION_PASSED',case_count=len(cases),cases=cases,camera_access=False,
                physical_storage_writes=0,proof_source_sha256=file_sha(Path(host.__file__)),test_source_sha256=file_sha(Path(__file__)),
                failed_result_sha256=file_sha(d/'result.json'),failed_start_sha256=file_sha(d/'run-start.json'))
    save_json(out,result);print(json.dumps(dict(status=result['status'],case_count=len(cases))))


if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--preparation',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    v=a.parse_args();main(v.preparation,v.output)
