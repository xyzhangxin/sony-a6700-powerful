"""Whole-catalog host sequencing and fault stops with a simulated device."""
import argparse,io,json,tempfile
from contextlib import ExitStack,redirect_stdout
from pathlib import Path
from unittest.mock import patch
import oneboot_restore_session as host
from prepare import save_json,file_sha

class Wire:
    def __init__(self,bad=None):
        self.writes=[];self.bad=bad
        self.replies=[b'DATA00028380',b'INFOFULLSTAT 00000000 00000000 00000000 00000000',b'OKAYfixed full catalog authenticated',b'INFOFULLSTAT 00000000 00000000 00000000 00000000',b'OKAYfull resume fixed index accepted']
        if bad=='length':self.replies[0]=b'DATA00080000'
        if bad=='legacy_index':self.replies[1]=b'INFOFULLSTAT 00000000 00000103 00000000 00000000'
    def write(self,ep,data,timeout):
        assert ep==1;self.writes.append(data)
        return len(data)-(1 if self.bad=='short_catalog' and len(data)==164736 else 0)
    def read(self,ep,count,timeout):assert ep==0x81 and count==64;return self.replies.pop(0)

def main(preparation,candidate,output):
    p,c=Path(preparation).resolve(),Path(candidate).resolve();m=json.loads((c/'manifest.json').read_text(encoding='utf-8'));cases=[]
    wire=Wire();host.manifest_and_start(wire,b'x'*164736);assert wire.writes[0]==b'oem full manifest' and wire.writes[-1]==b'oem full resume 00000000';cases.append('fixed_zero_start_protocol')
    for mode in ('length','legacy_index','short_catalog'):
        wire=Wire(mode)
        try:host.manifest_and_start(wire,b'x'*164736)
        except (ValueError,IOError):pass
        else:raise AssertionError('Accepted '+mode)
        assert wire.writes.count(b'oem full manifest')==1 and b'oem full resume 00000000' not in wire.writes;cases.append('reject_'+mode+'_without_resend')
    qualified=dict(counters=[0,0,0,0],reloads=[10,10,10]);marker=b'fixed simulated row'
    for mode in ('complete3744','state_mismatch','state_changes','expired','stop','stage_error','uncertain_commit','bad_double_read'):
        clock=[850.0 if mode=='expired' else 0.0];state=dict(stage=0,commit=0,queries=0,pause=0)
        def query(device):
            state['queries']+=1
            return dict(counters=[1,0,0,0],reloads=[10,10,10]) if mode=='state_mismatch' or (mode=='state_changes' and state['queries']>=3) else qualified
        def stage(device,batch,index,writes,data):
            assert index==state['commit'] and writes==index and batch==0 and data is marker;state['stage']+=1
            if mode=='stage_error':raise IOError('synthetic short stage')
        def commit(device,batch,next_index,writes):
            assert next_index==state['commit']+1 and writes==next_index;state['commit']+=1;clock[0]+=.1
            if mode=='uncertain_commit':raise IOError('synthetic lost receipt')
            return dict(batch=0,next_index=next_index,storage_write_calls=writes,status_code=0)
        def group(device,snapshot,rows):
            if mode=='bad_double_read':raise ValueError('synthetic group mismatch')
            assert len(rows)<=32 and len({r['dev'] for r in rows})==1
            ordered=sorted(rows,key=lambda r:r['start'])
            return dict(row_indexes=[r['global_index'] for r in rows],dev=ordered[0]['dev'],start=ordered[0]['start'],sectors=sum(r['sectors'] for r in rows),sha256='synthetic',independent_double_read=True)
        def pause(device,batch,index,writes):
            assert index==writes==state['commit']==3744;state['pause']+=1
            return dict(batch=0,next_index=3744,storage_write_calls=3744,status_code=0)
        with tempfile.TemporaryDirectory(prefix='a6700-oneboot-host-test-') as tmp,ExitStack() as stack:
            d=Path(tmp)
            if mode=='stop':(d/'STOP').write_text('offline stop',encoding='utf-8')
            for name,fn in [('query_state',query),('manifest_and_start',lambda *a:None),('source_data',lambda *a:marker),('stage_fixed',stage),('commit_fixed',commit),('compare_group',group),('pause_fixed',pause)]:stack.enter_context(patch.object(host,name,fn))
            r=dict(storage_write_attempts=0,confirmed_storage_write_calls=0,independently_double_read_rows=0,groups=[])
            with redirect_stdout(io.StringIO()):
                try:host.transfer(None,p,c,m,p/m['snapshot_directory'],d,r,0,qualified,clock=lambda:clock[0])
                except (ValueError,IOError,TimeoutError):assert mode!='complete3744'
                else:assert mode=='complete3744'
            if mode=='complete3744':
                assert state['stage']==state['commit']==r['independently_double_read_rows']==3744 and state['pause']==1
                events=[json.loads(v) for v in (d/'write-journal.jsonl').read_text().splitlines()];assert len(events)==7488
                assert [v['index'] for v in events[::2]]==list(range(3744))
                assert [i for g in r['groups'] for i in g['row_indexes']]==list(range(3744)) and len(r['groups'])==119
            elif mode=='uncertain_commit':assert state['commit']==1 and r['storage_write_attempts']==1 and r['confirmed_storage_write_calls']==0
            elif mode=='bad_double_read':assert state['commit']==32 and state['pause']==0
            elif mode=='state_changes':assert 0<state['commit']<3744 and state['pause']==0
            else:assert state['commit']==0 and r['storage_write_attempts']==0
        cases.append('whole_image_'+mode)
    save_json(output,dict(status='ONEBOOT_HOST_QUALIFICATION_PASSED',case_count=len(cases),cases=cases,camera_access=False,physical_storage_writes=0,
        watchdog_control_writes=0,host_source_sha256=file_sha(Path(host.__file__)),test_source_sha256=file_sha(Path(__file__)),candidate_manifest_sha256=file_sha(c/'manifest.json')))
    print(json.dumps(dict(status='ONEBOOT_HOST_QUALIFICATION_PASSED',case_count=len(cases))))

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--preparation',type=Path,required=True);a.add_argument('--candidate',type=Path,required=True);a.add_argument('--output',type=Path,required=True);v=a.parse_args();main(v.preparation,v.candidate,v.output)
