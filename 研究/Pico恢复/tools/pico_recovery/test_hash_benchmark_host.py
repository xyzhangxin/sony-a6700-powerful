"""Strict RAM benchmark framing and immutable prefix audit; no hardware."""
import argparse,hashlib,json
from pathlib import Path
from prepare import ROOT,file_sha,save_json
from prefix99 import validate_prefix
from hash_benchmark_session import benchmark
HERE=Path(__file__).resolve().parent
class Fake:
    def __init__(self,fault=None):
        data=bytes((i*17+(i>>8)*13+3)&255 for i in range(512*1024));h=hashlib.sha256(data).hexdigest()
        cpu=b'INFOBENCHCPU 00000003 00001000 00000000 00000001'
        ticks=b'INFOBENCHTICKS 00010000 00400000 00008000 003d0900'
        self.responses=[b'DATA00080000',cpu,ticks,*[(f'INFO{p}{i} '+h[i*32:(i+1)*32]).encode() for p in ('BENCHS','BENCHA') for i in (0,1)],b'OKAYRAM hash benchmark complete'];self.writes=[]
        if fault=='length':self.responses[0]=b'DATA00000200'
        if fault=='digest':self.responses[3]=b'INFOBENCHS0 '+b'0'*32
        if fault=='duplicate':self.responses[4]=self.responses[3]
        if fault=='bad_cpu':self.responses[1]=cpu[:-1]+b'2'
        if fault=='bad_clock':self.responses[2]=ticks[:-8]+b'00000001'
        if fault=='fail':self.responses[-1]=b'FAILstopped'
        if fault=='odd_field':self.responses[2]=ticks+b' 0'
        self.fault=fault
    def write(self,endpoint,data,timeout):
        assert endpoint==1;self.writes.append(data);return len(data)-(self.fault=='short_data' and len(data)>64)
    def read(self,endpoint,size,timeout):assert endpoint==0x81 and size==64;return self.responses.pop(0)
def main(preparation,candidate):
    p,candidate=Path(preparation).resolve(),Path(candidate).resolve();cases=[]
    result=benchmark(Fake());assert result['hashes_match_python'] and result['SHA2_supported'];cases.append('valid')
    for fault in ('length','digest','duplicate','bad_cpu','bad_clock','fail','odd_field','short_data'):
        try:benchmark(Fake(fault))
        except (ValueError,IOError):cases.append('reject_'+fault)
        else:raise AssertionError(fault)
    validate_prefix(p);cases.append('prefix99_evidence_and_snapshot_unchanged')
    report=dict(status='HASH_BENCHMARK_HOST_PASSED',cases=cases,case_count=len(cases),camera_access=False,physical_storage_writes=0,source_sha256=file_sha(Path(__file__)))
    save_json(candidate/'host-qualification.json',report)
    sources=[HERE/name for name in ('hash_benchmark_session.py','test_hash_benchmark_host.py','prefix99.py','recovery_runtime_guide.py')]
    evidence=[candidate/'manifest.json',candidate/'native-qualification.json',candidate/'host-qualification.json',p/'sha-accel-offline-2/qualification.json',p/'full-slow-prefix-audit.json',p/'full-restore-host-freeze.json']
    freeze=dict(source_bindings={str(s.relative_to(ROOT)):file_sha(s) for s in sources},evidence_bindings={str(s.relative_to(p)):file_sha(s) for s in evidence})
    save_json(p/'hash-benchmark-host-freeze.json',freeze);print(json.dumps({k:report[k] for k in ('status','case_count')}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    a=p.parse_args();main(a.preparation,a.candidate)
