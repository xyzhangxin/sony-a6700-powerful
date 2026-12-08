"""Execute accelerated injectable writer including prefix guards, offline."""
import argparse,json
from pathlib import Path
from unittest.mock import patch
from test_native import load
from test_sha256_accel import setup_cpu
import test_full_restore_native as original
from prepare import file_sha,save_json

def case(directory,snapshot,cid,index=99,fault=None,commands=None,supported=True):
    states=[]
    def configured(path):
        vm,symbols=load(path);states.append(setup_cpu(vm,symbols,supported));return vm,symbols
    with patch.object(original,'load',configured):
        r=original.dispatch_case(directory,snapshot,cid,index,fault,commands)
    for state in states:assert state['cptr']==0x400
    r['CPTR_EL3_restored']=True;r['CPU_SHA2_supported']=supported
    return r

def main(preparation,plan):
    p,plan=Path(preparation).resolve(),Path(plan).resolve();m=json.loads((plan/'plan.json').read_text(encoding='utf-8'))
    snapshot=p/m['snapshot_directory'];source=json.loads((snapshot/'manifest.json').read_text(encoding='utf-8'))
    cid=bytes.fromhex(source['identity']['cid_register_bytes']);cases=[];manifests={};elfs={}
    for item in m['batches']:
        d=plan/item['directory'];original.image_matches(d)
        manifests[str(item['number'])]=file_sha(d/'manifest.json');elfs[str(item['number'])]=file_sha(d/'full-write.elf')
        assert manifests[str(item['number'])]==item['manifest_sha256'];cases.append(dict(name='injectable_ELF_'+str(item['number']),result='passed'))
    first=plan/m['batches'][0]['directory'];last=plan/m['batches'][-1]['directory']
    cases.append(case(first,snapshot,cid))
    for fault in ('unit','capacity','cache','user_wp','boot_wp','boot_wp_status','boot_config',
        'table_corruption','short_receive','data_hash','late_resume','late_commit','select','write','status','read','readback_hash'):
        cases.append(case(first,snapshot,cid,fault=fault));print('FAST_NATIVE_CASE '+fault,flush=True)
    lm=json.loads((last/'manifest.json').read_text(encoding='utf-8'))
    for dev in (1,2):
        i=next(i for i,r in enumerate(lm['rows']) if r['dev']==dev and r['start']==0)
        cases.append(case(last,snapshot,cid,i))
    fm=json.loads((first/'manifest.json').read_text(encoding='utf-8'))
    nonzero=next(i for i,r in enumerate(fm['rows']) if i>=99 and r['sha256']!='07854d2fef297a06ba81685e660c332de36d5d18d546927d30daad6d7fda1541')
    cases.append(case(first,snapshot,cid,nonzero))
    for cmd in ('getvar:product','flash:nflasha','download:00080000','reboot','oem full stage 1',
        'oem full resume 00000200','oem full resume 00000000','oem full resume 00000062','oem full resume 00000063 extra','oem exec 0'):
        cases.append(case(first,snapshot,cid,commands=[cmd]))
    cases.append(case(first,snapshot,cid,commands=['oem full resume 00000063'],supported=False))
    cases.append(case(first,snapshot,cid,commands=['oem full resume 00000063','oem full stage','oem full commit','oem full commit']))
    cases.append(original.mmio_large_write(first/'full-write.elf'));cases.append(original.mmio_large_write(first/'full-write.elf',True))
    report=dict(status='FULL_FAST_NATIVE_PASSED',camera_access=False,physical_storage_writes=0,cases=cases,case_count=len(cases),
        all_ELF_bytes_match_injectable_images=True,plan_sha256=file_sha(plan/'plan.json'),
        manifest_sha256=manifests,ELF_sha256=elfs,source_sha256=file_sha(Path(__file__)),
        inherited_test_sha256=file_sha(Path(original.__file__)))
    save_json(plan/'native-qualification.json',report);print(json.dumps({k:report[k] for k in ('status','case_count')}))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--plan',type=Path,required=True)
    a=p.parse_args();main(a.preparation,a.plan)
