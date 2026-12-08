"""Offline audit of the W1 write and a later independent cold read."""
import argparse,json,hashlib
from datetime import datetime,timezone
from pathlib import Path
from prepare import file_sha,save_json
from w1_session import validate_w1

def audit(preparation,write_session,cold_session):
    preparation=Path(preparation).resolve()
    write_session,cold_session=Path(write_session).resolve(),Path(cold_session).resolve()
    if write_session.parent!=preparation or cold_session.parent!=preparation or write_session==cold_session:
        raise ValueError('Expected separate local write/cold-read sessions')
    plan,m,unit,baseline,_=validate_w1(preparation,preparation/'w1-bound-candidate')
    writer=json.loads((write_session/'result.json').read_text(encoding='utf-8'))
    cold=json.loads((cold_session/'result.json').read_text(encoding='utf-8'))
    physical=json.loads((cold_session/'physical-acceptance.json').read_text(encoding='utf-8'))
    intent=json.loads((preparation/'w1-commit-attempted.json').read_text(encoding='utf-8'))
    if (intent['session']!=write_session.name or writer.get('status')!='W1_WRITTEN_AND_DOUBLE_READ_VERIFIED'
        or writer.get('candidate_binary_sha256')!=m['binary']['sha256']
        or writer.get('written_bytes')!=512 or writer.get('native_receipt')!={'storage_write_calls':1,'verified_mask':1,'status_code':0}
        or not writer.get('independent_raw_double_read') or writer.get('unchanged_guard_count')!=28
        or writer.get('write_target_lba')!=m['write_target_lba']):
        raise ValueError('W1 write evidence is incomplete or belongs to another candidate')
    for name in ('before-raw-sector.bin','after-raw-sector.bin'):
        if (write_session/name).read_bytes()!=baseline[:512]:raise ValueError('W1 saved target does not match original ciphertext')
    if (cold.get('status')!='LIVE_READ_ONLY_QUALIFICATION_PASSED' or cold.get('storage_data_writes')!=0
        or cold.get('live_targets_double_verified')!=9 or cold.get('live_raw_guards_verified')!=28
        or cold.get('mismatched_raw_guard_or_target_lbas')!=[]
        or cold['private_live_identity']['cid_sha256']!=unit['cid_sha256']
        or (cold_session/'live-nine-raw.bin').read_bytes()!=baseline
        or datetime.fromisoformat(cold['started_utc'])<=datetime.fromisoformat(writer['finished_utc'])):
        raise ValueError('Independent later cold-read evidence differs or is missing')
    if physical.get('status')!='OWNER_CONFIRMED_PASSED' or not all(physical.get(k) for k in ('menu','photo_saved','playback','final_normal_shutdown','test_board_disconnected')):
        raise ValueError('Owner physical closeout not complete')
    report=dict(status='W1_IDENTICAL_SECTOR_WRITE_AND_COLD_READ_PASSED',audited_utc=datetime.now(timezone.utc).isoformat(),
        camera_access=False,write_session=write_session.name,cold_session=cold_session.name,
        candidate_binary_sha256=m['binary']['sha256'],write_target_lba=m['write_target_lba'],
        storage_write_calls=1,written_bytes=512,content_changed=False,
        original_ciphertext_present_after_independent_cold_boot=True,
        current_unit_CID_matched=True,all_28_guards_unchanged=True,all_9_CP_sectors_unchanged=True,
        menu_photo_playback_and_shutdown_owner_confirmed=True,
        changed_data_recovery_verified=False,failed_boot_recovery_verified=False,whole_device_restore_verified=False,
        evidence_sha256={str(p.relative_to(preparation)):file_sha(p) for p in
            (write_session/'result.json',cold_session/'result.json',cold_session/'physical-acceptance.json')})
    save_json(preparation/'w1-cold-independent-audit.json',report)
    print(json.dumps({k:report[k] for k in ('status','storage_write_calls','written_bytes','content_changed','changed_data_recovery_verified')},ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True)
    p.add_argument('--write-session',type=Path,required=True);p.add_argument('--cold-session',type=Path,required=True)
    a=p.parse_args();audit(a.preparation,a.write_session,a.cold_session)
