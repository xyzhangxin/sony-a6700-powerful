"""Independent three-boot acquisition, then offline full-source comparison.

Uses the frozen full reader and its existing USB engine. Only activation and
USB-release notifications are adapted. A mismatch is retained for diagnosis.
"""
import argparse,hashlib,json,sys
from contextlib import contextmanager
from datetime import datetime,timezone
from pathlib import Path
from prepare import ROOT,file_sha
from w1_session import durable_json
from full_backup_session import validate_snapshot
import full_three_read as reader
import prebattery_gate as gated

HERE=Path(__file__).resolve().parent
SOURCE='full-three-backup-session-20261123T171120628896Z'
LAST='full-table-restore-session-20261124T123648753115Z'
GATE_PROOF='full-prebattery-gate-smoke-session-20261124T123151125406Z'

def chunk_map(manifest):
    result={}
    for row in manifest['chunks']:
        key=(row['target'],row['start_sector'],row['sectors'])
        if key in result:raise ValueError('Duplicate comparison interval')
        result[key]=row
    return result

def compare_chunk_files(source,cold,a,b):
    source,cold=Path(source).resolve(),Path(cold).resolve();left,right=chunk_map(a),chunk_map(b)
    if not left or left.keys()!=right.keys():raise ValueError('Comparison interval coverage differs')
    changed=[];compared=0
    for key,row in left.items():
        other=right[key];src=(source/row['file']).resolve();dst=(cold/other['file']).resolve();expected=key[2]*512
        if src.parent!=source or dst.parent!=cold or src.stat().st_size!=expected or dst.stat().st_size!=expected:
            raise ValueError('Comparison path or byte length differs')
        h1,h2=hashlib.sha256(),hashlib.sha256();equal=True;count=0
        with src.open('rb') as f1,dst.open('rb') as f2:
            while True:
                x,y=f1.read(1024*1024),f2.read(1024*1024)
                if not x and not y:break
                h1.update(x);h2.update(y);count+=len(x)
                if x!=y:equal=False
        if count!=expected or h1.hexdigest()!=row['sha256'] or h2.hexdigest()!=other['sha256']:
            raise ValueError('Stored comparison file changed since acquisition')
        if not equal:changed.append(dict(target=key[0],start_sector=key[1],sectors=key[2],source_sha256=h1.hexdigest(),actual_sha256=h2.hexdigest()))
        compared+=expected
    return dict(compared_bytes=compared,changed_chunks=changed,literal_byte_comparison_complete=True)

def compare_acquisition(preparation,cold):
    p,cold=Path(preparation).resolve(),Path(cold).resolve();source=p/SOURCE
    a=json.loads((source/'manifest.json').read_text(encoding='utf-8'))
    a=validate_snapshot(source,a['identity']);b=validate_snapshot(cold,a['identity'])
    if b['reader_manifest_sha256']!=file_sha(p/'full-read-candidate/manifest.json'):raise ValueError('Wrong independent cold reader')
    last=json.loads((p/LAST/'result.json').read_text(encoding='utf-8'))
    if datetime.fromisoformat(b['started_utc'])<=datetime.fromisoformat(last['finished_utc']):raise ValueError('Cold acquisition predates final write')
    comparison=compare_chunk_files(source,cold,a,b)
    if comparison['compared_bytes']!=1962934272:raise ValueError('Full physical byte coverage missing')
    result=dict(b);result.update(comparison,reference_manifest_sha256=file_sha(source/'manifest.json'),
        cold_acquisition_manifest_sha256=file_sha(cold/'manifest.json'),comparison_phase='offline after independent cold acquisition',
        comparison_finished_utc=datetime.now(timezone.utc).isoformat(),
        status='FULL_COLD_COMPARE_DIFFERENCES_FOUND' if comparison['changed_chunks'] else 'FULL_COLD_COMPARE_COMPLETE',
        independent_all_byte_comparison_complete=not comparison['changed_chunks'])
    durable_json(cold/'final-cold-comparison.json',result)
    print(json.dumps(dict(status=result['status'],compared_bytes=result['compared_bytes'],changed_chunks=len(result['changed_chunks']),storage_data_writes=0)),flush=True)
    return result

