"""Freeze the qualified private W2 pair for concrete owner review, offline."""
import argparse,json
from datetime import datetime,timezone
from pathlib import Path
from prepare import ROOT,REPO,file_sha
from w1_session import durable_json
from w2_session import validate_w2,validate_execution_freeze,boot_records

def freeze(preparation,pair):
    preparation,pair=Path(preparation).resolve(),Path(pair).resolve()
    plan,p,identity,original,marker,manifests,payloads=validate_w2(preparation,pair)
    if any(preparation.glob('w2-*-commit-attempted.json')) or (preparation/'w2-owner-authorization.json').exists():
        raise ValueError('Do not refreeze an authorized or attempted W2 stage')
    native=preparation/'w2-native-qualification-accepted/qualification.json'
    host_path=preparation/'w2-host-qualification-accepted.json'
    q=json.loads(host_path.read_text(encoding='utf-8'));here=Path(__file__).resolve().parent
    if (q['status']!='W2_HOST_AND_CLOSEOUT_QUALIFICATION_PASSED' or q['camera_access']
        or q['physical_storage_writes']!=0 or q['case_count']!=55 or len(q['cases'])!=55
        or any(row['result']!='passed' for row in q['cases'])
        or q['pair_sha256']!=file_sha(pair/'pair.json')):
        raise ValueError('Host qualification incomplete')
    for key,name in (('host_source_sha256','w2_session.py'),('guide_source_sha256','w2_guide.py'),
        ('audit_source_sha256','audit_w2_cold.py'),('test_source_sha256','test_w2_host.py')):
        if q[key]!=file_sha(here/name):raise ValueError('Qualified host/guide/auditor changed')
    for phase in ('marker','restore'):
        if (pair/phase/'w2.bin').read_bytes()!=(preparation/'w2-pair-independent-rebuild'/phase/'w2.bin').read_bytes():
            raise ValueError('Independent rebuild does not match')
    runtime=set(here.glob('*.py'))|set(here.glob('*.inc'))|set(here.glob('*.c'))
    runtime.update((REPO/'源码/核心').glob('*.py'))
    runtime.update((REPO/'应用/src/a6700_unlock').rglob('*.py'))
    runtime.add(ROOT/'.analysis-venv/Lib/site-packages/libusb_package/libusb-1.0.dll')
    for relative in ('serial/__init__.py','serial/serialwin32.py','serial/serialutil.py',
        'serial/tools/list_ports.py','serial/tools/list_ports_windows.py','usb/core.py','usb/util.py','usb/backend/libusb1.py'):
        runtime.add(ROOT/'.analysis-venv/Lib/site-packages'/relative)
    frozen=dict(status='W2_PAIR_READY_FOR_OWNER_REVIEW',prepared_utc=datetime.now(timezone.utc).isoformat(),
        pair_sha256=file_sha(pair/'pair.json'),host_source_sha256=file_sha(here/'w2_session.py'),
        guide_source_sha256=file_sha(here/'w2_guide.py'),audit_source_sha256=file_sha(here/'audit_w2_cold.py'),
        runtime_source_bindings={str(path.relative_to(ROOT)):file_sha(path) for path in sorted(runtime)},
        qualification_bindings={str(path.relative_to(preparation)):file_sha(path) for path in (native,host_path)},
        offline_native_cases=44,offline_host_and_closeout_cases=55,independent_rebuild_bytes_identical=True,
        roles={phase:dict(binary_sha256=manifests[phase]['binary']['sha256'],records=len(boot_records(payloads[phase])))
            for phase in ('marker','restore')},
        permitted_stage='W2-marker-cold-restore',target_lba=p['write_target_lba'],unique_writable_sectors=1,
        bytes_per_write=512,maximum_total_storage_writes=2,maximum_writes_per_phase=1,
        preparation_sequence=['cold preparation','fixed marker write','owner-confirmed full power removal',
            'fresh Pico boot, read marker, restore exact original','owner-confirmed full power removal',
            'fresh read-only Pico boot and original/guard verification','normal camera function acceptance'],
        ordinary_camera_boot_between_marker_and_restore=False,MSC_required=False,
        approval_received=False,W2_physical_storage_writes_executed=0,
        failed_normal_boot_recovery_verified=False,multi_sector_restore_verified=False,whole_device_restore_verified=False)
    path=preparation/'w2-host-freeze.json';durable_json(path,frozen)
    validate_execution_freeze(preparation,pair)
    status_path=preparation/'preparation-status.json'
    status=json.loads(status_path.read_text(encoding='utf-8'))
    status.update(updated_utc=datetime.now(timezone.utc).isoformat(),
        status='W1_PASSED_W2_OFFLINE_PAIR_READY_FOR_OWNER_REVIEW',
        next='Await exact W2 marker/cold-restore pair approval, then physical cold preparation',
        W2_native_cases=44,W2_host_and_closeout_cases=55,W2_owner_authorized=False,
        W2_hardware_executed=False,W2_review_package=path.name)
    status_path.write_text(json.dumps(status,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(status=frozen['status'],native_cases=44,host_cases=55,camera_access=False,
        physical_W2_writes=0,unique_writable_sectors=1,maximum_writes=2,package_sha256=file_sha(path)),ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--pair',type=Path,required=True)
    a=p.parse_args();freeze(a.preparation,a.pair)
