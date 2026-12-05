"""Fault injection against the bounded host transaction; no USB or camera."""
import argparse,copy,io,json,tempfile
from contextlib import ExitStack,redirect_stdout
from pathlib import Path
from unittest.mock import patch
import cold_drift_repair as repair
import full_restore_session as shared
from prepare import save_json,file_sha

def main(preparation,output):
    p=Path(preparation).resolve();plan=json.loads((p/repair.PLAN).read_text(encoding='utf-8'))
    m=json.loads((p/'table-restore-qualified-v2/manifest.json').read_text(encoding='utf-8'));snapshot=p/repair.SOURCE;cold=p/repair.COLD
    repair.layout(plan,m);cases=['sealed_26_row_layout']
    for key,value in [('first_index',258),('last_index_exclusive',plan['last_index_exclusive']+32),('rows',[]),('guard_indexes',[]),('maximum_storage_write_calls',27),('changed_indexes',[plan['first_index']-1]),('observed_rows',[])]:
        bad=copy.deepcopy(plan);bad[key]=value
        try:repair.layout(bad,m)
        except (ValueError,IndexError):pass
        else:raise AssertionError('Accepted bad '+key)
        cases.append('reject_layout_'+key)
    live=dict(cid_sha256=m['unit_sha256'],cache_enabled=False,user_capacity_sectors=3817472,boot_partition_bytes=4194304);ext=bytearray(512);ext[179]=8
    repair.live_identity(live,ext,m)
    for key,value in [('cid_sha256','other'),('cache_enabled',True),('user_capacity_sectors',1),('boot_partition_bytes',0)]:
        bad=dict(live);bad[key]=value
        try:repair.live_identity(bad,ext,m)
        except ValueError:pass
        else:raise AssertionError('Accepted bad identity '+key)
        cases.append('reject_identity_'+key)
    for index in (171,173,174,179):
        bad=bytearray(ext);bad[index]=1
        try:repair.live_identity(live,bad,m)
        except ValueError:pass
        else:raise AssertionError('Accepted protection '+str(index))
        cases.append('reject_protection_'+str(index))
    for mode in ('success','bad_target','bad_guard','unstable_read','expired','stop','stage_error','uncertain_commit','bad_post_read','bad_post_guard'):
        memory={m['rows'][v['index']]['start']:repair.raw_row(cold,m['rows'][v['index']]) for v in plan['observed_rows']}
        expected={r['global_index']:repair.source_data(snapshot,r) for r in plan['rows']};state=dict(commits=0,reads=0,stages=0,cursor=plan['first_index'])
        if mode in ('bad_target','bad_guard'):
            index=plan['first_index'] if mode=='bad_target' else plan['guard_indexes'][0];start=m['rows'][index]['start'];memory[start]=bytes([memory[start][0]^1])+memory[start][1:]
        def read(device,target,start,count):
            assert target=='nflasha' and count%1024==0;state['reads']+=1;data=b''.join(memory[s] for s in range(start,start+count,1024))
            if mode=='unstable_read' and state['reads']==2:data=bytes([data[0]^1])+data[1:]
            return data
        def stage(device,batch,index,writes,data):
            assert batch==0 and index==state['cursor'] and writes==state['commits'] and data==expected[index];state['stages']+=1;state['staged']=data
            if mode=='stage_error':raise IOError('synthetic incomplete stage')
        def commit(device,batch,next_index,writes):
            assert batch==0 and next_index==state['cursor']+1 and writes==state['commits']+1
            index=state['cursor'];memory[m['rows'][index]['start']]=state['staged'];state['commits']+=1;state['cursor']+=1
            if mode=='uncertain_commit':raise IOError('synthetic lost commit receipt')
            if state['cursor']==plan['last_index_exclusive'] and mode in ('bad_post_read','bad_post_guard'):
                index=plan['first_index'] if mode=='bad_post_read' else plan['guard_indexes'][1];start=m['rows'][index]['start'];memory[start]=bytes([memory[start][0]^1])+memory[start][1:]
            return dict(batch=0,next_index=next_index,storage_write_calls=writes,status_code=0)
        def pause(device,batch,index,writes):
            assert index==plan['last_index_exclusive'] and writes==26
            return dict(batch=batch,next_index=index,storage_write_calls=writes,status_code=0)
        with tempfile.TemporaryDirectory(prefix='a6700-drift-transaction-test-') as tmp,ExitStack() as stack:
            d=Path(tmp)
            if mode=='stop':(d/'STOP').write_text('offline fixture',encoding='utf-8')
            for module,name,fn in [(repair,'read_region',read),(shared,'read_region',read),(repair,'manifest_fixed',lambda *a:None),(repair,'resume_fixed',lambda *a:None),(repair,'stage_fixed',stage),(repair,'commit_fixed',commit),(repair,'pause_fixed',pause)]:stack.enter_context(patch.object(module,name,fn))
            r=dict(storage_write_attempts=0,confirmed_storage_write_calls=0,independently_double_read_rows=0)
            with redirect_stdout(io.StringIO()):
                try:repair.transaction(None,p,plan,m,snapshot,d,r,0,clock=lambda:100 if mode=='expired' else 1)
                except (ValueError,TimeoutError,IOError):assert mode!='success'
                else:assert mode=='success'
            if mode=='success':
                assert r['confirmed_storage_write_calls']==26 and r['independently_double_read_rows']==26 and r['guards_after_double_read_match']
                events=[json.loads(s) for s in (d/'write-journal.jsonl').read_text().splitlines()];assert len(events)==52
                assert [v['index'] for v in events[::2]]==list(range(plan['first_index'],plan['last_index_exclusive']))
            elif mode=='uncertain_commit':assert state['commits']==1 and r['storage_write_attempts']==1 and r['confirmed_storage_write_calls']==0
            elif mode in ('bad_post_read','bad_post_guard'):assert state['commits']==26 and 'pause_receipt' not in r
            else:assert state['commits']==0 and r['storage_write_attempts']==0
        cases.append('transaction_'+mode)
    save_json(output,dict(status='COLD_DRIFT_REPAIR_HOST_PASSED',case_count=len(cases),cases=cases,camera_access=False,physical_storage_writes=0,
        repair_source_sha256=file_sha(Path(repair.__file__)),test_source_sha256=file_sha(Path(__file__)),plan_sha256=file_sha(p/repair.PLAN)))
    print(json.dumps(dict(status='COLD_DRIFT_REPAIR_HOST_PASSED',case_count=len(cases))))

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--preparation',type=Path,required=True);a.add_argument('--output',type=Path,required=True);v=a.parse_args();main(v.preparation,v.output)
