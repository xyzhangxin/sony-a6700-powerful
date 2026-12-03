"""Frozen workflow adapter; only replaces activation with the power gate."""
from datetime import datetime,timezone
from pathlib import Path
from prepare import ROOT,file_sha
from w1_session import durable_json
import operator_power_gate as gated

def execute(preparation,module,callback):
    p=Path(preparation).resolve();gates=[];old=module.transmit
    def factory(device,**kwargs):
        gate=gated.PowerGate(device,**kwargs);gates.append(gate);return gate
    def transport(*args,**kwargs):return gated.transmit(*args,**kwargs,gate_factory=factory)
    report=dict(workflow_source=str(Path(module.__file__).resolve().relative_to(ROOT)),gate_source_sha256=file_sha(Path(gated.__file__)),
        started_utc=datetime.now(timezone.utc).isoformat(),completed=False)
    module.transmit=transport
    try:
        result=callback();report['completed']=True;return result
    finally:
        module.transmit=old
        report['gates']=[dict(confirmed_utc=g.confirmed_utc,records_sent=g.records_sent,held_polls=g.held_polls,required_consecutive_high_samples=3,error=g.error) for g in gates]
        report['finished_utc']=datetime.now(timezone.utc).isoformat()
        durable_json(p/('power-gate-execution-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'.json'),report)
