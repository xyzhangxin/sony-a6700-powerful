"""One read-only cache timing probe and fresh double read of all 259 rows."""
import argparse,hashlib,json,re,time
from pathlib import Path
from datetime import datetime,timezone
from prepare import ROOT,file_sha
from build_cache_benchmark import PRODUCT
from prefix259 import validate as validate_prefix
from full_backup_session import parse_full_info
from full_restore_session import compare_group,send_literal
from w1_session import durable_json,device_lock,default_state_dir,LIBUSB,Pico,transmit,boot_records,connect,query
HERE=Path(__file__).resolve().parent

def benchmark(device):
    data=bytes((i*17+(i>>8)*13+3)&255 for i in range(512*1024));send_literal(device,b'oem benchmark cache')
    if bytes(device.read(0x81,64,timeout=15000))!=b'DATA00080000':raise ValueError('Cache benchmark length differs')
    if device.write(1,data,timeout=30000)!=len(data):raise IOError('Short cache benchmark RAM data')
    lines={}
    for _ in range(13):
        response=bytes(device.read(0x81,64,timeout=30000))
        if response.startswith(b'INFO'):
            fields=response[4:].decode('ascii').split()
            if fields[0] in lines:raise ValueError('Duplicate cache field')
            lines[fields[0]]=fields[1:];continue
        if response!=b'OKAYRAM cache benchmark complete':raise ValueError('Cache benchmark did not complete')
        break
    else:raise ValueError('Cache report budget exceeded')
    numbers={'CACHECPU','CACHET0','CACHET1','CACHECFG'};hashes={prefix+str(i) for prefix in ('CACHEH0','CACHEH1','CACHER0','CACHER1') for i in (0,1)}
    if set(lines)!=numbers|hashes:raise ValueError('Incomplete cache report')
    for key,values in lines.items():
        if len(values)!=(4 if key in numbers else 1) or any(not re.fullmatch('[0-9a-f]{'+('8' if key in numbers else '32')+'}',v) for v in values):raise ValueError('Cache report field format')
    digest=hashlib.sha256(data).hexdigest();zero=hashlib.sha256(bytes(512*1024)).hexdigest()
    for prefix,expected in (('CACHEH0',digest),('CACHEH1',digest),('CACHER0',zero),('CACHER1',zero)):
        if ''.join(lines[prefix+str(i)][0] for i in (0,1))!=expected:raise ValueError('Cache CPU/storage hash differs')
    el,lo,hi,sha=[int(v,16) for v in lines['CACHECPU']];entry,active,restored,reserved=[int(v,16) for v in lines['CACHECFG']]
    rx,h0,h1,hz=[int(v,16) for v in lines['CACHET0']];r0,r1,z0,z1=[int(v,16) for v in lines['CACHET1']]
    if (el!=3 or sha!=1 or lo!=entry or entry!=restored or active!=entry|0x1000 or entry&5 or reserved or z0 or z1
        or hz!=4000000 or not all((rx,h0,h1,r0,r1))):raise ValueError('Cache control/counters differ')
    return dict(bytes=len(data),current_EL=el,SCTLR_EL3_entry=(hi<<32)|entry,SCTLR_EL3_restored=True,
        instruction_cache_initially_on=bool(entry&0x1000),MMU_or_data_cache_enabled=False,
        receive_seconds=rx/hz,SHA_before_seconds=h0/hz,SHA_after_seconds=h1/hz,SHA_speedup=h0/h1,
        read_hash_before_seconds=r0/hz,read_hash_after_seconds=r1/hz,read_hash_speedup=r0/r1,
        hashes_match_python=True,fixed_read_matches_snapshot=True)

def validate(preparation,candidate):
    p,candidate=Path(preparation).resolve(),Path(candidate).resolve();m=json.loads((candidate/'manifest.json').read_text(encoding='utf-8'))
    q=json.loads((candidate/'native-qualification.json').read_text(encoding='utf-8'))
    if (candidate.parent!=p or m['product']!=PRODUCT or m['storage_data_writes'] or m['watchdog_register_access']
        or q['status']!='CACHE_PROBE_NATIVE_PASSED' or q['manifest_sha256']!=file_sha(candidate/'manifest.json')
        or q['ELF_sha256']!=file_sha(candidate/'cache-probe.elf') or file_sha(candidate/'cache-probe.bin')!=m['binary']['sha256']
        or q['source_sha256']!=file_sha(HERE/'test_cache_benchmark.py')):raise ValueError('Unqualified cache probe')
    for name,digest in m['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Cache probe input changed')
    for name,digest in m['generated_source_bindings'].items():
        if file_sha(candidate/'source'/name)!=digest:raise ValueError('Cache generated input changed')
    f=json.loads((p/'cache-benchmark-host-freeze.json').read_text(encoding='utf-8'))
    for name,digest in f['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Cache runtime source changed')
    for name,digest in f['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Cache qualification evidence changed')
    return m

