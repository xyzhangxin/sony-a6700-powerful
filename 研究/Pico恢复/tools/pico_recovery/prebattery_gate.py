"""Confirm the attached, unpowered camera before automatic power-edge send."""
import time
from datetime import datetime,timezone
from operator_power_gate import PowerGate,transmit as gated_transmit

class BoardGate(PowerGate):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs);self.low_count=0;self.low_ready=False;self.low_ready_utc=None;self.board_ack_time=None
    def accept(self,line):
        if line.strip()=='BOARD_CONNECTED':
            self.board_ack_time=time.monotonic();super().accept('CAMERA_POWERED')
        else:super().accept('CANCEL')
    def sense(self):
        if self.baseline:self.baseline=False;return self.device.sense()
        if self.error:raise RuntimeError(self.error)
        if not self.event.is_set():self.held_polls+=1;return False
        high=self.device.sense()
        if not self.low_ready:
            self.low_count=0 if high else self.low_count+1
            if self.low_count>=3:
                self.low_ready=True;self.low_ready_utc=datetime.now(timezone.utc).isoformat();self.high_count=0
                self.say('READY_FOR_BATTERY; stable low baseline with breakout connected; insert battery and ON now',flush=True)
            elif time.monotonic()-self.board_ack_time>10:raise RuntimeError('Connected unpowered camera did not present a stable LOW baseline; no records sent')
            return False
        self.high_count=self.high_count+1 if high else 0;return self.high_count>=3
    def send_record(self,record):
        if not self.low_ready or self.high_count<3:raise RuntimeError('No record before stable unpowered baseline and power edge')
        super().send_record(record)

def transmit(device,records,timeout,*,say=print,gate_factory=BoardGate,**kwargs):
    def translate(message,**kw):
        if message.startswith('WAITING_OPERATOR_POWER_CONFIRMATION'):
            message='WAITING_BOARD_CONFIRMATION; attach breakout only, keep battery out, then confirm'
        elif message.startswith('OPERATOR_GATE_RESULT'):message=message.replace('OPERATOR_GATE_RESULT','PREBATTERY_GATE_RESULT',1)
        say(message,**kw)
    return gated_transmit(device,records,timeout,say=translate,gate_factory=gate_factory,**kwargs)
