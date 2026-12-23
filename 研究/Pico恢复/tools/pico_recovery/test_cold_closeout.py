"""Reject altered acquisition metadata and incomplete comparison proofs."""
import argparse,copy,json,tempfile
from pathlib import Path
from audit_table_recovery import cold_manifest
from prepare import save_json,file_sha

def main(output):
    cases=[]
    with tempfile.TemporaryDirectory(prefix='a6700-cold-closeout-test-') as tmp:
        d=Path(tmp);manifest=d/'manifest.json';proof=d/'final-cold-comparison.json'
        base=dict(status='FULL_PHYSICAL_BACKUP_COMPLETE',storage_data_writes=0,chunks=[dict(file='sample.raw',sha256='fixture')],
            identity=dict(cid_sha256='fixture'),started_utc='2026-11-24T00:00:00+00:00',independent_all_byte_comparison_complete=False)
        manifest.write_text(json.dumps(base),encoding='utf-8');assert cold_manifest(d)==(base,[]);cases.append('legacy_manifest_retained')
        good=copy.deepcopy(base);good.update(status='FULL_COLD_COMPARE_COMPLETE',independent_all_byte_comparison_complete=True,
            cold_acquisition_manifest_sha256=file_sha(manifest),literal_byte_comparison_complete=True,compared_bytes=1962934272,changed_chunks=[])
        proof.write_text(json.dumps(good),encoding='utf-8');assert cold_manifest(d)[0]==good;cases.append('bound_complete_comparison')
        changes=[('stale_acquisition_binding','cold_acquisition_manifest_sha256','wrong'),
            ('missing_literal_comparison','literal_byte_comparison_complete',False),('partial_bytes','compared_bytes',512),
            ('known_differences','changed_chunks',[dict(start_sector=0)]),('altered_identity','identity',dict(cid_sha256='other')),
            ('altered_intervals','chunks',[]),('altered_start_time','started_utc','2020-01-01T00:00:00+00:00')]
        for name,key,value in changes:
            changed=copy.deepcopy(good);changed[key]=value;proof.write_text(json.dumps(changed),encoding='utf-8')
            try:cold_manifest(d)
            except ValueError:pass
            else:raise AssertionError('Accepted '+name)
            cases.append('reject_'+name)
    save_json(output,dict(status='COLD_CLOSEOUT_OFFLINE_PASSED',case_count=len(cases),cases=cases,camera_access=False,
        physical_storage_writes=0,audit_source_sha256=file_sha(Path(__file__).with_name('audit_table_recovery.py')),test_source_sha256=file_sha(Path(__file__))))
    print(json.dumps(dict(status='COLD_CLOSEOUT_OFFLINE_PASSED',case_count=len(cases))))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args();main(a.output)
