"""Independent closeout of the deliberate known-drift whole-image restoration."""
import argparse,json
from datetime import datetime
from pathlib import Path
from prepare import file_sha
from w1_session import durable_json
from full_backup_session import validate_snapshot
from audit_table_recovery import cold_manifest
from prebattery_full_read import compare_chunk_files
from known_drift_reconnect import audit,load,check_freeze,SOURCE,PLAN,utc


def check_cold(proof,reference,write):
    key=lambda v:(v['target'],v['start_sector'],v['sectors'])
    if (proof['status']!='FULL_COLD_COMPARE_COMPLETE' or proof['compared_bytes']!=1962934272
        or proof['verified_raw_bytes']!=1962934272 or proof['cold_boots']!=1 or proof['storage_data_writes']
        or proof['watchdog_control_writes'] or not proof['USB_released'] or not proof['literal_byte_comparison_complete']
        or not proof['independent_all_byte_comparison_complete'] or proof['changed_chunks']
        or len(proof['chunks'])!=119 or len({key(v) for v in proof['chunks']})!=119
        or not all(v['double_read_match'] and v['stored_file_verified'] for v in proof['chunks'])
        or datetime.fromisoformat(proof['started_utc'])<=datetime.fromisoformat(write['finished_utc'])
        or {key(v):v['sha256'] for v in proof['chunks']}!={key(v):v['sha256'] for v in reference['chunks']}
        or proof['merged_user_area']['sha256']!=reference['merged_user_area']['sha256']):
        raise ValueError('Complete independent post-write cold byte equality is required')


def check_physical(physical):
    if physical.get('status')!='OWNER_CONFIRMED_PASSED' or not all(physical.get(k) for k in
        ('menu','photo_saved','playback','final_normal_shutdown','test_board_disconnected','no_normal_OS_during_cold_acquisition')):
        raise ValueError('Owner physical acceptance is incomplete')


def close(p,writer,cold,output):
    p,writer,cold,output=map(lambda v:Path(v).resolve(),(p,writer,cold,output));check_freeze(p)
    if cold.parent!=p or output.parent!=p:raise ValueError('Closeout outside private preparation')
    write=audit(p,writer);source=p/SOURCE;ref=load(source/'manifest.json');ref=validate_snapshot(source,ref['identity'])
    actual=validate_snapshot(cold,ref['identity']);proof,_=cold_manifest(cold);check_cold(proof,ref,write)
    if (proof['reader_manifest_sha256']!=file_sha(p/'darwin-read-candidate/manifest.json')
        or proof['reference_manifest_sha256']!=file_sha(source/'manifest.json')
        or (cold/'owner-normal-boot-observed.json').exists()):raise ValueError('Reader or source identity changed')
    literal=compare_chunk_files(source,cold,ref,actual)
    if literal['changed_chunks'] or literal['compared_bytes']!=1962934272:raise ValueError('Actual saved bytes differ from the source')
    physical=load(cold/'physical-acceptance.json');check_physical(physical)
    evidence=[p/'known-drift-reconnect-freeze.json',p/PLAN,p/'known-drift-full-restore-freeze.json',writer/'result.json',writer/'run-start.json',writer/'write-journal.jsonl',
              cold/'manifest.json',cold/'final-cold-comparison.json',cold/'physical-acceptance.json',p/'oneboot-restore-host-freeze.json',
              p/'oneboot-verify-host-freeze.json',p/'known-drift-full-owner-preparation.json',p/'known-drift-full-verify-preparation.json']
    result=dict(status='SINGLE_BOOT_FULL_RESTORE_COLD_BYTE_EQUALITY_AND_NORMAL_ACCEPTANCE_PASSED',audited_utc=utc(),
                source_snapshot=SOURCE,writer_session=writer.name,cold_session=cold.name,camera_access=False,
                raw_unique_scope_bytes=1962934272,user_area_bytes=1954545664,boot0_bytes=4194304,boot1_bytes=4194304,
                single_write_cold_boots=1,single_verify_cold_boots=1,confirmed_storage_write_calls=3744,automatic_write_retries=0,
                write_elapsed_since_records_seconds=write['elapsed_since_records_seconds'],literal_all_byte_comparison=True,
                all_native_receipts_and_host_double_reads_match=True,all_saved_cold_chunk_and_merged_hashes_verified=True,
                owner_normal_camera_acceptance=True,MCU_watchdog_control_writes=0,MSC_required=False,
                prior_deliberate_closed_write=write['prior_closed_write'],observed_post_normal_OS_differences_rewritten=True,
                failed_normal_boot_recovery_verified=False,RPMB_restored=False,other_independent_flash_restored=False,
                evidence_sha256={str(v.relative_to(p)):file_sha(v) for v in evidence},closeout_source_sha256=file_sha(Path(__file__)))
    durable_json(output,result);print(json.dumps({k:result[k] for k in ('status','raw_unique_scope_bytes','single_write_cold_boots','single_verify_cold_boots','owner_normal_camera_acceptance')}))


if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--preparation',type=Path,required=True);a.add_argument('--writer-session',type=Path,required=True)
    a.add_argument('--cold',type=Path,required=True);a.add_argument('--output',type=Path,required=True);v=a.parse_args()
    close(v.preparation,v.writer_session,v.cold,v.output)
