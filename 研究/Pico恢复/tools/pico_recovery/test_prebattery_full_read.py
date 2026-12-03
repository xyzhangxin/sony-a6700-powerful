"""Local byte-comparison integrity and read-engine adapter cleanup tests."""
import argparse,copy,hashlib,json,tempfile
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
import prebattery_full_read as entry
from prepare import save_json,file_sha

def main(output):
    cases=[]
    with tempfile.TemporaryDirectory(prefix='a6700-cold-compare-test-') as tmp:
        root=Path(tmp);src=root/'source';dst=root/'cold';src.mkdir();dst.mkdir();rows=[]
        for i in range(2):
            data=bytes([17+i])*1024;name=f'chunk-{i}.raw';(src/name).write_bytes(data);(dst/name).write_bytes(data)
            rows.append(dict(target='nflasha',start_sector=i*2,sectors=2,file=name,sha256=hashlib.sha256(data).hexdigest()))
        a=dict(chunks=rows);b=copy.deepcopy(a)
        result=entry.compare_chunk_files(src,dst,a,b);assert result['compared_bytes']==2048 and not result['changed_chunks'];cases.append('identical_all_bytes')
        b['chunks'].reverse();assert not entry.compare_chunk_files(src,dst,a,b)['changed_chunks'];cases.append('order_independent_coverage')
        data=b'X'+(dst/'chunk-0.raw').read_bytes()[1:];(dst/'chunk-0.raw').write_bytes(data)
        b=copy.deepcopy(a);b['chunks'][0]['sha256']=hashlib.sha256(data).hexdigest()
        result=entry.compare_chunk_files(src,dst,a,b);assert result['compared_bytes']==2048 and len(result['changed_chunks'])==1;cases.append('collects_difference_without_truncating_coverage')
        def reject(name,left,right):
            try:entry.compare_chunk_files(src,dst,left,right)
            except ValueError:pass
            else:raise AssertionError('Accepted '+name)
            cases.append('reject_'+name)
        reject('changed_cold_file_with_stale_hash',a,a)
        c=copy.deepcopy(b);c['chunks'].pop();reject('missing_interval',a,c)
        c=copy.deepcopy(b);c['chunks'].append(copy.deepcopy(c['chunks'][0]));reject('duplicate_interval',a,c)
        c=copy.deepcopy(b);c['chunks'][0]['file']='../outside.raw';reject('path_escape',a,c)
        (dst/'chunk-0.raw').write_bytes(b'short');reject('truncated_cold_file',a,b)
        (dst/'chunk-0.raw').write_bytes(bytes([17])*1024)
        (src/'chunk-1.raw').write_bytes(b'Z'*1024);reject('changed_source_with_stale_hash',a,a)
    original_transport,original_connect=entry.reader.transmit,entry.reader.connect
    for failure in (False,True):
        with tempfile.TemporaryDirectory(prefix='a6700-cold-adapter-test-') as tmp:
            def engine(*args):
                assert entry.reader.transmit is not original_transport
                with entry.reader.connect(None) as device:assert device=='fake read-only connection'
                if failure:raise RuntimeError('synthetic read stop')
                (Path(tmp)/'full-three-backup-session-test').mkdir()
            @contextmanager
            def connection(*args,**kwargs):yield 'fake read-only connection'
            with patch.object(entry,'validate',return_value=None),patch.object(entry.reader,'run',side_effect=engine),patch.object(entry.reader,'connect',connection),patch.object(entry,'compare_acquisition',return_value=dict(status='FULL_COLD_COMPARE_COMPLETE',changed_chunks=[])):
                try:entry.execute(tmp,'unused')
                except RuntimeError:assert failure
                else:assert not failure
                assert entry.reader.transmit is original_transport and entry.reader.connect is connection
            reports=list(Path(tmp).glob('prebattery-full-read-execution-*.json'));assert len(reports)==1
            r=json.loads(reports[0].read_text(encoding='utf-8'));assert r['completed'] is (not failure)
            assert r['storage_data_writes']==0 and r['USB_read_contexts_closed']==1
        cases.append('restores_shared_reader_after_'+('exception' if failure else 'success'))
    assert entry.reader.connect is original_connect
    save_json(output,dict(status='PREBATTERY_FULL_READ_OFFLINE_PASSED',case_count=len(cases),cases=cases,camera_access=False,
        physical_storage_writes=0,entry_source_sha256=file_sha(Path(entry.__file__)),test_source_sha256=file_sha(Path(__file__))))
    print(json.dumps(dict(status='PREBATTERY_FULL_READ_OFFLINE_PASSED',case_count=len(cases))))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args();main(a.output)
