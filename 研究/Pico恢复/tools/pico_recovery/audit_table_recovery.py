"""Final offline audit: previous 259 rows, journaled remainder and cold image."""
import argparse,json
from pathlib import Path
from datetime import datetime,timezone
from prepare import file_sha
from w1_session import durable_json
from prefix259 import validate as prefix
from table_restore_session import validate,resume_history,inspect_batch
def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def cold_manifest(cold):
    cold=Path(cold);base=read(cold/'manifest.json');proof=cold/'final-cold-comparison.json'
    if not proof.exists():return base,[]
    c=read(proof)
    if (c.get('cold_acquisition_manifest_sha256')!=file_sha(cold/'manifest.json')
        or base['status']!='FULL_PHYSICAL_BACKUP_COMPLETE' or not c.get('literal_byte_comparison_complete')
        or c.get('compared_bytes')!=1962934272 or c.get('changed_chunks')!=[]):raise ValueError('Invalid offline full cold comparison')
    replaced={'status','independent_all_byte_comparison_complete'}
    if any(c.get(k)!=v for k,v in base.items() if k not in replaced):raise ValueError('Cold acquisition fields changed in comparison proof')
    return c,[proof]
def audit(preparation,candidate,last,output,cold=None):
    p,candidate,last,output=map(lambda v:Path(v).resolve(),(preparation,candidate,last,output))
    m,snapshot=validate(p,candidate);m['_manifest_sha256']=file_sha(candidate/'manifest.json')
    if output.parent!=p or resume_history(p,m,snapshot,last)!=3744:raise ValueError('Incomplete full-image chain')
    old,snapshot,rows,completed=prefix(p);evidence=[p/'full-prefix259-audit.json',p/'table-restore-host-freeze.json',candidate/'manifest.json']
    chain=[];d=last
    while d:
        r=inspect_batch(d,m,snapshot);chain.append((d,r));evidence.append(d/'result.json')
        if r['confirmed_storage_write_calls']:
            evidence.append(d/'write-journal.jsonl')
            for group in r['groups']:
                path=d/f'group-{group["row_indexes"][0]:04d}.json'
                if read(path)!=group:raise ValueError('Saved verification group differs')
                evidence.append(path)
        link=r['previous_session'];d=p/link['directory'] if link else None
    counts=sum(r['confirmed_storage_write_calls'] for _,r in chain)
    if counts!=3485:raise ValueError('Remainder missing or repeated')
    result=dict(status='FULL_TABLE_RESTORE_VERIFIED_FINAL_COLD_CHECK_PENDING',audited_utc=datetime.now(timezone.utc).isoformat(),camera_access=False,
        original_slow_prefix_writes=99,first_fast_prefix_writes=160,table_writer_calls=3485,total_full_restore_write_calls=3744,
        raw_bytes_rewritten=1962934272,all_user_and_both_boot_sectors_rewritten=True,all_native_receipts_and_host_double_reads_match=True,
        snapshot_directory=snapshot.name,write_sessions=[d.name for d,_ in reversed(chain)],automatic_write_retries=0,MSC_required=False,
        final_cold_comparison_complete=False,owner_normal_camera_acceptance=False,failed_normal_boot_recovery_verified=False,
        RPMB_restored=False,other_independent_flash_restored=False)
    if cold:
        cold=Path(cold).resolve();c,extra=cold_manifest(cold);source=read(snapshot/'manifest.json');physical=read(cold/'physical-acceptance.json')
        key=lambda row:(row['target'],row['start_sector'],row['sectors'])
        if (cold.parent!=p or c['status']!='FULL_COLD_COMPARE_COMPLETE' or c['storage_data_writes'] or not c['all_chunks_double_read']
            or c['verified_raw_bytes']!=1962934272 or c['reference_manifest_sha256']!=m['snapshot_manifest_sha256']
            or c['identity']['cid_sha256']!=m['unit_sha256'] or datetime.fromisoformat(c['started_utc'])<=datetime.fromisoformat(chain[0][1]['finished_utc'])
            or {key(r):r['sha256'] for r in c['chunks']}!={key(r):r['sha256'] for r in source['chunks']}
            or (cold/'owner-normal-boot-observed.json').exists()):raise ValueError('Independent final cold image differs')
        for row in c['chunks']:
            f=cold/row['file']
            if f.stat().st_size!=row['sectors']*512 or file_sha(f)!=row['sha256']:raise ValueError('Saved full cold comparison bytes differ')
        merged=cold/c['merged_user_area']['file']
        if (c['merged_user_area']['sha256']!=source['merged_user_area']['sha256'] or merged.resolve().parent!=cold
            or merged.stat().st_size!=c['merged_user_area']['bytes'] or file_sha(merged)!=c['merged_user_area']['sha256']):raise ValueError('Full merged user area differs')
        if (physical.get('status')!='OWNER_CONFIRMED_PASSED' or not all(physical.get(k) for k in
            ('menu','photo_saved','playback','final_normal_shutdown','test_board_disconnected','no_normal_OS_during_cold_comparison'))):raise ValueError('Owner acceptance missing')
        evidence.extend([cold/'manifest.json',cold/'physical-acceptance.json',*extra]);result.update(
            status='FULL_USER_AND_BOTH_BOOT_RESTORE_COLD_COMPARE_AND_NORMAL_ACCEPTANCE_PASSED',cold_session=cold.name,
            final_cold_comparison_complete=True,owner_normal_camera_acceptance=True,full_user_and_boot_restore_verified=True)
    result['evidence_sha256']={str(f.relative_to(p)):file_sha(f) for f in evidence};durable_json(output,result)
    print(json.dumps({k:result[k] for k in ('status','raw_bytes_rewritten','total_full_restore_write_calls','final_cold_comparison_complete')}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--last-session',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--cold',type=Path)
    a=p.parse_args();audit(a.preparation,a.candidate,a.last_session,a.output,a.cold)
