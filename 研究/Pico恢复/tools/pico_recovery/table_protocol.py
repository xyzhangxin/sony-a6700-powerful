"""Fixed authenticated catalog protocol; no arbitrary address/data command."""
import json,re
from pathlib import Path
from prepare import ROOT,file_sha
from prefix259 import validate as prefix
from full_restore_session import send_literal,reply
HERE=Path(__file__).resolve().parent
def manifest_fixed(device,data):
    if len(data)!=164736:raise ValueError('Fixed table length differs')
    send_literal(device,b'oem full manifest')
    if bytes(device.read(0x81,64,timeout=15000))!=b'DATA00028380':raise ValueError('Fixed manifest staging length differs')
    if device.write(1,data,timeout=15000)!=len(data):raise IOError('Short fixed manifest data; no resend')
    return reply(device,b'fixed full catalog authenticated',(0,259,0,0))
def resume_fixed(device,index):
    if not 259<=index<3744:raise ValueError('Inherited or invalid resume row')
    send_literal(device,f'oem full resume {index:08x}'.encode())
    return reply(device,b'full resume fixed index accepted',(0,index,0,0))
def stats(device,expected_index=259,expected_writes=0):
    send_literal(device,b'oem full stats');infos=[]
    for _ in range(3):
        response=bytes(device.read(0x81,64,timeout=15000))
        if response.startswith(b'INFO'):infos.append(response[4:].decode('ascii'));continue
        if response!=b'OKAYfixed full catalog alive' or len(infos)!=2:raise ValueError('Fixed status completion differs')
        age=re.fullmatch(r'FULLAGE ([0-9a-f]{8})',infos[0]);state=re.fullmatch(r'FULLSTAT ([0-9a-f]{8}) ([0-9a-f]{8}) ([0-9a-f]{8}) ([0-9a-f]{8})',infos[1])
        if not age or not state or tuple(int(v,16) for v in state.groups())!=(0,expected_index,expected_writes,0):raise ValueError('Fixed status counters differ')
        return dict(age_ms=int(age.group(1),16),index=expected_index,writes=expected_writes)
    raise ValueError('Fixed status reply budget exceeded')
def validate_candidate(preparation,candidate,writer=False):
    p,d=Path(preparation).resolve(),Path(candidate).resolve();old,snapshot,rows,audit=prefix(p)
    m=json.loads((d/'manifest.json').read_text(encoding='utf-8'));q=json.loads((d/'native-qualification.json').read_text(encoding='utf-8'))
    if (d.parent!=p or m['product']!=('A6700-RAW-TABLE-WRITE1' if writer else 'A6700-RAW-TABLE-READ1')
        or m['storage_data_writes'] is not writer or m['rows']!=rows or m['minimum_resume_index']!=259
        or m['snapshot_manifest_sha256']!=old['snapshot_manifest_sha256'] or m['unit_sha256']!=old['unit_sha256']
        or m['fixed_table_bytes']!=164736 or file_sha(d/'fixed-table.bin')!=m['fixed_table_sha256']
        or m['prefix_audit_sha256']!=file_sha(p/'full-prefix259-audit.json') or m['watchdog_register_access']
        or q['status']!=('TABLE_RESTORE_NATIVE_PASSED' if writer else 'TABLE_LIFETIME_NATIVE_PASSED')
        or q['manifest_sha256']!=file_sha(d/'manifest.json') or q['ELF_sha256']!=file_sha(d/'table-payload.elf')
        or q['source_sha256']!=file_sha(HERE/'test_table_restore.py') or file_sha(d/'table-payload.bin')!=m['binary']['sha256']):
        raise ValueError('Unqualified fixed full catalog')
    for name,digest in m['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Table build source changed')
    for name,digest in m['generated_source_bindings'].items():
        if file_sha(d/'source'/name)!=digest:raise ValueError('Table generated source changed')
    return m,snapshot
