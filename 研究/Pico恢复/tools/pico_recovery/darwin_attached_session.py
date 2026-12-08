"""Reuse the still-attached, already-qualified diagnostic RAM image."""
import argparse,json,time
from datetime import datetime,timezone
from pathlib import Path
from prepare import ROOT,file_sha
from w1_session import durable_json,device_lock,default_state_dir,LIBUSB,connect,query
from darwin_runtime_session import validate,declining_counter
from darwin_fixed_query import query_state
from build_darwin_read import PRODUCT

def run(preparation):
    p=Path(preparation).resolve();m=validate(p,p/'darwin-read-candidate')
    f=json.loads((p/'darwin-fixed-query-freeze.json').read_text(encoding='utf-8'))
    for name,digest in f['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Fixed query source changed')
    for name,digest in f['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Fixed query evidence changed')
    d=p/('darwin-attached-runtime-session-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));d.mkdir()
    result=dict(status='PREPARING',started_utc=datetime.now(timezone.utc).isoformat(),storage_data_writes=0,watchdog_control_writes=0,automatic_retries=0,samples=[])
    print('PRIVATE_REPORT '+str(d),flush=True)
    try:
        with device_lock(default_state_dir()),connect(LIBUSB) as device:
            if query(device,'getvar:product')['okay']!=PRODUCT:raise ValueError('Existing RAM diagnostic no longer connected')
            from full_backup_session import parse_full_info
            live,_=parse_full_info(query(device,'oem partition')['info'])
            if live['cid_sha256']!=m['unit_sha256'] or live['cache_enabled']:raise ValueError('Wrong unit/cache in attached diagnostic')
            start=time.monotonic()
            while True:
                state=query_state(device);state['connected_seconds']=round(time.monotonic()-start,3);result['samples'].append(state)
                durable_json(d/f'sample-{len(result["samples"]):03d}.json',state)
                print('DARWIN_RUNTIME '+json.dumps(state),flush=True)
                if declining_counter(result['samples']):result['status']='ACTIVE_DECLINING_COUNTER_OBSERVED_READ_ONLY';break
                if time.monotonic()-start>=1000:result['status']='READ_ONLY_1000_SECOND_DARWIN_RUNTIME_PASSED';break
                if (d/'STOP').exists():raise RuntimeError('Owner stopped attached diagnostics')
                time.sleep(5)
            result['continuous_USB_seconds']=time.monotonic()-start
        result['USB_released']=True;print('COLD_READ_USB_RELEASED; OFF and disconnect now',flush=True)
        print(json.dumps({k:result[k] for k in ('status','continuous_USB_seconds','storage_data_writes','watchdog_control_writes')}),flush=True)
    except BaseException as exc:result.update(status='READ_ONLY_ATTACHED_DIAGNOSTIC_STOPPED',error=str(exc));raise
    finally:result['finished_utc']=datetime.now(timezone.utc).isoformat();durable_json(d/'result.json',result)

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--preparation',type=Path,required=True);v=a.parse_args();run(v.preparation)
