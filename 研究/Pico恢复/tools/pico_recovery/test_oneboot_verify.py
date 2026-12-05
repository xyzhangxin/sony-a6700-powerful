"""Cold-reader interval integrity, stop and unstable-data failure boundaries."""
import argparse,hashlib,io,json,tempfile
from contextlib import ExitStack,redirect_stdout
from pathlib import Path
from unittest.mock import patch
import oneboot_verify_session as reader
from prepare import save_json,file_sha

def main(output):
    ordered=[('nflashaB0',0,1),('nflasha',0,2)];data={'nflashaB0':b'A'*512,'nflasha':b'B'*1024}
    ref=dict(chunks=[dict(target=t,start_sector=s,sectors=n,sha256=hashlib.sha256(data[t]).hexdigest()) for t,s,n in ordered]);cases=[]
    for mode in ('success','missing_interval','duplicate_interval','unstable','short','state_change','stop','expired','known_difference'):
        with tempfile.TemporaryDirectory(prefix='a6700-continuous-read-test-') as tmp,ExitStack() as stack:
            d=Path(tmp);calls=[0]
            if mode=='stop':(d/'STOP').write_text('offline stop',encoding='utf-8')
            def read(device,target,start,count):
                calls[0]+=1;raw=data[target]
                if mode=='short':return raw[:-1]
                if mode=='unstable' and calls[0]==2:return bytes([raw[0]^1])+raw[1:]
                if mode=='known_difference' and target=='nflasha':return b'C'*1024
                return raw
            for name,fn in [('read_region',read),('query_state',lambda *a:dict(counters=[1,0,0,0] if mode=='state_change' else [0]*4,reloads=[10]*3))]:stack.enter_context(patch.object(reader,name,fn))
            jobs=ordered[:-1] if mode=='missing_interval' else ordered+[ordered[0]] if mode=='duplicate_interval' else ordered
            r=dict(chunks=[],MCU_reads=[])
            with redirect_stdout(io.StringIO()):
                try:reader.collect(None,d,ref,jobs,r,0,clock=lambda:850 if mode=='expired' else 1)
                except (ValueError,TimeoutError):assert mode not in ('success','known_difference')
                else:assert mode in ('success','known_difference')
            if mode=='success':assert len(r['chunks'])==2 and all(v['source_match'] for v in r['chunks']) and calls[0]==4
            elif mode=='known_difference':assert len(r['chunks'])==2 and r['chunks'][0]['source_match'] and not r['chunks'][1]['source_match']
            else:assert not r['chunks']
        cases.append(mode)
    save_json(output,dict(status='CONTINUOUS_COLD_READ_HOST_PASSED',case_count=len(cases),cases=cases,camera_access=False,physical_storage_writes=0,
        reader_source_sha256=file_sha(Path(reader.__file__)),test_source_sha256=file_sha(Path(__file__))))
    print(json.dumps(dict(status='CONTINUOUS_COLD_READ_HOST_PASSED',case_count=len(cases))))

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--output',type=Path,required=True);v=a.parse_args();main(v.output)
