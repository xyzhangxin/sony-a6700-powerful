"""Offline closeout of a fixed marker, fresh Pico restore and later cold read.

No hardware is accessed. Changed-data persistence is accepted only when the
restore boot actually read the marker before writing the exact original bytes.
"""
import argparse,hashlib,json
from datetime import datetime,timezone
from pathlib import Path
from prepare import file_sha
from w1_session import durable_json
from w2_session import validate_w2,validate_execution_freeze

def digest(data):return hashlib.sha256(data).hexdigest()
def instant(value):return datetime.fromisoformat(value)

def check_evidence(context,evidence):
    p=context['pair'];unit=context['unit_sha256'];original=context['original'];marker=context['marker']
    for phase,role,before,after,status in (
        ('marker',2,original[:512],marker,'W2_MARKER_WRITTEN_AND_VERIFIED'),
        ('restore',3,marker,original[:512],'W2_ORIGINAL_RESTORED_AND_VERIFIED')):
        item=evidence[phase];r=item['result'];ready=item['ready'];intent=item['intent']
        if (r.get('status')!=status or r.get('phase')!=phase or not r.get('storage_write_attempted')
            or r.get('automatic_retries')!=0 or r.get('pair_sha256')!=context['pair_sha256']
            or r.get('candidate_binary_sha256')!=p['roles'][phase]['binary_sha256']
            or r.get('unit_sha256')!=unit or r.get('verified_bytes')!=512
            or r.get('write_target_lba')!=p['write_target_lba']
            or not r.get('independent_raw_double_read') or r.get('unchanged_guard_count')!=28
            or not r.get('other_eight_CP_sectors_unchanged')
            or r.get('native_receipt')!=dict(stage=role,storage_write_calls=1,verified_mask=1,status_code=0)):
            raise ValueError('Incomplete fixed-direction evidence: '+phase)
        if item['before']!=before or item['after']!=after:
            raise ValueError('Saved before/after bytes differ: '+phase)
        if (ready.get('lba')!=p['write_target_lba'] or ready.get('bytes')!=512
            or ready.get('raw_before_sha256')!=digest(before) or ready.get('expected_after_sha256')!=digest(after)
            or ready.get('unit_sha256')!=unit or ready.get('cache_enabled') is not False
            or ready.get('guard_count')!=28):
            raise ValueError('Precommit snapshot evidence differs: '+phase)
        if (intent.get('phase')!=phase or intent.get('session')!=item['session']
            or intent.get('pair_sha256')!=context['pair_sha256']
            or intent.get('target_lba')!=p['write_target_lba'] or intent.get('maximum_write_bytes')!=512
            or intent.get('automatic_retries')!=0
            or not instant(r['started_utc'])<=instant(intent['utc'])<=instant(r['finished_utc'])):
            raise ValueError('Durable one-attempt intent differs: '+phase)
    mr=evidence['marker']['result'];rr=evidence['restore']['result']
    if (not rr.get('cold_marker_observed') or rr.get('cold_preimage_kind')!='fixed_marker'
        or instant(rr['started_utc'])<=instant(mr['finished_utc'])):
        raise ValueError('Independent restore boot did not establish persistent marker')
    cold=evidence['cold'];cr=cold['result'];physical=cold['physical']
    if (cr.get('status')!='LIVE_READ_ONLY_QUALIFICATION_PASSED' or cr.get('storage_data_writes')!=0
        or cr.get('live_targets_double_verified')!=9 or cr.get('live_raw_guards_verified')!=28
        or cr.get('mismatched_raw_guard_or_target_lbas')!=[]
        or cr.get('payload_sha256')!=context['read_only_payload_sha256']
        or cr.get('private_live_identity',{}).get('cid_sha256')!=unit
        or cold['raw']!=original or instant(cr['started_utc'])<=instant(rr['finished_utc'])):
        raise ValueError('Later independent read-only boot did not establish original bytes')
    if (physical.get('status')!='OWNER_CONFIRMED_PASSED'
        or not all(physical.get(k) for k in ('menu','photo_saved','playback','final_normal_shutdown','test_board_disconnected'))):
        raise ValueError('Owner ordinary-camera acceptance incomplete')
    guide=evidence['guide'];events=guide.get('events',[])
    if guide.get('status')!='W2_BOTH_CHILDREN_FINISHED' or guide.get('source_sha256')!=context['guide_source_sha256']:
        raise ValueError('Operator sequence receipt incomplete')
    for phase in ('marker','restore'):
        starts=[e for e in events if e.get('phase')==phase and e.get('event')=='operator_confirmed_cold_preparation_and_clicked_start']
        exits=[e for e in events if e.get('phase')==phase and 'exit_code' in e]
        r=evidence[phase]['result']
        if (len(starts)!=1 or len(exits)!=1 or exits[0]['exit_code']!=0
            or instant(starts[0]['utc'])>instant(r['started_utc'])
            or instant(exits[0]['utc'])<instant(r['finished_utc'])):
            raise ValueError('Operator phase/cold preparation confirmation differs: '+phase)
        if phase=='restore' and instant(starts[0]['utc'])<=instant(mr['finished_utc']):
            raise ValueError('Restore preparation was not confirmed after marker completion')
    return dict(status='W2_SINGLE_SECTOR_CHANGED_DATA_COLD_RESTORE_PASSED',
        camera_access=False,storage_write_calls=2,bytes_per_write=512,unique_written_sectors=1,
        write_target_lba=p['write_target_lba'],marker_observed_after_owner_confirmed_power_removal=True,
        fixed_original_restored_via_independent_Pico_boot=True,
        original_present_in_later_read_only_Pico_boot=True,all_28_guards_unchanged=True,
        all_9_CP_sectors_original=True,owner_menu_photo_playback_shutdown_confirmed=True,
        MSC_required=False,changed_single_sector_recovery_verified=True,
        failed_normal_boot_recovery_verified=False,multi_sector_recovery_verified=False,
        whole_device_restore_verified=False)

