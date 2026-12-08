"""Offline fixed-table framing and read-only lifetime release checks."""
import argparse,json
from pathlib import Path
from table_protocol import manifest_fixed,resume_fixed,stats,validate_candidate
from test_full_restore_host import Endpoint,status,rejected
from prepare import ROOT,file_sha,save_json
HERE=Path(__file__).resolve().parent
def main(preparation,candidate):
    p,d=Path(preparation).resolve(),Path(candidate).resolve();m,_=validate_candidate(p,d,False);cases=[]
    table=(d/'fixed-table.bin').read_bytes()
    dev=Endpoint([b'DATA00028380',status(0,259,0),b'OKAYfixed full catalog authenticated']);manifest_fixed(dev,table)
    assert dev.commands==[b'oem full manifest',table];cases.append('authenticated_table_fixed_length')
    for response in (b'DATA00028381',b'FAILstopped',b'OKAY'):
        device=Endpoint([response]);rejected(lambda:manifest_fixed(device,table));assert device.commands==[b'oem full manifest'];cases.append('reject_manifest_'+response[:4].decode())
    for index in (258,3744):
        device=Endpoint([]);rejected(lambda index=index:resume_fixed(device,index));assert not device.commands;cases.append('reject_resume_'+str(index))
    for index in (259,512,3743):
        device=Endpoint([status(0,index,0),b'OKAYfull resume fixed index accepted']);resume_fixed(device,index);cases.append('resume_'+str(index))
    response=[b'INFOFULLAGE 0002bf20',status(0,259,0),b'OKAYfixed full catalog alive']
    assert stats(Endpoint(response))['age_ms']==180000;cases.append('native_age180_seconds')
    for bad in ([b'INFOFULLAGE invalid',response[1],response[2]],[response[0],status(0,259,1),response[2]],
        [response[0],status(0,260,0),response[2]],[b'FAILnot_authenticated'],[response[0],response[1],b'OKAYother']):
        rejected(lambda bad=bad:stats(Endpoint(bad)));cases.append('reject_bad_native_status_'+str(len(cases)))
    assert (d/'table-payload.bin').read_bytes()==(p/'table-lifetime-independent-v2/table-payload.bin').read_bytes();cases.append('independent_readonly_rebuild')
    assert (p/'table-restore-qualified-v2/table-payload.bin').read_bytes()==(p/'table-restore-independent-v2/table-payload.bin').read_bytes();cases.append('independent_fixed_writer_rebuild')
    report=dict(status='TABLE_LIFETIME_HOST_PASSED',case_count=len(cases),cases=cases,camera_access=False,physical_storage_writes=0,source_sha256=file_sha(Path(__file__)))
    save_json(d/'host-qualification.json',report)
    sources=[HERE/n for n in ('table_protocol.py','table_lifetime_session.py','test_table_host.py','fixed_runner_guide.py','prefix259.py')]
    evidence=[d/'manifest.json',d/'native-qualification.json',d/'host-qualification.json',p/'full-prefix259-audit.json',p/'sha-aligned-qualified-v2/aligned-qualification.json']
    save_json(p/'table-lifetime-host-freeze.json',dict(source_bindings={str(f.relative_to(ROOT)):file_sha(f) for f in sources},evidence_bindings={str(f.relative_to(p)):file_sha(f) for f in evidence}))
    print(json.dumps({k:report[k] for k in ('status','case_count')}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    a=p.parse_args();main(a.preparation,a.candidate)
