"""Private activation adapter for the already-qualified final restore batch."""
import argparse,json,sys
from datetime import datetime,timezone
from pathlib import Path
from prepare import ROOT,file_sha
from w1_session import durable_json
import table_restore_session as writer
import prebattery_gate as gated

HERE=Path(__file__).resolve().parent
PROOF='full-prebattery-gate-smoke-session-20261124T123151125406Z'
PREVIOUS='full-table-restore-session-20261124T115246059570Z'

def proof_fields(proof,manifest):
    if (proof.get('status')!='PREBATTERY_GATE_READ_ONLY_CAMERA_PASSED' or proof.get('storage_data_writes')!=0
        or proof.get('automatic_retries')!=0 or proof.get('records_sent')!=56 or not proof.get('USB_released')
        or proof.get('unit_sha256')!=manifest['unit_sha256']
        or datetime.fromisoformat(proof['board_confirmed_utc'])>=datetime.fromisoformat(proof['stable_low_utc'])
        or datetime.fromisoformat(proof['stable_low_utc'])>=datetime.fromisoformat(proof['finished_utc'])):
        raise ValueError('No matching read-only board-first activation proof')
    samples=proof.get('samples',[])
    if len(samples)!=2 or {r['index'] for r in samples}!={0,3370}:raise ValueError('Activation sample coverage differs')
    for r in samples:
        if (not r['double_read_match'] or not r['source_match'] or r['actual_sha256']!=r['expected_sha256']
            or r['expected_sha256']!=manifest['rows'][r['index']]['sha256']):raise ValueError('Activation samples differ')

def validate(preparation,candidate):
    p,c=Path(preparation).resolve(),Path(candidate).resolve()
    freeze=json.loads((p/'prebattery-continuation-freeze.json').read_text(encoding='utf-8'))
    if freeze['status']!='PREBATTERY_FINAL_CONTINUATION_FROZEN':raise ValueError('Continuation is not frozen')
    for name,digest in freeze['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Continuation source changed')
    for name,digest in freeze['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Continuation evidence changed')
    m,snapshot=writer.validate(p,c);m['_manifest_sha256']=file_sha(c/'manifest.json')
    if c.name!='table-restore-qualified-v2' or writer.resume_history(p,m,snapshot,p/PREVIOUS)!=3371:
        raise ValueError('This entry only completes the closed 3371-row checkpoint')
    proof=json.loads((p/PROOF/'result.json').read_text(encoding='utf-8'));proof_fields(proof,m)
    prep=json.loads((p/'prebattery-continuation-owner-preparation.json').read_text(encoding='utf-8'))
    if (not all(prep.get(k) for k in ('camera_OFF','battery_removed','breakout_separated','camera_data_disconnected','Pico_USB_connected'))
        or not prep['no_normal_OS_since_read_only_test'] or datetime.fromisoformat(prep['utc'])<=datetime.fromisoformat(proof['finished_utc'])):
        raise ValueError('Fresh cold preparation after the read-only test is missing')
    return m,snapshot

def execute(preparation,candidate):
    p=Path(preparation).resolve();validate(p,candidate);gates=[];old=writer.transmit
    report=dict(status='PREPARING',started_utc=datetime.now(timezone.utc).isoformat(),completed=False,
        gate_smoke_proof=PROOF,previous_checkpoint=PREVIOUS,expected_first_index=3371,
        historical_normal_OS_observed=True,final_independent_all_byte_cold_compare_required=True,
        activation_source_sha256=file_sha(Path(gated.__file__)),automatic_retries=0)
    def factory(device,**kwargs):
        gate=gated.BoardGate(device,**kwargs);gates.append(gate);return gate
    def transport(*args,**kwargs):return gated.transmit(*args,**kwargs,gate_factory=factory)
    writer.transmit=transport
    try:
        writer.run(p,candidate,True,p/PREVIOUS);report.update(status='CONTINUATION_ENGINE_RETURNED_VERIFIED',completed=True)
    except BaseException as exc:report.update(status='STOPPED_NO_AUTOMATIC_RETRY',error=str(exc));raise
    finally:
        writer.transmit=old
        report['gates']=[dict(board_confirmed_utc=g.confirmed_utc,stable_low_utc=g.low_ready_utc,
            records_sent=g.records_sent,held_polls=g.held_polls,low_ready=g.low_ready,error=g.error) for g in gates]
        report['finished_utc']=datetime.now(timezone.utc).isoformat()
        durable_json(p/('prebattery-continuation-execution-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json'),report)

def main(preparation,candidate,guide,execute_camera):
    if guide:
        validate(preparation,candidate)
        from prebattery_gate_guide import run
        command=[sys.executable,'-X','utf8','-u','-B',str(Path(__file__)),
            '--preparation',str(Path(preparation).resolve()),'--candidate',str(Path(candidate).resolve()),'--execute','--prepared-cold-camera']
        run(preparation,'完整恢复最后一批',command,False)
    elif execute_camera:execute(preparation,candidate)
    else:
        validate(preparation,candidate)
        print(json.dumps(dict(status='PREBATTERY_FINAL_CONTINUATION_PLAN_VALIDATED',camera_access=False,
            first_index=3371,last_index_exclusive=3744,remaining_MiB=186.5,final_cold_comparison_required=True)))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--guide',action='store_true');p.add_argument('--execute',action='store_true');p.add_argument('--prepared-cold-camera',action='store_true');a=p.parse_args()
    if a.execute and not a.prepared_cold_camera:p.error('Fresh owner cold preparation required')
    main(a.preparation,a.candidate,a.guide,a.execute)
