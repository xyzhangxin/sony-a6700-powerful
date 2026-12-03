"""Dual-cable UI with a fresh-data gate; reuses the frozen table writer."""
import argparse,json,sys
from pathlib import Path
from prepare import ROOT,file_sha
import table_restore_session as writer
def check_proof(p,m,previous,proof):
    if Path(proof).resolve().parent!=Path(p).resolve():raise ValueError('Cold proof outside private preparation')
    r=json.loads((Path(proof)/'result.json').read_text(encoding='utf-8'))
    owner=json.loads((Path(proof)/'owner-confirmation.json').read_text(encoding='utf-8'))
    checkpoint=json.loads((previous/'result.json').read_text(encoding='utf-8'))
    if (r['status']!='COMPLETED_PREFIX_COLD_CHECK_PASSED' or r['storage_data_writes'] or r['changed_rows']
        or r['checkpoint_directory']!=previous.name or r['checkpoint_result_sha256']!=file_sha(previous/'result.json')
        or r['prefix_rows']!=checkpoint['next_index'] or r['snapshot_manifest_sha256']!=m['snapshot_manifest_sha256']
        or r['unit_sha256']!=m['unit_sha256'] or not owner.get('no_normal_OS_since_cold_check') or not owner.get('prepared_cold_camera')):
        raise ValueError('Fresh completed-prefix proof/physical preparation differs')
    indexes=[i for g in r['groups'] for i in g['row_indexes']]
    if indexes!=list(range(r['prefix_rows'])) or any(g['changes'] or not g['independent_double_read'] for g in r['groups']):
        raise ValueError('Cold prefix proof incomplete')
def preflight(preparation,candidate,previous,proof=None):
    p,candidate,previous=map(lambda v:Path(v).resolve(),(preparation,candidate,previous))
    m,snapshot=writer.validate(p,candidate);m['_manifest_sha256']=file_sha(candidate/'manifest.json')
    writer.resume_history(p,m,snapshot,previous)
    if proof:check_proof(p,m,previous,Path(proof).resolve())
    else:
        owner=json.loads((previous/'owner-preparation.json').read_text(encoding='utf-8'))
        if not owner.get('no_normal_OS_since_batch') or not owner.get('prepared_cold_camera'):raise ValueError('Normal boot requires new completed-prefix cold check')
    freeze=json.loads((p/'dual-table-host-freeze.json').read_text(encoding='utf-8'))
    for name,digest in freeze['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Dual-cable continuation source changed')
    for name,digest in freeze['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Dual-cable continuation qualification changed')
    return m
def main(preparation,candidate,previous,proof,guide):
    preflight(preparation,candidate,previous,proof)
    if guide:
        from dual_cable_guide import run
        cmd=[sys.executable,'-X','utf8','-u','-B',str(Path(__file__)),'--preparation',str(Path(preparation).resolve()),'--candidate',str(Path(candidate).resolve()),'--resume-from',str(Path(previous).resolve()),'--prepared-cold-camera']
        if proof:cmd+=['--proof',str(Path(proof).resolve())]
        run(preparation,'大批次恢复续传（双线）',cmd,False)
    else:writer.run(preparation,candidate,True,previous)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True);p.add_argument('--resume-from',type=Path,required=True);p.add_argument('--proof',type=Path)
    p.add_argument('--guide',action='store_true');p.add_argument('--prepared-cold-camera',action='store_true');a=p.parse_args()
    if not a.guide and not a.prepared_cold_camera:p.error('Owner cold preparation required')
    main(a.preparation,a.candidate,a.resume_from,a.proof,a.guide)
