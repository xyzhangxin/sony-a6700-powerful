"""Final evidence for one uninterrupted full write and independent cold read."""
import argparse,json
from datetime import datetime,timezone
from pathlib import Path
from prepare import ROOT,file_sha
from w1_session import durable_json
from full_backup_session import validate_snapshot
from audit_table_recovery import cold_manifest
from audit_oneboot_restore import inspect

def run(preparation,writer,cold,output):
    p,d,cold,output=map(lambda v:Path(v).resolve(),(preparation,writer,cold,output))
    if output.parent!=p or cold.parent!=p:raise ValueError('Closeout outside private preparation')
    freeze=json.loads((p/'oneboot-verify-host-freeze.json').read_text(encoding='utf-8'))
    for name,digest in freeze['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Continuous read source changed')
    for name,digest in freeze['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Continuous read evidence changed')
    write=inspect(p,d);source=p/'full-three-backup-session-20261123T171120628896Z';ref=json.loads((source/'manifest.json').read_text(encoding='utf-8'))
    ref=validate_snapshot(source,ref['identity']);base=validate_snapshot(cold,ref['identity']);c,extra=cold_manifest(cold)
    key=lambda r:(r['target'],r['start_sector'],r['sectors'])
    if (c['status']!='FULL_COLD_COMPARE_COMPLETE' or c['compared_bytes']!=1962934272 or c['cold_boots']!=1
        or c['storage_data_writes'] or c['watchdog_control_writes'] or not c['literal_byte_comparison_complete'] or c['changed_chunks']
        or c['reader_manifest_sha256']!=file_sha(p/'darwin-read-candidate/manifest.json')
        or c['reference_manifest_sha256']!=file_sha(source/'manifest.json')
        or datetime.fromisoformat(c['started_utc'])<=datetime.fromisoformat(write['finished_utc'])
        or {key(v):v['sha256'] for v in c['chunks']}!={key(v):v['sha256'] for v in ref['chunks']}
        or c['merged_user_area']['sha256']!=ref['merged_user_area']['sha256']):raise ValueError('Independent one-boot full cold comparison differs')
    physical=json.loads((cold/'physical-acceptance.json').read_text(encoding='utf-8'))
    if physical.get('status')!='OWNER_CONFIRMED_PASSED' or not all(physical.get(k) for k in ('menu','photo_saved','playback','final_normal_shutdown','test_board_disconnected','no_normal_OS_during_cold_acquisition')):
        raise ValueError('Owner normal camera acceptance missing')
    evidence=[d/'result.json',d/'run-start.json',d/'write-journal.jsonl',cold/'manifest.json',cold/'final-cold-comparison.json',
        cold/'physical-acceptance.json',p/'oneboot-restore-host-freeze.json',p/'oneboot-verify-host-freeze.json',
        p/'darwin-1000s-runtime-independent-audit.json',p/'oneboot-restore-rebuild-consistency.json']
    evidence.extend(d/f'group-{g["row_indexes"][0]:04d}.json' for g in json.loads((d/'result.json').read_text(encoding='utf-8'))['groups'])
    result=dict(status='ONEBOOT_FULL_RESTORE_INDEPENDENT_COLD_COMPARE_AND_NORMAL_ACCEPTANCE_PASSED',audited_utc=datetime.now(timezone.utc).isoformat(),
        camera_access=False,source_snapshot=source.name,source_manifest_sha256=file_sha(source/'manifest.json'),writer_session=d.name,cold_session=cold.name,
        raw_unique_scope_bytes=1962934272,user_area_bytes=1954545664,boot0_bytes=4194304,boot1_bytes=4194304,
        single_write_cold_boots=1,single_verify_cold_boots=1,confirmed_storage_write_calls=3744,automatic_write_retries=0,
        write_elapsed_since_records_seconds=write['elapsed_since_records_seconds'],all_native_receipts_and_host_double_reads_match=True,
        literal_all_byte_comparison=True,all_saved_cold_chunks_and_merged_image_hash_verified=True,owner_normal_camera_acceptance=True,
        MCU_watchdog_control_writes=0,MSC_required=False,failed_normal_boot_recovery_verified=False,RPMB_restored=False,other_independent_flash_restored=False,
        evidence_sha256={str(v.relative_to(p)):file_sha(v) for v in evidence},closeout_source_sha256=file_sha(Path(__file__)))
    durable_json(output,result);print(json.dumps({k:result[k] for k in ('status','raw_unique_scope_bytes','single_write_cold_boots','single_verify_cold_boots','owner_normal_camera_acceptance')}),flush=True)

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--preparation',type=Path,required=True);a.add_argument('--writer-session',type=Path,required=True);a.add_argument('--cold',type=Path,required=True);a.add_argument('--output',type=Path,required=True);v=a.parse_args();run(v.preparation,v.writer_session,v.cold,v.output)