def validate(preparation,candidate):
    p,c=Path(preparation).resolve(),Path(candidate).resolve();f=json.loads((p/'prebattery-full-read-freeze.json').read_text(encoding='utf-8'))
    if f['status']!='PREBATTERY_FINAL_FULL_READ_FROZEN':raise ValueError('Final reader workflow is not frozen')
    for name,digest in f['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Final read workflow source changed')
    for name,digest in f['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Final read workflow evidence changed')
    audit=json.loads((p/'full-restore3744-write-chain-audit.json').read_text(encoding='utf-8'))
    if audit['total_full_restore_write_calls']!=3744 or not audit['all_native_receipts_and_host_double_reads_match']:
        raise ValueError('Full write chain is not closed')
    for name,digest in audit['evidence_sha256'].items():
        if file_sha(p/name)!=digest:raise ValueError('Audited write evidence changed')
    prep=json.loads((p/'prebattery-full-read-owner-preparation.json').read_text(encoding='utf-8'))
    last=json.loads((p/LAST/'result.json').read_text(encoding='utf-8'))
    if (not prep['prepared_cold_camera'] or not prep['no_normal_OS_since_last_write']
        or datetime.fromisoformat(prep['utc'])<=datetime.fromisoformat(last['finished_utc'])):
        raise ValueError('Cold preparation after final write is missing')
    reader.validate_cycle_host(p);reader.validate_reader(p,c)

def execute(preparation,candidate):
    p=Path(preparation).resolve();validate(p,candidate);gates=[];old_transmit,old_connect=reader.transmit,reader.connect
    known={d.name for d in p.glob('full-three-backup-session-*')};released=[0]
    report=dict(started_utc=datetime.now(timezone.utc).isoformat(),completed=False,storage_data_writes=0,automatic_retries=0)
    def factory(device,**kwargs):
        gate=gated.BoardGate(device,**kwargs);gates.append(gate);return gate
    def transport(*args,**kwargs):
        def say(message,**kw):
            if message.startswith('ARMED'):message='ARMED: attach breakout only; keep battery out until the next prompt'
            print(message,**kw)
        return gated.transmit(*args,**kwargs,gate_factory=factory,say=say)
    @contextmanager
    def connection(*args,**kwargs):
        with old_connect(*args,**kwargs) as device:yield device
        released[0]+=1;print('COLD_READ_USB_RELEASED; OFF, disconnect camera data, remove battery now',flush=True)
    reader.transmit,reader.connect=transport,connection
    try:
        reader.run(p,candidate,True,None)
        created=[d for d in p.glob('full-three-backup-session-*') if d.name not in known]
        if len(created)!=1:raise ValueError('Ambiguous independent cold acquisition')
        cold=created[0];report['cold_acquisition']=cold.name
        comparison=compare_acquisition(p,cold);report.update(completed=True,status=comparison['status'])
        if comparison['changed_chunks']:raise ValueError('Cold image differs; see saved complete comparison, no writes or retries')
    except BaseException as exc:report.update(error=str(exc));raise
    finally:
        reader.transmit,reader.connect=old_transmit,old_connect
        report['gates']=[dict(board_confirmed_utc=g.confirmed_utc,stable_low_utc=g.low_ready_utc,
            records_sent=g.records_sent,held_polls=g.held_polls,low_ready=g.low_ready,error=g.error) for g in gates]
        report['USB_read_contexts_closed']=released[0];report['finished_utc']=datetime.now(timezone.utc).isoformat()
        durable_json(p/('prebattery-full-read-execution-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json'),report)

def main(preparation,candidate,guide,execute_camera):
    if guide:
        validate(preparation,candidate)
        from prebattery_full_read_guide import run
        command=[sys.executable,'-X','utf8','-u','-B',str(Path(__file__)),'--preparation',str(Path(preparation).resolve()),
            '--candidate',str(Path(candidate).resolve()),'--execute','--prepared-cold-camera']
        run(preparation,'恢复后全量冷启动核验（三批）',command,True)
    elif execute_camera:execute(preparation,candidate)
    else:
        validate(preparation,candidate);print(json.dumps(dict(status='PREBATTERY_FINAL_FULL_READ_PLAN_VALIDATED',camera_access=False,storage_data_writes=0,cold_boots=3)))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--guide',action='store_true');p.add_argument('--execute',action='store_true');p.add_argument('--prepared-cold-camera',action='store_true');a=p.parse_args()
    if a.execute and not a.prepared_cold_camera:p.error('Fresh owner cold preparation required')
    main(a.preparation,a.candidate,a.guide,a.execute)
