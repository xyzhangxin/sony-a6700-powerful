"""Offline evidence audit for the complete user/boot rewrite and cold compare."""
import argparse,hashlib,json
from datetime import datetime,timezone
from pathlib import Path
from prepare import file_sha
from w1_session import durable_json
from full_restore_session import validate_plan,validate_execution,validate_source_comparison

def audit(preparation,plan,write_session,cold_session,guide_receipt,output):
    preparation,plan=Path(preparation).resolve(),Path(plan).resolve()
    p,snapshot,batches=validate_plan(preparation,plan);frozen=validate_execution(preparation,plan)
    validate_source_comparison(preparation,p,snapshot,frozen)
    writer,cold,guide_receipt,output=map(lambda value:Path(value).resolve(),(write_session,cold_session,guide_receipt,output))
    if any(path.parent!=preparation for path in (writer,cold,guide_receipt,output)) or writer==cold:
        raise ValueError('Expected independent local sessions')
    w=json.loads((writer/'result.json').read_text(encoding='utf-8'))
    c=json.loads((cold/'manifest.json').read_text(encoding='utf-8'))
    physical=json.loads((cold/'physical-acceptance.json').read_text(encoding='utf-8'))
    guide=json.loads(guide_receipt.read_text(encoding='utf-8'))
    if (w['status']!='FULL_RESTORE_BATCHES_COMPLETE' or w['plan_sha256']!=file_sha(plan/'plan.json')
        or w['automatic_retries'] or w['storage_write_attempts']!=3744 or w['confirmed_storage_write_calls']!=3744
        or w['independently_double_read_rows']!=3744 or w['verified_written_bytes']!=1962934272
        or not w['all_user_and_boot_sectors_rewritten'] or not w['independent_group_double_reads']):
        raise ValueError('Full restore completion evidence incomplete')
    rows=[row for _,m in batches for row in m['rows']];prefix='full-write-intent-'+w['plan_sha256'][:16]+'-'
    expected_intents={prefix+f'{i:04d}.json' for i in range(3744)}
    if {path.name for path in preparation.glob(prefix+'*.json')}!=expected_intents:raise ValueError('Intent set differs')
    evidence=[writer/'result.json',cold/'manifest.json',cold/'physical-acceptance.json',guide_receipt]
    covered=[]
    for number,boot in enumerate(w['boots'],1):
        if boot['number']!=number or not boot['owner_confirmed_cold_preparation'] or not boot['confirmed_write_calls']:
            raise ValueError('Independent restore boot sequence differs')
        m=batches[boot['batch']][1]
        if boot['next_index']-boot['first_index']!=boot['confirmed_write_calls']:raise ValueError('Boot write count differs')
        for local in range(boot['first_index'],boot['next_index']):
            row=m['rows'][local];i=row['global_index'];covered.append(i)
            intent_path=preparation/(prefix+f'{i:04d}.json');native_path=writer/f'native-{i:04d}.json'
            intent=json.loads(intent_path.read_text(encoding='utf-8'));native=json.loads(native_path.read_text(encoding='utf-8'))
            if (intent['session']!=writer.name or intent['plan_sha256']!=w['plan_sha256'] or intent['batch']!=m['number']
                or intent['index']!=local or intent['global_index']!=i or intent['dev']!=row['dev']
                or intent['start_sector']!=row['start'] or intent['sectors']!=row['sectors']
                or intent['source_sha256']!=row['sha256'] or intent['maximum_storage_write_commands']!=1 or intent['automatic_retries']
                or native!=dict(batch=m['number'],next_index=local+1,storage_write_calls=local-boot['first_index']+1,status_code=0)):
                raise ValueError('Fixed source/one-attempt native evidence differs')
            evidence.extend([intent_path,native_path])
    if covered!=list(range(3744)):raise ValueError('Missing/repeated full image write rows')
    group_indexes=[]
    for group in w['groups']:
        indexes=group['row_indexes'];selected=[rows[i] for i in indexes]
        if not indexes or len(indexes)>32 or not group['independent_double_read'] or len({row['dev'] for row in selected})!=1:
            raise ValueError('Invalid full restore verification group')
        ordered=sorted(selected,key=lambda row:row['start']);cursor=ordered[0]['start']
        expected=hashlib.sha256()
        for row in ordered:
            if row['start']!=cursor:raise ValueError('Noncontiguous full verification group')
            with (snapshot/row['file']).open('rb') as f:f.seek(row['file_offset']);data=f.read(row['sectors']*512)
            if hashlib.sha256(data).hexdigest()!=row['sha256']:raise ValueError('Fixed source chunk changed')
            expected.update(data);cursor+=row['sectors']
        if group['dev']!=ordered[0]['dev'] or group['start']!=ordered[0]['start'] or group['sectors']!=cursor-ordered[0]['start'] or group['sha256']!=expected.hexdigest():
            raise ValueError('Host full-image double-read digest differs')
        group_indexes.extend(indexes);path=writer/f'group-{indexes[0]:04d}.json'
        if json.loads(path.read_text(encoding='utf-8'))!=group:raise ValueError('Saved group evidence differs')
        evidence.append(path)
    if group_indexes!=list(range(3744)):raise ValueError('Host double reads did not cover every rewritten row')
    baseline=json.loads((snapshot/'manifest.json').read_text(encoding='utf-8'))
    key=lambda row:(row['target'],row['start_sector'],row['sectors'])
    if (c['status']!='FULL_COLD_COMPARE_COMPLETE' or c['storage_data_writes'] or not c['all_chunks_double_read']
        or c['verified_raw_bytes']!=1962934272 or c['reference_manifest_sha256']!=p['snapshot_manifest_sha256']
        or c['identity']['cid_sha256']!=p['unit_sha256'] or datetime.fromisoformat(c['started_utc'])<=datetime.fromisoformat(w['finished_utc'])
        or {key(row):row['sha256'] for row in c['chunks']}!={key(row):row['sha256'] for row in baseline['chunks']}
        or (cold/'owner-normal-boot-observed.json').exists()):
        raise ValueError('Independent later complete cold comparison differs')
    for row in c['chunks']:
        path=cold/row['file']
        if path.stat().st_size!=row['sectors']*512 or file_sha(path)!=row['sha256']:raise ValueError('Saved cold comparison bytes differ')
    if (physical.get('status')!='OWNER_CONFIRMED_PASSED'
        or not all(physical.get(k) for k in ('menu','photo_saved','playback','final_normal_shutdown','test_board_disconnected'))):
        raise ValueError('Owner normal-camera acceptance incomplete')
    starts=[event for event in guide['events'] if event.get('event')=='owner_confirmed_cold_preparation']
    if (guide['stage']!='restore' or guide['status']!='CHILD_FINISHED' or guide['child_exit_code']
        or guide['source_sha256']!=file_sha(Path(__file__).with_name('full_three_guide.py')) or len(starts)!=len(w['boots'])):
        raise ValueError('Restore operator/cold preparation evidence incomplete')
    report=dict(status='FULL_USER_AND_BOTH_BOOT_AREAS_REWRITE_COLD_COMPARE_AND_NORMAL_ACCEPTANCE_PASSED',
        audited_utc=datetime.now(timezone.utc).isoformat(),camera_access=False,
        plan_sha256=w['plan_sha256'],snapshot_directory=snapshot.name,write_session=writer.name,cold_session=cold.name,
        raw_bytes_rewritten=1962934272,confirmed_storage_write_calls=3744,all_user_and_both_boot_sectors_rewritten=True,
        all_bytes_match_backup_after_independent_cold_boots=True,owner_normal_camera_acceptance=True,
        MSC_required=False,automatic_write_retries=0,full_user_and_boot_restore_verified=True,
        full_source_matched_live_data_before_rewrite=True,failed_normal_boot_recovery_verified=False,
        RPMB_restored=False,other_independent_flash_restored=False,
        evidence_sha256={str(path.relative_to(preparation)):file_sha(path) for path in evidence})
    durable_json(output,report)
    print(json.dumps({k:report[k] for k in ('status','raw_bytes_rewritten','confirmed_storage_write_calls','failed_normal_boot_recovery_verified')},ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--plan',type=Path,required=True)
    p.add_argument('--write-session',type=Path,required=True);p.add_argument('--cold-session',type=Path,required=True)
    p.add_argument('--guide-receipt',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    audit(a.preparation,a.plan,a.write_session,a.cold_session,a.guide_receipt,a.output)
