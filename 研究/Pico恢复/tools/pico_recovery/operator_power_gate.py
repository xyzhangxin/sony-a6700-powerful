"""Operator-confirmed, debounced activation using the frozen Pico transport."""
import sys,threading,time
from datetime import datetime,timezone
from w1_session import transmit as core_transmit

class PowerGate:
    def __init__(self,device,reader=None,say=print):
        self.device=device;self.reader=reader or sys.stdin.readline;self.say=say
        self.event=threading.Event();self.error=None;self.baseline=True;self.high_count=0
        self.reader_started=False;self.records_sent=0;self.held_polls=0;self.confirmed_utc=None
    def __getattr__(self,name):return getattr(self.device,name)
    def accept(self,line):
        if line.strip()!='CAMERA_POWERED':self.error='Physical camera power preparation was not confirmed'
        else:self.confirmed_utc=datetime.now(timezone.utc).isoformat()
        self.event.set()
    def start_reader(self):
        if self.reader_started:return
        self.reader_started=True
        def read():
            try:self.accept(self.reader())
            except BaseException as exc:self.error=str(exc);self.event.set()
        threading.Thread(target=read,daemon=True).start()
    def sense(self):
        if self.baseline:
            self.baseline=False;return self.device.sense()
        if self.error:raise RuntimeError(self.error)
        if not self.event.is_set():self.held_polls+=1;return False
        high=self.device.sense();self.high_count=self.high_count+1 if high else 0
        return self.high_count>=3
    def send_record(self,record):
        if not self.event.is_set() or self.error or self.confirmed_utc is None:
            raise RuntimeError('No record before operator power confirmation')
        self.device.send_record(record);self.records_sent+=1

def transmit(device,records,timeout,*,clock=time.monotonic,sleep=time.sleep,say=print,gate_factory=PowerGate):
    gate=gate_factory(device,say=say)
    def report(message,**kwargs):
        say(message,**kwargs)
        if message.startswith('ARMED'):
            say('WAITING_OPERATOR_POWER_CONFIRMATION; insert breakout, battery and ON, then press the confirmation button',flush=True)
            gate.start_reader()
    try:return core_transmit(gate,records,timeout,clock=clock,sleep=sleep,say=report)
    finally:
        say('OPERATOR_GATE_RESULT confirmed='+str(gate.confirmed_utc is not None)+' records='+str(gate.records_sent)+' held_polls='+str(gate.held_polls),flush=True)
