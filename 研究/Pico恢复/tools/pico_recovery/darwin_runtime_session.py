"""One read-only RAM session to diagnose timing before one-boot restoration."""
import argparse,hashlib,json,re,sys,time
from datetime import datetime,timezone
from pathlib import Path
from prepare import ROOT,file_sha
from w1_session import durable_json,device_lock,default_state_dir,LIBUSB,Pico,boot_records,connect,query,read_region
from full_backup_session import parse_full_info
from full_restore_session import source_data
from prebattery_gate import transmit
from build_darwin_read import PRODUCT

HERE=Path(__file__).resolve().parent
MAX_OBSERVATION=1000

def decode_state(response):
    if response['okay']!='':raise ValueError('Unexpected Darwin completion')
    c=[re.fullmatch(r'counters @200026fc:((?: [0-9a-fA-F]{2}){4})',s) for s in response['info']]
    r=[re.fullmatch(r'reloads  @2000003c:((?: [0-9a-fA-F]{2}){3})',s) for s in response['info']]
    c=[v for v in c if v];r=[v for v in r if v]
    if len(response['info'])!=2 or len(c)!=1 or len(r)!=1:raise ValueError('Malformed or duplicate Darwin state')
    return dict(counters=list(bytes.fromhex(c[0][1])),reloads=list(bytes.fromhex(r[0][1])))

def declining_counter(samples):
    if len(samples)<4:return False
    last=samples[-4:]
    return any(all(0<v['counters'][i]<255 for v in last) and all(last[j]['counters'][i]>last[j+1]['counters'][i] for j in range(3)) for i in range(4))

def validate(preparation,candidate):
    p,c=Path(preparation).resolve(),Path(candidate).resolve();f=json.loads((p/'darwin-runtime-host-freeze.json').read_text(encoding='utf-8'))
    for name,digest in f['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Diagnostic workflow source changed')
    for name,digest in f['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Diagnostic evidence changed')
    m=json.loads((c/'manifest.json').read_text(encoding='utf-8'));q=json.loads((p/'darwin-read-native-qualification.json').read_text(encoding='utf-8'))
    if (c.parent!=p or m['product']!=PRODUCT or m['storage_data_writes'] or m['watchdog_control_writes']
        or q['status']!='DARWIN_FIXED_READ_NATIVE_PASSED' or q['case_count']!=12 or q['base_full_read_cases']!=30
        or q['manifest_sha256']!=file_sha(c/'manifest.json') or q['binary_sha256']!=file_sha(c/'full-read.bin')
        or q['ELF_sha256']!=file_sha(c/'full-read.elf')):raise ValueError('Unqualified fixed-state diagnostic')
    for name,digest in m['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Diagnostic build source changed')
    for name,digest in m['generated_source_bindings'].items():
        if file_sha(c/'source'/name)!=digest:raise ValueError('Generated diagnostic source changed')
    return m

