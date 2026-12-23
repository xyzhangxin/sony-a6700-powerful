"""Actual input-reader threads do not consume between-boot preparation ACKs."""
import argparse,json,queue
from pathlib import Path
from operator_power_gate import PowerGate,transmit
from test_operator_power_gate import Device
from prepare import file_sha,save_json
def main(output):
    cases=[];q=queue.Queue()
    for line in ('CAMERA_POWERED\n','PREPARED_NO_NORMAL_BOOT\n','CAMERA_POWERED\n'):q.put(line)
    gates=[]
    def factory(device,**kwargs):
        g=PowerGate(device,reader=q.get,**kwargs);gates.append(g);return g
    for n in range(2):
        d=Device([False,True,True,True]);transmit(d,[b'fixed-record'],1,say=lambda *a,**k:None,gate_factory=factory)
        assert d.records==[b'fixed-record'] and gates[-1].confirmed_utc and d.carriers[-1] is False
        if n==0:assert q.get_nowait()=='PREPARED_NO_NORMAL_BOOT\n'
    assert q.empty();cases.append('two_boots_one_reader_per_power_confirmation')
    q.put('CANCEL\n');d=Device([False,True])
    try:transmit(d,[b'not-sent'],1,say=lambda *a,**k:None,gate_factory=factory)
    except RuntimeError:pass
    else:raise AssertionError('Cancel accepted')
    assert not d.records and d.carriers[-1] is False;cases.append('real_input_cancel_before_records')
    d=Device([False,True])
    try:transmit(d,[b'not-sent'],.06,say=lambda *a,**k:None,gate_factory=factory)
    except TimeoutError:pass
    else:raise AssertionError('Unconfirmed input accepted')
    assert not d.records and d.carriers[-1] is False;q.put('CANCEL\n');cases.append('real_input_wait_times_out_and_releases')
    report=dict(status='OPERATOR_GATE_INPUT_INTEGRATION_PASSED',cases=cases,case_count=len(cases),camera_access=False,physical_storage_writes=0,source_sha256=file_sha(Path(__file__)))
    save_json(output,report);print(json.dumps({k:report[k] for k in ('status','case_count')}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args();main(a.output)
