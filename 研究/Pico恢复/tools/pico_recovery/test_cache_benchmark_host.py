"""Strict timing report, exact register restoration and prefix evidence tests."""
import argparse,hashlib,json
from pathlib import Path
from cache_benchmark_session import benchmark
from prefix259 import validate
from prepare import ROOT,file_sha,save_json
HERE=Path(__file__).resolve().parent
class Fake:
    def __init__(self,fault=None):
        pattern=bytes((i*17+(i>>8)*13+3)&255 for i in range(512*1024));h=hashlib.sha256(pattern).hexdigest();z=hashlib.sha256(bytes(len(pattern))).hexdigest()
        self.responses=[b'DATA00080000',b'INFOCACHECPU 00000003 30c50830 00000000 00000001',
            b'INFOCACHET0 00001000 00008000 00000400 003d0900',b'INFOCACHET1 00010000 00000800 00000000 00000000',
            b'INFOCACHECFG 30c50830 30c51830 30c50830 00000000']
        self.responses += [(f'INFO{prefix}{i} '+digest[i*32:(i+1)*32]).encode() for prefix,digest in (('CACHEH0',h),('CACHEH1',h),('CACHER0',z),('CACHER1',z)) for i in (0,1)]
        self.responses += [b'OKAYRAM cache benchmark complete'];self.fault=fault
        if fault=='length':self.responses[0]=b'DATA00000200'
        if fault=='clock':self.responses[2]=self.responses[2][:-8]+b'00000001'
        if fault=='restore':self.responses[4]=b'INFOCACHECFG 30c50830 30c51830 30c51830 00000000'
        if fault=='duplicate':self.responses[6]=self.responses[5]
        if fault=='digest':self.responses[5]=b'INFOCACHEH00 '+b'0'*32
        if fault=='read_digest':self.responses[9]=b'INFOCACHER00 '+b'f'*32
        if fault=='fail':self.responses[-1]=b'FAILstopped'
    def read(self,ep,size,timeout):return self.responses.pop(0)
    def write(self,ep,data,timeout):return len(data)-(self.fault=='short' and len(data)>64)
def main(preparation,candidate):
    p,candidate=Path(preparation).resolve(),Path(candidate).resolve();cases=[]
    assert benchmark(Fake())['SCTLR_EL3_restored'];cases.append('valid')
    for fault in ('length','clock','restore','duplicate','digest','read_digest','fail','short'):
        try:benchmark(Fake(fault))
        except (ValueError,IOError):cases.append('reject_'+fault)
        else:raise AssertionError(fault)
    validate(p,create=True);cases.append('prefix259_original_and_new_intents_audited')
    assert (candidate/'cache-probe.bin').read_bytes()==(p/'cache-benchmark-independent-rebuild/cache-probe.bin').read_bytes();cases.append('independent_binary_rebuild')
    report=dict(status='CACHE_PROBE_HOST_PASSED',case_count=len(cases),cases=cases,camera_access=False,physical_storage_writes=0,source_sha256=file_sha(Path(__file__)))
    save_json(candidate/'host-qualification.json',report)
    sources=[HERE/name for name in ('cache_benchmark_session.py','test_cache_benchmark_host.py','prefix259.py','single_recovery_guide.py')]
    evidence=[candidate/'manifest.json',candidate/'native-qualification.json',candidate/'host-qualification.json',p/'full-prefix259-audit.json',p/'full-fast-host-freeze.json']
    save_json(p/'cache-benchmark-host-freeze.json',dict(source_bindings={str(s.relative_to(ROOT)):file_sha(s) for s in sources},evidence_bindings={str(s.relative_to(p)):file_sha(s) for s in evidence}))
    print(json.dumps({k:report[k] for k in ('status','case_count')}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    a=p.parse_args();main(a.preparation,a.candidate)
