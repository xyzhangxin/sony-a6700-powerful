"""No-device rejection tests for activation evidence and adapter cleanup."""
import argparse,copy,json,tempfile
from pathlib import Path
from unittest.mock import patch
import prebattery_continue as entry
from prepare import save_json,file_sha

def main(preparation,output):
    p=Path(preparation);proof=json.loads((p/entry.PROOF/'result.json').read_text(encoding='utf-8'))
    m=json.loads((p/'table-restore-qualified-v2/manifest.json').read_text(encoding='utf-8'));entry.proof_fields(proof,m);cases=['valid_hardware_proof']
    for name,key,value in [('wrong_status','status','FAILED'),('writes','storage_data_writes',1),('unit','unit_sha256','wrong'),
        ('short_stream','records_sent',55),('USB_held','USB_released',False),('no_low','stable_low_utc',proof['board_confirmed_utc'])]:
        changed=copy.deepcopy(proof);changed[key]=value
        try:entry.proof_fields(changed,m)
        except ValueError:pass
        else:raise AssertionError('Accepted '+name)
        cases.append('reject_'+name)
    for field,value in [('source_match',False),('double_read_match',False),('actual_sha256','wrong')]:
        changed=copy.deepcopy(proof);changed['samples'][0][field]=value
        try:entry.proof_fields(changed,m)
        except ValueError:pass
        else:raise AssertionError('Accepted '+field)
        cases.append('reject_'+field)
    original=entry.writer.transmit
    for failure in (False,True):
        with tempfile.TemporaryDirectory(prefix='a6700-prebattery-offline-') as tmp:
            def engine(*args):
                assert entry.writer.transmit is not original
                if failure:raise RuntimeError('synthetic stopped engine')
            with patch.object(entry,'validate',return_value=None),patch.object(entry.writer,'run',side_effect=engine):
                try:entry.execute(tmp,'unused')
                except RuntimeError:assert failure
                else:assert not failure
            assert entry.writer.transmit is original
            records=list(Path(tmp).glob('prebattery-continuation-execution-*.json'));assert len(records)==1
            r=json.loads(records[0].read_text(encoding='utf-8'));assert r['completed'] is (not failure) and not r['gates']
            assert r['final_independent_all_byte_cold_compare_required'] and not r['automatic_retries']
        cases.append('restores_shared_transport_after_'+('exception' if failure else 'success'))
    save_json(output,dict(status='PREBATTERY_CONTINUATION_OFFLINE_PASSED',case_count=len(cases),cases=cases,
        camera_access=False,physical_storage_writes=0,entry_source_sha256=file_sha(Path(entry.__file__)),test_source_sha256=file_sha(Path(__file__))))
    print(json.dumps(dict(status='PREBATTERY_CONTINUATION_OFFLINE_PASSED',case_count=len(cases))))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();main(a.preparation,a.output)
