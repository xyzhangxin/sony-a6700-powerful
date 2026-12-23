"""Disconnected edges, baseline, power edge and between-boot input ordering."""
import argparse,json,queue
from pathlib import Path
from prebattery_gate import BoardGate,transmit
from test_operator_power_gate import Device
from prepare import file_sha,save_json
def main(output):
    cases=[];d=Device([False,True]);g=BoardGate(d);assert not g.sense()
    for _ in range(300):assert not g.sense()
    assert not d.records;cases.append('unattached_high_never_sends')
    d=Device([False,False,False,False,True,True,True]);messages=[];g=BoardGate(d,say=lambda *a,**k:messages.append(a[0]));assert not g.sense();g.accept('BOARD_CONNECTED')
    for _ in range(3):assert not g.sense()
    assert g.low_ready and any(s.startswith('READY_FOR_BATTERY') for s in messages)
    assert not g.sense() and not g.sense() and g.sense();g.send_record(b'fixed');assert d.records==[b'fixed'];cases.append('confirmed_board_low_then_automatic_power_edge')
    d=Device([False,True]);g=BoardGate(d);assert not g.sense();g.accept('BOARD_CONNECTED')
    for _ in range(50):assert not g.sense()
    assert not g.low_ready and not d.records;cases.append('high_before_unpowered_baseline_rejected')
    d=Device([False]);g=BoardGate(d);assert not g.sense();g.accept('CAMERA_POWERED')
    try:g.sense()
    except RuntimeError:pass
    else:raise AssertionError('Wrong confirmation accepted')
    cases.append('post_power_token_rejected')
    for mode in ('confirm','never','cancel','baseline_high'):
        d=Device([mode=='baseline_high',False,False,False,True,True,True]);clock=[0.0];holder=[]
        class TestGate(BoardGate):
            def __init__(self,*a,**k):super().__init__(*a,**k);holder.append(self)
            def start_reader(self):self.reader_started=True
        def sleep(seconds):
            clock[0]+=seconds
            if holder and clock[0]>=.09 and not holder[0].event.is_set() and mode in ('confirm','cancel'):
                holder[0].accept('BOARD_CONNECTED' if mode=='confirm' else 'CANCEL')
            if holder and not holder[0].low_ready:assert not d.records
        try:transmit(d,[b'one',b'two'],.3,clock=lambda:clock[0],sleep=sleep,say=lambda *a,**k:None,gate_factory=TestGate)
        except (RuntimeError,TimeoutError):assert mode!='confirm' and not d.records
        else:assert mode=='confirm' and d.records==[b'one',b'two']
        assert d.carriers[-1] is False and d.pulls==2;cases.append('release_on_'+mode)
    q=queue.Queue()
    for line in ('BOARD_CONNECTED','PREPARED_NO_NORMAL_BOOT','BOARD_CONNECTED'):q.put(line)
    def factory(device,**kwargs):return BoardGate(device,reader=q.get,**kwargs)
    for i in range(2):
        d=Device([False,False,False,False,True,True,True]);transmit(d,[b'fixed'],1,say=lambda *a,**k:None,gate_factory=factory)
        assert d.records==[b'fixed']
        if i==0:assert q.get_nowait()=='PREPARED_NO_NORMAL_BOOT'
    assert q.empty();cases.append('two_boot_input_threads_preserve_preparation_ack')
    report=dict(status='PREBATTERY_GATE_OFFLINE_PASSED',case_count=len(cases),cases=cases,camera_access=False,physical_storage_writes=0,source_sha256=file_sha(Path(__file__)),gate_source_sha256=file_sha(Path(__file__).with_name('prebattery_gate.py')))
    save_json(output,report);print(json.dumps({k:report[k] for k in ('status','case_count')}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args();main(a.output)
