"""Fixed legacy/aligned comparison; unchanged strictly read-only harness."""
import argparse,json,sys
from pathlib import Path
from prepare import ROOT,file_sha
from build_aligned_benchmark import PRODUCT
from prefix259 import validate as prefix
from cache_benchmark_session import benchmark
from readonly_speed_session import execute
HERE=Path(__file__).resolve().parent
def validate(preparation,candidate):
    p,candidate=Path(preparation).resolve(),Path(candidate).resolve();m=json.loads((candidate/'manifest.json').read_text(encoding='utf-8'))
    q=json.loads((candidate/'native-qualification.json').read_text(encoding='utf-8'))
    if (candidate.parent!=p or m['product']!=PRODUCT or m['storage_data_writes'] or not m['legacy_then_aligned_SHA']
        or q['status']!='CACHE_PROBE_NATIVE_PASSED' or q['manifest_sha256']!=file_sha(candidate/'manifest.json')
        or q['ELF_sha256']!=file_sha(candidate/'cache-probe.elf') or file_sha(candidate/'cache-probe.bin')!=m['binary']['sha256']
        or q['source_sha256']!=file_sha(HERE/'test_cache_benchmark.py')):raise ValueError('Unqualified aligned probe')
    for name,digest in m['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Aligned input changed')
    for name,digest in m['generated_source_bindings'].items():
        if file_sha(candidate/'source'/name)!=digest:raise ValueError('Aligned generated input changed')
    f=json.loads((p/'aligned-benchmark-host-freeze.json').read_text(encoding='utf-8'))
    for name,digest in f['source_bindings'].items():
        if file_sha(ROOT/name)!=digest:raise ValueError('Aligned host changed')
    for name,digest in f['evidence_bindings'].items():
        if file_sha(p/name)!=digest:raise ValueError('Aligned qualification changed')
    return m
def main(preparation,candidate,guide=False):
    validate(preparation,candidate)
    if guide:
        from fixed_runner_guide import run
        command=[sys.executable,'-X','utf8','-u','-B',str(Path(__file__)),'--preparation',str(Path(preparation).resolve()),'--candidate',str(Path(candidate).resolve()),'--prepared-cold-camera']
        run(preparation,'只读内存访问提速测试',command,True)
    else:execute(preparation,candidate,PRODUCT,validate,prefix,benchmark)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--preparation',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--guide',action='store_true');p.add_argument('--prepared-cold-camera',action='store_true');a=p.parse_args()
    if not a.guide and not a.prepared_cold_camera:p.error('Owner cold preparation required')
    main(a.preparation,a.candidate,a.guide)
