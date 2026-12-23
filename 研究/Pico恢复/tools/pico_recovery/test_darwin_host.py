"""Strict state parsing and countdown classification; no device calls."""
import argparse,json
from pathlib import Path
from darwin_runtime_session import decode_state,declining_counter
from prepare import save_json,file_sha

def main(output):
    good=dict(okay='',info=['counters @200026fc: ff 00 ff 00','reloads  @2000003c: 00 0a 00'])
    assert decode_state(good)==dict(counters=[255,0,255,0],reloads=[0,10,0]);cases=['fixed_state_parse']
    for r in [dict(okay='unexpected',info=good['info']),dict(okay='',info=good['info']+[good['info'][0]]),dict(okay='',info=['counters @200026fc: 00','reloads  @2000003c: 00 0a 00']),dict(okay='',info=[]),dict(okay='',info=['counters @200026fc: gg 00 ff 00',good['info'][1]])]:
        try:decode_state(r)
        except ValueError:pass
        else:raise AssertionError('Malformed state accepted')
        cases.append('reject_malformed_'+str(len(cases)))
    for values,expected in [([255,255,255,255],False),([0,0,0,0],False),([10,9,8,7],True),([255,254,253,252],False),([5,8,4,3],False),([10,9,8],False)]:
        samples=[dict(counters=[v,255,0,0],reloads=[0,0,0]) for v in values];assert declining_counter(samples)==expected;cases.append('counter_pattern_'+str(len(cases)))
    save_json(output,dict(status='DARWIN_READ_HOST_PASSED',case_count=len(cases),cases=cases,camera_access=False,physical_storage_writes=0,watchdog_control_writes=0,
        host_source_sha256=file_sha(Path(__file__).with_name('darwin_runtime_session.py')),test_source_sha256=file_sha(Path(__file__))))
    print(json.dumps(dict(status='DARWIN_READ_HOST_PASSED',case_count=len(cases))))

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--output',type=Path,required=True);v=a.parse_args();main(v.output)