def run(preparation,candidate):
    p,candidate=Path(preparation).resolve(),Path(candidate).resolve();m=validate(p,candidate)
    old,snapshot,rows,prefix=validate_prefix(p)
    d=p/('full-cache-check-session-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));d.mkdir()
    r=dict(status='PREPARING',storage_data_writes=0,groups=[],automatic_retries=0,prefix_rows=259,
        started_utc=datetime.now(timezone.utc).isoformat(),snapshot_manifest_sha256=old['snapshot_manifest_sha256'],
        prefix_audit_sha256=file_sha(p/'full-prefix259-audit.json'),candidate_manifest_sha256=file_sha(candidate/'manifest.json'))
    print('PRIVATE_REPORT '+str(d),flush=True)
    try:
        with device_lock(default_state_dir()):
            import serial
            from serial.tools import list_ports
            ports=[v.device for v in list_ports.comports() if (v.vid,v.pid)==(0x2e8a,0x000a)]
            if len(ports)!=1:raise ValueError('Expected one fixed Pico')
            def pause(seconds):
                if (d/'STOP').exists():raise RuntimeError('Owner stopped before probe')
                time.sleep(seconds)
            with serial.Serial(ports[0],115200,timeout=5,write_timeout=5,exclusive=True) as stream:
                transmit(Pico(stream),boot_records((candidate/'cache-probe.bin').read_bytes()),180,sleep=pause)
            sent=time.monotonic()
        print('WAITING_RAM_USB_ENUMERATION; swap now, preserving battery and ON',flush=True)
        with device_lock(default_state_dir()):
            import usb.core,usb.backend.libusb1
            backend=usb.backend.libusb1.get_backend(find_library=lambda _:str(LIBUSB))
            while True:
                found=list(usb.core.find(find_all=True,idVendor=0x18d1,idProduct=0x4ee0,backend=backend))
                if len(found)==1:break
                if len(found)>1 or time.monotonic()-sent>60 or (d/'STOP').exists():raise TimeoutError('Cache probe handoff stopped')
                time.sleep(.2)
            with connect(LIBUSB) as device:
                if query(device,'getvar:product')['okay']!=PRODUCT:raise ValueError('Wrong cache probe program')
                live,ext=parse_full_info(query(device,'oem partition')['info'])
                if live['cid_sha256']!=old['unit_sha256'] or live['cache_enabled']:raise ValueError('Wrong cache probe unit')
                r['unit_sha256']=live['cid_sha256'];r['benchmark']=benchmark(device);durable_json(d/'timing.json',r['benchmark'])
                print('CACHE_TIMING '+json.dumps(r['benchmark']),flush=True)
                for i in range(0,259,32):
                    if time.monotonic()-sent>110 or (d/'STOP').exists():raise TimeoutError('Cache probe cold read stopped')
                    group=compare_group(device,snapshot,rows[i:min(i+32,259)]);r['groups'].append(group)
                    durable_json(d/f'prefix-{i:03d}.json',group);print(f'FULL_PROGRESS cold prefix {min(i+32,259)}/259',flush=True)
        r.update(status='CACHE_BENCHMARK_AND_PREFIX259_COLD_CHECK_PASSED',independent_cold_check_complete=True,
            prefix_bytes=259*512*1024,USB_released=True,elapsed_seconds=round(time.monotonic()-sent,3))
        print(json.dumps({k:r[k] for k in ('status','storage_data_writes','elapsed_seconds')}),flush=True)
    except BaseException as exc:r.update(status='STOPPED_NO_AUTOMATIC_RETRY',error=str(exc));raise
    finally:r['finished_utc']=datetime.now(timezone.utc).isoformat();durable_json(d/'result.json',r)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--prepared-cold-camera',action='store_true');a=p.parse_args()
    if not a.prepared_cold_camera:p.error('Owner cold preparation required')
    run(a.preparation,a.candidate)
