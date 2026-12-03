"""One cold read-only timing probe plus double read of the completed prefix."""
import argparse,hashlib,json,re,sys,time
from datetime import datetime,timezone
from pathlib import Path
from prepare import ROOT,file_sha
from build_hash_benchmark import PRODUCT
from full_backup_session import validate_reader,parse_full_info
from prefix99 import validate_prefix
from full_restore_session import compare_group,send_literal
from w1_session import durable_json,device_lock,default_state_dir,LIBUSB,Pico,transmit,boot_records,connect,query
HERE=Path(__file__).resolve().parent

def benchmark(device):
    data=bytes((i*17+(i>>8)*13+3)&255 for i in range(512*1024));send_literal(device,b'oem benchmark hash')
    if bytes(device.read(0x81,64,timeout=15000))!=b'DATA00080000':raise ValueError('Benchmark fixed length differs')
    if device.write(1,data,timeout=30000)!=len(data):raise IOError('Short RAM-only benchmark transfer')
    lines={}
    for _ in range(7):
        r=bytes(device.read(0x81,64,timeout=30000))
        if r.startswith(b'INFO'):
            parts=r[4:].decode('ascii').split();key=parts[0]
            if key in lines:raise ValueError('Duplicate benchmark field')
            lines[key]=parts[1:];continue
        if r!=b'OKAYRAM hash benchmark complete':raise ValueError('Benchmark completion differs')
        break
    else:raise ValueError('Benchmark reply budget exceeded')
    expected={'BENCHCPU','BENCHTICKS','BENCHS0','BENCHS1','BENCHA0','BENCHA1'}
    if set(lines)!=expected:raise ValueError('Benchmark report incomplete')
    for k in expected:
        if len(lines[k])!=(4 if k in ('BENCHCPU','BENCHTICKS') else 1):raise ValueError('Bad benchmark field shape')
        if any(not re.fullmatch('[0-9a-f]{'+('8' if k in ('BENCHCPU','BENCHTICKS') else '32')+'}',v) for v in lines[k]):
            raise ValueError('Bad benchmark field format')
    digest=hashlib.sha256(data).hexdigest()
    if any(''.join(lines[prefix+str(i)][0] for i in (0,1))!=digest for prefix in ('BENCHS','BENCHA')):
        raise ValueError('Camera scalar/accelerated SHA differs from hashlib')
    el,lo,hi,ce=[int(v,16) for v in lines['BENCHCPU']];rx,scalar,auto,hz=[int(v,16) for v in lines['BENCHTICKS']]
    if hz!=4000000 or not rx or not scalar or not auto or ce not in (0,1) or el>3:raise ValueError('Invalid benchmark counters')
    return dict(bytes=len(data),current_EL=el,ID_AA64ISAR0_EL1=(hi<<32)|lo,SHA2_supported=bool(ce),
        receive_seconds=rx/hz,scalar_SHA_seconds=scalar/hz,automatic_SHA_seconds=auto/hz,
        SHA_speedup=scalar/auto,hashes_match_python=True,sha256=digest)

def validate(preparation,candidate):
    p,candidate=Path(preparation).resolve(),Path(candidate).resolve()
    if candidate.parent!=p:raise ValueError('Benchmark outside private preparation')
    m=json.loads((candidate/'manifest.json').read_text(encoding='utf-8'));q=json.loads((candidate/'native-qualification.json').read_text(encoding='utf-8'))
    if (m['product']!=PRODUCT or m['storage_data_writes'] or q['status']!='HASH_BENCHMARK_NATIVE_PASSED'
        or q['manifest_sha256']!=file_sha(candidate/'manifest.json') or q['ELF_sha256']!=file_sha(candidate/'hash-probe.elf')
        or q['source_sha256']!=file_sha(HERE/'test_hash_benchmark.py')
        or file_sha(candidate/'hash-probe.bin')!=m['binary']['sha256']):raise ValueError('Unqualified benchmark image')
    for name,digest in m['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Benchmark build source changed')
    for name,digest in m['generated_source_bindings'].items():
        if file_sha(candidate/'source'/name)!=digest:raise ValueError('Benchmark source changed')
    f=json.loads((p/'hash-benchmark-host-freeze.json').read_text(encoding='utf-8'))
    for name,digest in f['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Benchmark host binding changed')
    for name,digest in f['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Benchmark evidence changed')
    return m

