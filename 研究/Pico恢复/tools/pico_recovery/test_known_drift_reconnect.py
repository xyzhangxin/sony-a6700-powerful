"""Offline fault qualification of the new plan and live-before-image gate."""
import argparse,copy,hashlib,io,json,tempfile
from contextlib import ExitStack,redirect_stdout
from pathlib import Path
from unittest.mock import patch
import known_drift_reconnect as host
from prepare import file_sha,save_json


def main(p,out):
    p=Path(p).resolve();plan=host.load(p/host.PLAN);cases=[]
    with tempfile.TemporaryDirectory(prefix='a6700-drift-qualification-') as tmp:
        d=Path(tmp);host.refuse_replay(d);cases.append('fresh_namespace_allowed')
        attempt=d/(host.PREFIX+'uncertain');attempt.mkdir()
        try:host.refuse_replay(d)
        except ValueError:cases.append('any_prior_attempt_blocks_replay')
        else:raise AssertionError('Replay was allowed')
    # Every altered authorization/catalog/source field is rejected before USB.
    for key,value in [('source_snapshot','other'),('prior_closed_write','other'),('observed_cold_image','other'),
                      ('native_candidate','other'),('start_index',1),('end_index_exclusive',3743),
                      ('maximum_storage_write_calls',3745),('storage_scope_bytes',512),('automatic_retries',1),
                      ('changed_rows',plan['changed_rows'][:-1]),('changed_sectors',108),
                      ('qualified_state',dict(counters=[1,0,0,0],reloads=[10]*3))]:
        bad=copy.deepcopy(plan);bad[key]=value
        try:host.check_plan(p,bad)
        except ValueError:cases.append('reject_plan_'+key)
        else:raise AssertionError('Accepted altered '+key)
    for mode in ('complete','first_mismatch','last_mismatch','unstable_second','short','runtime_state','expired','stop'):
        payloads=[bytes([i+1])*512 for i in range(7)]
        fake=dict(qualified_state=plan['qualified_state'],before_images=[dict(target='nflasha',start_sector=i,sectors=1,sha256=hashlib.sha256(v).hexdigest()) for i,v in enumerate(payloads)])
        calls=[0];state_calls=[0]
        def read(device,target,start,count):
            calls[0]+=1;value=payloads[start]
            if (mode=='first_mismatch' and start==0) or (mode=='last_mismatch' and start==6):return b'x'*512
            if mode=='unstable_second' and calls[0]==2:return b'x'*512
            if mode=='short':return value[:-1]
            return value
        def query(device):
            state_calls[0]+=1
            return dict(counters=[1,0,0,0],reloads=[10]*3) if mode=='runtime_state' else plan['qualified_state']
        with tempfile.TemporaryDirectory(prefix='a6700-drift-gate-') as tmp,ExitStack() as stack:
            d=Path(tmp);r={}
            if mode=='stop':(d/'STOP').write_text('offline stop',encoding='utf-8')
            stack.enter_context(patch.object(host,'read_region',read));stack.enter_context(patch.object(host,'query_state',query))
            with redirect_stdout(io.StringIO()):
                try:host.preflight(None,fake,r,d,0,clock=lambda:111 if mode=='expired' else 0)
                except (ValueError,TimeoutError):assert mode!='complete' and not r.get('live_before_images_verified')
                else:assert mode=='complete' and len(r['live_before_images'])==7 and calls[0]==14 and r['live_before_images_verified']
            if mode in ('expired','stop','runtime_state'):assert calls[0]==0
            if mode in ('first_mismatch','unstable_second','short'):assert calls[0]==2
            if mode=='last_mismatch':assert calls[0]==14
        cases.append('before_image_gate_'+mode)
    # A corrupted acquisition proof must never pass the evidence gate.
    source,cold=p/host.SOURCE,p/host.COLD;proof=host.load(cold/'final-cold-comparison.json')
    for key,value in [('compared_bytes',512),('storage_data_writes',1),('watchdog_control_writes',1),
                      ('cold_boots',2),('USB_released',False),('literal_byte_comparison_complete',False),
                      ('changed_chunks',proof['changed_chunks'][:-1])]:
        bad=copy.deepcopy(proof);bad[key]=value
        try:host.check_comparison(source,cold,bad)
        except ValueError:cases.append('reject_comparison_'+key)
        else:raise AssertionError('Accepted incomplete proof '+key)
    result=dict(status='KNOWN_DRIFT_HOST_FAULT_QUALIFICATION_PASSED',case_count=len(cases),cases=cases,
                camera_access=False,physical_storage_writes=0,watchdog_control_writes=0,
                host_source_sha256=file_sha(Path(host.__file__)),test_source_sha256=file_sha(Path(__file__)),
                plan_sha256=file_sha(p/host.PLAN),unchanged_native_manifest_sha256=file_sha(p/'oneboot-restore-candidate/manifest.json'))
    save_json(out,result);print(json.dumps(dict(status=result['status'],case_count=len(cases))))


if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--preparation',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    v=a.parse_args();main(v.preparation,v.output)