def run(preparation,candidate):
    p,c=Path(preparation).resolve(),Path(candidate).resolve();m=validate(p,c)
    d=p/('darwin-runtime-session-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));d.mkdir()
    result=dict(status='PREPARING',started_utc=datetime.now(timezone.utc).isoformat(),storage_data_writes=0,watchdog_control_writes=0,automatic_retries=0,samples=[],raw_samples=[])
    print('PRIVATE_REPORT '+str(d),flush=True)
    try:
        with device_lock(default_state_dir()):
            import serial
            from serial.tools import list_ports
            ports=[v.device for v in list_ports.comports() if (v.vid,v.pid)==(0x2e8a,0x000a)]
            if len(ports)!=1:raise ValueError('Expected one fixed Pico')
            def pause(seconds):
                if (d/'STOP').exists():raise RuntimeError('Owner stopped diagnostics')
                time.sleep(seconds)
            with serial.Serial(ports[0],115200,timeout=5,write_timeout=5,exclusive=True) as stream:
                transmit(Pico(stream),boot_records((c/'full-read.bin').read_bytes()),180,sleep=pause)
            sent=time.monotonic()
        print('WAITING_RAM_USB_ENUMERATION; remove breakout and attach second camera data cable',flush=True)
        with device_lock(default_state_dir()):
            import usb.core,usb.backend.libusb1
            backend=usb.backend.libusb1.get_backend(find_library=lambda _:str(LIBUSB))
            while True:
                devices=list(usb.core.find(find_all=True,idVendor=0x18d1,idProduct=0x4ee0,backend=backend))
                if len(devices)==1:break
                if len(devices)>1 or time.monotonic()-sent>60 or (d/'STOP').exists():raise TimeoutError('Diagnostic USB handoff stopped')
                time.sleep(.2)
            with connect(LIBUSB) as device:
                if query(device,'getvar:product')['okay']!=PRODUCT:raise ValueError('Wrong diagnostic payload')
                live,ext=parse_full_info(query(device,'oem partition')['info'])
                if live['cid_sha256']!=m['unit_sha256'] or live['cache_enabled']:raise ValueError('Wrong diagnostic unit/cache')
                result['unit_sha256']=live['cid_sha256'];started=time.monotonic()
                state=decode_state(query(device,'oem darwin'));state['connected_seconds']=round(time.monotonic()-started,3);result['samples'].append(state)
                plan=json.loads((p/'cold-drift-repair-plan.json').read_text(encoding='utf-8'));wm=json.loads((p/'table-restore-qualified-v2/manifest.json').read_text(encoding='utf-8'))
                for index in [*plan['changed_indexes'],*plan['guard_indexes']]:
                    row=wm['rows'][index];a=read_region(device,'nflasha',row['start'],1024);b=read_region(device,'nflasha',row['start'],1024)
                    if a!=b or len(a)!=524288:raise ValueError('Unstable diagnostic raw read')
                    result['raw_samples'].append(dict(index=index,double_read_match=True,source_match=a==source_data(p/plan['source_snapshot'],row),actual_sha256=hashlib.sha256(a).hexdigest()))
                while True:
                    elapsed=time.monotonic()-started
                    if elapsed>=MAX_OBSERVATION:
                        result.update(status='READ_ONLY_1000_SECOND_DARWIN_RUNTIME_PASSED',continuous_USB_seconds=elapsed);break
                    if (d/'STOP').exists():raise RuntimeError('Owner stopped diagnostic observation')
                    if declining_counter(result['samples']):
                        result.update(status='ACTIVE_DECLINING_COUNTER_OBSERVED_READ_ONLY',continuous_USB_seconds=elapsed);break
                    print(f'DARWIN_RUNTIME {elapsed:.1f}/{MAX_OBSERVATION}s counters='+''.join(f'{x:02x}' for x in result['samples'][-1]['counters']),flush=True)
                    pause(5)
                    state=decode_state(query(device,'oem darwin'));state['connected_seconds']=round(time.monotonic()-started,3);result['samples'].append(state)
                    durable_json(d/f'sample-{len(result["samples"]):03d}.json',state)
        result['USB_released']=True;print('COLD_READ_USB_RELEASED; OFF, disconnect camera data, remove battery now',flush=True)
        print(json.dumps({k:result[k] for k in ('status','storage_data_writes','watchdog_control_writes','continuous_USB_seconds')}),flush=True)
    except BaseException as exc:result.update(status='READ_ONLY_DIAGNOSTIC_STOPPED',error=str(exc));raise
    finally:result['finished_utc']=datetime.now(timezone.utc).isoformat();durable_json(d/'result.json',result)

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--preparation',type=Path,required=True);a.add_argument('--candidate',type=Path,required=True);a.add_argument('--guide',action='store_true');a.add_argument('--prepared-cold-camera',action='store_true');v=a.parse_args()
    if v.guide:
        validate(v.preparation,v.candidate)
        from darwin_runtime_guide import run as guide
        command=[sys.executable,'-X','utf8','-u','-B',str(Path(__file__)),'--preparation',str(v.preparation.resolve()),'--candidate',str(v.candidate.resolve()),'--prepared-cold-camera']
        guide(v.preparation,'单次引导只读计时诊断',command,True)
    else:
        if not v.prepared_cold_camera:a.error('Fresh cold preparation required')
        run(v.preparation,v.candidate)
