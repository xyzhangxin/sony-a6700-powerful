"""No records for disconnected HIGH, cancellation, timeout or noisy samples."""
import argparse,json
from pathlib import Path
import operator_power_gate as gate
from prepare import file_sha,save_json

class Device:
    def __init__(self,senses):self.values=iter(senses);self.last=False;self.records=[];self.carriers=[];self.pulls=0
    def ping(self):pass
    def carrier(self,value):self.carriers.append(value)
    def disable_pull(self):self.pulls+=1
    def sense(self):self.last=next(self.values,self.last);return self.last
    def send_record(self,data):self.records.append(data)

def main(out):
    cases=[]
    d=Device([False,True]);g=gate.PowerGate(d);assert not g.sense()
    for _ in range(200):assert not g.sense()
    try:g.send_record(b'x')
    except RuntimeError:pass
    else:raise AssertionError('Unconfirmed record')
    assert not d.records;cases.append('empty_input_high_held_for_200_polls')
    g.accept('CAMERA_POWERED\n');assert not g.sense() and not g.sense() and g.sense();g.send_record(b'x');assert d.records==[b'x'];cases.append('confirmed_three_high_samples_then_send')
    d=Device([False,True,False,True,True,False,True,True,True]);g=gate.PowerGate(d);assert not g.sense();g.accept('CAMERA_POWERED')
    assert [g.sense() for _ in range(8)]==[False,False,False,False,False,False,False,True];cases.append('intermittent_high_does_not_trigger')
    for mode in ('confirm','never','cancel','baseline_high'):
        d=Device([mode=='baseline_high',True]);clock=[0.0];holder=[]
        class TestGate(gate.PowerGate):
            def __init__(self,*a,**k):super().__init__(*a,**k);holder.append(self)
            def start_reader(self):self.reader_started=True
        def sleep(seconds):
            clock[0]+=seconds
            if holder and clock[0]>=.09 and not holder[0].event.is_set() and mode in ('confirm','cancel'):
                holder[0].accept('CAMERA_POWERED' if mode=='confirm' else 'CANCEL')
            if holder and not holder[0].event.is_set():assert not d.records
        try:gate.transmit(d,[b'one',b'two'],.2,clock=lambda:clock[0],sleep=sleep,say=lambda *a,**k:None,gate_factory=TestGate)
        except (RuntimeError,TimeoutError):assert mode!='confirm' and not d.records
        else:assert mode=='confirm' and d.records==[b'one',b'two']
        assert d.carriers[-1] is False and d.pulls==2;cases.append('core_finally_releases_'+mode)
    p=Path(out);report=dict(status='OPERATOR_POWER_GATE_OFFLINE_PASSED',cases=cases,case_count=len(cases),camera_access=False,physical_storage_writes=0,
        source_sha256=file_sha(Path(__file__)),gate_source_sha256=file_sha(Path(gate.__file__)))
    save_json(p,report);print(json.dumps({k:report[k] for k in ('status','case_count')}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args();main(a.output)
