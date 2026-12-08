"""Audit the immutable slow prefix plus fast continuation and later cold check."""
import argparse,hashlib,json
from datetime import datetime,timezone
from pathlib import Path
from prepare import file_sha
from w1_session import durable_json
from full_fast_session import validate_package
from full_restore_session import source_data
from prefix99 import validate_prefix

def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def audit(preparation,plan,writer,output,cold=None):
    p,plan,writer,output=map(lambda v:Path(v).resolve(),(preparation,plan,writer,output))
    if writer.parent!=p or output.parent!=p:raise ValueError('Evidence outside preparation')
    policy,snapshot,batches,freeze=validate_package(p,plan);old,snap,prefix,prior=validate_prefix(p)
    fast=read(writer/'result.json');old_writer=p/prior['write_session'];slow=read(old_writer/'result.json')
    if (fast['status']!='FULL_FAST_RESTORE_BATCHES_COMPLETE' or fast['plan_sha256']!=file_sha(plan/'plan.json')
        or fast['storage_write_attempts']!=3645 or fast['confirmed_storage_write_calls']!=3645
        or fast['independently_double_read_rows']!=3645 or fast['verified_written_bytes']!=3645*512*1024
        or fast['inherited_prefix_rows']!=99 or fast['inherited_prefix_bytes']!=99*512*1024
        or fast['combined_verified_rows']!=3744 or fast['combined_verified_bytes']!=1962934272 or fast['automatic_retries']):
        raise ValueError('Continuation incomplete/uncertain')
    all_rows=[row for _,b in batches for row in b['rows']]
    if [row['global_index'] for row in all_rows]!=list(range(3744)):raise ValueError('Plan row coverage changed')
    evidence=[writer/'result.json',old_writer/'result.json',p/'full-slow-prefix-audit.json',p/'full-fast-host-freeze.json',
        p/freeze['cold_prefix_directory']/'result.json',p/freeze['cold_prefix_directory']/'owner-confirmation.json']
    union=[]
    for report,directory,indexes,intent_prefix in ((slow,old_writer,list(range(99)),'full-write-intent-'+prior['plan_sha256'][:16]+'-'),
        (fast,writer,list(range(99,3744)),'full-fast-intent-'+fast['plan_sha256'][:16]+'-')):
        if {v.name for v in p.glob(intent_prefix+'*.json')}!={intent_prefix+f'{i:04d}.json' for i in indexes}:raise ValueError('Unexpected/missing write intents')
        covered=[]
        for boot in report['boots']:
            count=boot['confirmed_write_calls']
            if not count:
                if report is not slow or boot['first_index']!=99:raise ValueError('Unexpected incomplete storage boot')
                continue
            if not boot['owner_confirmed_cold_preparation'] or boot['next_index']-boot['first_index']!=count:raise ValueError('Boot counters differ')
            b=batches[boot['batch']][1]
            for local in range(boot['first_index'],boot['next_index']):
                row=b['rows'][local];i=row['global_index'];covered.append(i)
                ip=p/(intent_prefix+f'{i:04d}.json');np=directory/f'native-{i:04d}.json';intent,native=read(ip),read(np)
                expected_digest=prior['plan_sha256'] if report is slow else fast['plan_sha256']
                if (intent['session']!=directory.name or intent['plan_sha256']!=expected_digest or intent['batch']!=b['number']
                    or intent['index']!=local or intent['global_index']!=i or intent['dev']!=row['dev']
                    or intent['start_sector']!=row['start'] or intent['sectors']!=row['sectors'] or intent['source_sha256']!=row['sha256']
                    or intent['maximum_storage_write_commands']!=1 or intent['automatic_retries']
                    or native!=dict(batch=b['number'],next_index=local+1,storage_write_calls=local-boot['first_index']+1,status_code=0)):
                    raise ValueError('Intent/native source or one-attempt counters differ')
                evidence.extend([ip,np])
        if covered!=indexes:raise ValueError('Write coverage gap or duplicate')
        group_ids=[]
        for g in report['groups']:
            ids=g['row_indexes'];selected=sorted((all_rows[i] for i in ids),key=lambda row:row['start'])
            if not ids or len(ids)>32 or not g['independent_double_read'] or len({v['dev'] for v in selected})!=1:raise ValueError('Invalid independent group')
            cursor=selected[0]['start'];digest=hashlib.sha256()
            for row in selected:
                if row['start']!=cursor:raise ValueError('Group overlap or gap')
                digest.update(source_data(snapshot,row));cursor+=row['sectors']
            if (g['dev']!=selected[0]['dev'] or g['start']!=selected[0]['start'] or g['sectors']!=cursor-selected[0]['start']
                or g['sha256']!=digest.hexdigest()):raise ValueError('Group bytes differ from source')
            path=directory/f'group-{ids[0]:04d}.json'
            if read(path)!=g:raise ValueError('Saved group differs')
            if g['native_receipts']!=[read(directory/f'native-{i:04d}.json') for i in ids]:raise ValueError('Group receipt association differs')
            evidence.append(path);group_ids.extend(ids)
        if group_ids!=indexes:raise ValueError('Group double-read coverage incomplete')
        union.extend(covered)
    if union!=list(range(3744)):raise ValueError('Combined physical coverage incomplete')
    result=dict(status='FULL_COMBINED_REWRITE_VERIFIED_FINAL_COLD_CHECK_PENDING',audited_utc=datetime.now(timezone.utc).isoformat(),
        camera_access=False,raw_bytes_rewritten=1962934272,confirmed_storage_write_calls=3744,slow_prefix_write_calls=99,fast_write_calls=3645,
        all_user_and_both_boot_sectors_rewritten=True,all_rows_native_verified_and_host_double_read=True,
        write_session=writer.name,old_write_session=old_writer.name,snapshot_directory=snapshot.name,
        plan_sha256=fast['plan_sha256'],automatic_write_retries=0,MSC_required=False,failed_normal_boot_recovery_verified=False,
        RPMB_restored=False,other_independent_flash_restored=False,final_cold_comparison_complete=False,owner_normal_camera_acceptance=False)
    if cold:
        cold=Path(cold).resolve();c=read(cold/'manifest.json');baseline=read(snapshot/'manifest.json');physical=read(cold/'physical-acceptance.json')
        key=lambda row:(row['target'],row['start_sector'],row['sectors'])
        if (cold.parent!=p or c['status']!='FULL_COLD_COMPARE_COMPLETE' or c['storage_data_writes'] or not c['all_chunks_double_read']
            or c['verified_raw_bytes']!=1962934272 or c['reference_manifest_sha256']!=policy['snapshot_manifest_sha256']
            or c['identity']['cid_sha256']!=policy['unit_sha256'] or datetime.fromisoformat(c['started_utc'])<=datetime.fromisoformat(fast['finished_utc'])
            or {key(row):row['sha256'] for row in c['chunks']}!={key(row):row['sha256'] for row in baseline['chunks']}
            or (cold/'owner-normal-boot-observed.json').exists()):raise ValueError('Final independent all-byte cold comparison differs')
        for row in c['chunks']:
            path=cold/row['file']
            if path.stat().st_size!=row['sectors']*512 or file_sha(path)!=row['sha256']:raise ValueError('Stored final cold bytes differ')
        if (physical.get('status')!='OWNER_CONFIRMED_PASSED' or not all(physical.get(k) for k in
            ('menu','photo_saved','playback','final_normal_shutdown','test_board_disconnected','no_normal_OS_during_cold_comparison'))):raise ValueError('Owner final acceptance incomplete')
        evidence.extend([cold/'manifest.json',cold/'physical-acceptance.json'])
        result.update(status='FULL_USER_AND_BOTH_BOOT_AREAS_RESTORE_COLD_COMPARE_AND_NORMAL_ACCEPTANCE_PASSED',
            final_cold_comparison_complete=True,owner_normal_camera_acceptance=True,cold_session=cold.name,
            full_user_and_boot_restore_verified=True,all_bytes_match_backup_after_independent_cold_boots=True)
    result['evidence_sha256']={str(v.relative_to(p)):file_sha(v) for v in evidence}
    durable_json(output,result);print(json.dumps({k:result[k] for k in ('status','raw_bytes_rewritten','confirmed_storage_write_calls','final_cold_comparison_complete')},ensure_ascii=False))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--plan',type=Path,required=True)
    p.add_argument('--writer',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--cold',type=Path)
    a=p.parse_args();audit(a.preparation,a.plan,a.writer,a.output,a.cold)