def audit(preparation,pair,marker_session,restore_session,cold_session,guide_receipt,output):
    preparation,pair=Path(preparation).resolve(),Path(pair).resolve()
    plan,p,identity,original,marker,manifests,payloads=validate_w2(preparation,pair)
    frozen=validate_execution_freeze(preparation,pair)
    sessions={name:Path(value).resolve() for name,value in
        (('marker',marker_session),('restore',restore_session),('cold',cold_session))}
    guide_receipt=Path(guide_receipt).resolve();output=Path(output).resolve()
    if (any(path.parent!=preparation for path in sessions.values()) or len(set(sessions.values()))!=3
        or guide_receipt.parent!=preparation or output.parent!=preparation):
        raise ValueError('Expected three separate local sessions and local evidence files')
    context=dict(pair=p,pair_sha256=file_sha(pair/'pair.json'),unit_sha256=identity['cid_sha256'],
        original=original,marker=marker,guide_source_sha256=frozen['guide_source_sha256'],
        read_only_payload_sha256=json.loads((preparation/'probe-build/manifest.json').read_text(encoding='utf-8'))['binary']['sha256'])
    evidence={};paths=[]
    for phase in ('marker','restore'):
        d=sessions[phase];intent=preparation/f'w2-{phase}-commit-attempted.json'
        paths.extend([d/'result.json',d/'ready.json',d/'before-raw-sector.bin',d/'after-raw-sector.bin',intent])
        evidence[phase]=dict(session=d.name,result=json.loads((d/'result.json').read_text(encoding='utf-8')),
            ready=json.loads((d/'ready.json').read_text(encoding='utf-8')),
            intent=json.loads(intent.read_text(encoding='utf-8')),before=(d/'before-raw-sector.bin').read_bytes(),
            after=(d/'after-raw-sector.bin').read_bytes())
    d=sessions['cold'];paths.extend([d/'result.json',d/'live-nine-raw.bin',d/'physical-acceptance.json',guide_receipt])
    evidence['cold']=dict(result=json.loads((d/'result.json').read_text(encoding='utf-8')),
        raw=(d/'live-nine-raw.bin').read_bytes(),physical=json.loads((d/'physical-acceptance.json').read_text(encoding='utf-8')))
    evidence['guide']=json.loads(guide_receipt.read_text(encoding='utf-8'))
    report=check_evidence(context,evidence)
    report.update(audited_utc=datetime.now(timezone.utc).isoformat(),
        sessions={name:path.name for name,path in sessions.items()},
        pair_sha256=context['pair_sha256'],host_freeze_sha256=file_sha(preparation/'w2-host-freeze.json'),
        evidence_sha256={str(path.relative_to(preparation)):file_sha(path) for path in paths})
    durable_json(output,report)
    print(json.dumps({k:report[k] for k in ('status','storage_write_calls','unique_written_sectors','whole_device_restore_verified')},ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--pair',type=Path,required=True)
    p.add_argument('--marker-session',type=Path,required=True);p.add_argument('--restore-session',type=Path,required=True)
    p.add_argument('--cold-session',type=Path,required=True);p.add_argument('--guide-receipt',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    audit(a.preparation,a.pair,a.marker_session,a.restore_session,a.cold_session,a.guide_receipt,a.output)
