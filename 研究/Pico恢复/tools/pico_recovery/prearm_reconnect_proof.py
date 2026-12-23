"""Permit one separately recorded reconnect only after proven pre-ARM failure."""
import json
from datetime import datetime
from prepare import ROOT,file_sha

FAILED='full-known-drift-restore-session-20261124T150105765151Z'


def check_result(r,start):
    if (r['status']!='STOPPED_NO_AUTOMATIC_RETRY' or r['error']!='Expected one fixed Pico'
        or any(r[k]!=0 for k in ('storage_write_attempts','confirmed_storage_write_calls','independently_double_read_rows'))
        or r.get('RAM_stream_finished_utc') or r.get('live_before_images') or r.get('MCU_reads') or r['groups']
        or r['plan_sha256']!=start['plan_sha256'] or r['candidate_manifest_sha256']!=start['candidate_manifest_sha256']
        or r['snapshot_manifest_sha256']!=start['source_manifest_sha256']
        or not 0<= (datetime.fromisoformat(r['finished_utc'])-datetime.fromisoformat(r['started_utc'])).total_seconds()<1):
        raise ValueError('No complete proof of the specific pre-ARM no-Pico failure')


def validate_reconnect(p):
    f=json.loads((p/'known-drift-reconnect-freeze.json').read_text(encoding='utf-8'))
    if f['status']!='PREARM_RECONNECT_FROZEN':raise ValueError('Reconnect is not frozen')
    for name,digest in f['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Reconnect source changed')
    for name,digest in f['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Reconnect evidence changed')
    d=p/FAILED
    if {v.name for v in d.iterdir()}!={'result.json','run-start.json'}:raise ValueError('Unexpected prior hardware activity evidence')
    r=json.loads((d/'result.json').read_text(encoding='utf-8'));start=json.loads((d/'run-start.json').read_text(encoding='utf-8'))
    check_result(r,start)
