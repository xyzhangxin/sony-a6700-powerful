"""Verify immutable evidence for the 99 completed slow-plan rows; never replay."""
import json
from pathlib import Path
from prepare import file_sha
from full_restore_session import validate_plan,validate_execution,validate_source_comparison
def validate_prefix(preparation,read_snapshot=True):
    p=Path(preparation).resolve();audit=json.loads((p/'full-slow-prefix-audit.json').read_text(encoding='utf-8'))
    old=p/audit['plan_directory'];plan,snapshot,batches=validate_plan(p,old,read_snapshot)
    frozen=validate_execution(p,old);validate_source_comparison(p,plan,snapshot,frozen)
    if audit['prefix_rows']!=99 or audit['verified_written_bytes']!=99*512*1024 or audit['plan_sha256']!=file_sha(old/'plan.json'):
        raise ValueError('Unexpected completed prefix')
    for name,digest in audit['evidence_sha256'].items():
        path=(p/name).resolve()
        if not path.is_relative_to(p) or file_sha(path)!=digest:raise ValueError('Old write evidence changed')
    d=p/audit['write_session'];r=json.loads((d/'result.json').read_text(encoding='utf-8'))
    if (r['status']!='STOPPED_NO_AUTOMATIC_RETRY' or r['storage_write_attempts']!=99 or r['confirmed_storage_write_calls']!=99
        or r['independently_double_read_rows']!=99 or r['verified_written_bytes']!=99*512*1024):raise ValueError('Uncertain prior write outcome')
    indexes=[i for group in r['groups'] for i in group['row_indexes']]
    if sorted(indexes)!=list(range(99)):raise ValueError('Old groups incomplete')
    rows=batches[0][1]['rows'][:99]
    if any(row['dev'] or row['start']<0x379000 for row in rows):raise ValueError('Prefix outside user tail')
    return plan,snapshot,rows,audit
