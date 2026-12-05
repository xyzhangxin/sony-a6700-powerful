"""Offline whole-image journal, source and verification-group audit."""
import hashlib,json
from pathlib import Path
from prepare import ROOT,file_sha
from table_restore_session import validate as validate_base
from full_restore_session import source_data

def verify_records(m,r,events):
    if (r['status']!='ONEBOOT_FULL_USER_AND_BOTH_BOOT_RESTORE_VERIFIED' or r['cold_boots']!=1 or r['automatic_retries']
        or r['verified_written_bytes']!=1962934272 or not r['USB_released'] or len(events)!=7488
        or any(r[k]!=3744 for k in ('storage_write_attempts','confirmed_storage_write_calls','independently_double_read_rows'))):raise ValueError('Incomplete single-boot full restore')
    for i,row in enumerate(m['rows']):
        intent,receipt=events[2*i:2*i+2]
        if intent!=dict(type='intent',index=i,dev=row['dev'],start=row['start'],sectors=row['sectors'],sha256=row['sha256']):raise ValueError('Full image intent differs')
        if receipt!=dict(type='receipt',index=i,native=dict(batch=0,next_index=i+1,storage_write_calls=i+1,status_code=0)):raise ValueError('Full image receipt differs')
    if r['pause_receipt']!=dict(batch=0,next_index=3744,storage_write_calls=3744,status_code=0):raise ValueError('Whole image not paused ready')
    if not r['MCU_reads'] or any(v['counters']!=[0]*4 or v['reloads']!=[10]*3 for v in r['MCU_reads']):raise ValueError('Runtime state changed during image write')
    if [i for g in r['groups'] for i in g['row_indexes']]!=list(range(3744)):raise ValueError('Independent read coverage differs')

def inspect(preparation,directory):
    p,d=Path(preparation).resolve(),Path(directory).resolve()
    if d.parent!=p or {v.name for v in p.glob('oneboot-full-restore-session-*')}!={d.name}:raise ValueError('Ambiguous or uncertain one-boot attempts')
    f=json.loads((p/'oneboot-restore-host-freeze.json').read_text(encoding='utf-8'))
    for name,digest in f['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Writer source changed')
    for name,digest in f['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Writer evidence changed')
    base,snapshot=validate_base(p,p/'table-restore-qualified-v2');c=p/'oneboot-restore-candidate';m=json.loads((c/'manifest.json').read_text(encoding='utf-8'))
    if (m['rows']!=base['rows'] or m['snapshot_manifest_sha256']!=base['snapshot_manifest_sha256'] or m['unit_sha256']!=base['unit_sha256']
        or file_sha(c/'table-payload.bin')!=m['binary']['sha256'] or file_sha(c/'table-payload.elf')!=m['ELF_sha256']
        or file_sha(c/'fixed-table.bin')!=m['fixed_table_sha256']):raise ValueError('Whole image source or native artifact differs')
    for name,digest in m['generated_source_bindings'].items():
        if file_sha(c/'source'/name)!=digest:raise ValueError('Native writer source changed')
    r=json.loads((d/'result.json').read_text(encoding='utf-8'));start=json.loads((d/'run-start.json').read_text(encoding='utf-8'))
    if (r['candidate_manifest_sha256']!=file_sha(c/'manifest.json') or start['candidate_manifest_sha256']!=r['candidate_manifest_sha256']
        or r['snapshot_manifest_sha256']!=m['snapshot_manifest_sha256'] or file_sha(d/'write-journal.jsonl')!=r['journal_sha256']):raise ValueError('Session or journal binding changed')
    events=[json.loads(s) for s in (d/'write-journal.jsonl').read_text(encoding='utf-8').splitlines()];verify_records(m,r,events)
    for group in r['groups']:
        ids=group['row_indexes'];rows=[m['rows'][i] for i in ids];ordered=sorted(rows,key=lambda v:v['start'])
        if (not ids or len(ids)>32 or len({v['dev'] for v in rows})!=1 or not group['independent_double_read']
            or group['dev']!=ordered[0]['dev'] or group['start']!=ordered[0]['start'] or group['sectors']!=len(ids)*1024
            or any(b['start']!=a['start']+1024 for a,b in zip(ordered,ordered[1:]))
            or group['sha256']!=hashlib.sha256(b''.join(source_data(snapshot,row) for row in ordered)).hexdigest()
            or json.loads((d/f'group-{ids[0]:04d}.json').read_text(encoding='utf-8'))!=group):raise ValueError('Whole image double-read group differs')
    return dict(status='SINGLE_BOOT_FULL_RESTORE_WRITE_CHAIN_AUDITED',directory=d.name,confirmed_storage_write_calls=3744,
        verified_written_bytes=1962934272,cold_boots=1,automatic_retries=0,finished_utc=r['finished_utc'],
        elapsed_since_records_seconds=r['elapsed_since_records_seconds'],candidate_manifest_sha256=r['candidate_manifest_sha256'],
        result_sha256=file_sha(d/'result.json'),journal_sha256=r['journal_sha256'])