def run(preparation,candidate):
    p,candidate=Path(preparation).resolve(),Path(candidate).resolve();m=validate(p,candidate)
    plan,snapshot,rows,audit=validate_prefix(p)
    d=p/('full-hash-check-session-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));d.mkdir()
    r=dict(status='PREPARING',storage_data_writes=0,automatic_retries=0,groups=[],
        benchmark_manifest_sha256=file_sha(candidate/'manifest.json'),prefix_audit_sha256=file_sha(p/'full-slow-prefix-audit.json'),
        snapshot_manifest_sha256=plan['snapshot_manifest_sha256'],started_utc=datetime.now(timezone.utc).isoformat())
    print('PRIVATE_REPORT '+str(d),flush=True)
    try:
        with device_lock(default_state_dir()):
            import serial
            from serial.tools import list_ports
            ports=[v.device for v in list_ports.comports() if (v.vid,v.pid)==(0x2e8a,0x000a)]
            if len(ports)!=1:raise ValueError('Expected one fixed Pico')
            def pause(seconds):
                if (d/'STOP').exists():raise RuntimeError('Owner stopped RAM probe')
                time.sleep(seconds)
            with serial.Serial(ports[0],115200,timeout=5,write_timeout=5,exclusive=True) as stream:
                transmit(Pico(stream),boot_records((candidate/'hash-probe.bin').read_bytes()),180,sleep=pause)
            sent=time.monotonic()
        print('WAITING_RAM_USB_ENUMERATION; swap now, preserving battery and ON',flush=True)
        with device_lock(default_state_dir()):
            import usb.core,usb.backend.libusb1
            backend=usb.backend.libusb1.get_backend(find_library=lambda _:str(LIBUSB))
            while True:
                found=list(usb.core.find(find_all=True,idVendor=0x18d1,idProduct=0x4ee0,backend=backend))
                if len(found)==1:break
                if len(found)>1 or time.monotonic()-sent>60 or (d/'STOP').exists():raise TimeoutError('Benchmark handoff stopped')
                time.sleep(.2)
            with connect(LIBUSB) as device:
                if query(device,'getvar:product')['okay']!=PRODUCT:raise ValueError('Wrong benchmark product')
                live,ext=parse_full_info(query(device,'oem partition')['info'])
                if live['cid_sha256']!=plan['unit_sha256'] or live['cache_enabled']:raise ValueError('Wrong benchmark unit/cache')
                r['identity_sha256']=live['cid_sha256'];r['benchmark']=benchmark(device)
                durable_json(d/'timing.json',r['benchmark']);print('HASH_TIMING '+json.dumps(r['benchmark']),flush=True)
                for i in range(0,99,32):
                    if time.monotonic()-sent>90 or (d/'STOP').exists():raise TimeoutError('Benchmark cold-read guard')
                    result=compare_group(device,snapshot,rows[i:i+32]);r['groups'].append(result)
                    durable_json(d/f'cold-prefix-{i:02d}.json',result);print(f'FULL_PROGRESS cold prefix {min(i+32,99)}/99',flush=True)
        r.update(status='HASH_BENCHMARK_AND_PREFIX_COLD_CHECK_PASSED',prefix_rows=99,prefix_bytes=99*512*1024,
            independent_cold_check_complete=True,elapsed_seconds=round(time.monotonic()-sent,3),USB_released=True)
        print(json.dumps({k:r[k] for k in ('status','prefix_rows','storage_data_writes','elapsed_seconds')},ensure_ascii=False),flush=True)
    except BaseException as exc:r.update(status='STOPPED_NO_AUTOMATIC_RETRY',error=str(exc));raise
    finally:r['finished_utc']=datetime.now(timezone.utc).isoformat();durable_json(d/'result.json',r)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--prepared-cold-camera',action='store_true');a=p.parse_args()
    if not a.prepared_cold_camera:p.error('Owner cold preparation required')
    run(a.preparation,a.candidate)
