"""Fixed wire command, bounded parsing and no resend after host/USB faults."""
import argparse,json
from pathlib import Path
from darwin_fixed_query import query_state
from prepare import save_json,file_sha

class Fake:
    def __init__(self,replies,short=False):self.replies=list(replies);self.writes=[];self.short=short
    def write(self,endpoint,data,timeout):
        assert endpoint==1 and data==b'oem darwin';self.writes.append(data);return len(data)-self.short
    def read(self,endpoint,count,timeout):assert endpoint==0x81 and count==64;return self.replies.pop(0)

def main(output):
    valid=[b'INFOcounters @200026fc: ff 00 ff 00',b'INFOreloads  @2000003c: 00 0a 00',b'OKAY'];cases=[]
    device=Fake(valid);assert query_state(device)==dict(counters=[255,0,255,0],reloads=[0,10,0]) and len(device.writes)==1;cases.append('exact_fixed_wire_command')
    for name,replies,short in [('short_write',valid,True),('native_failure',[b'FAILnot ready'],False),('invalid_tag',[b'DATA00000004'],False),('missing_state',[b'OKAY'],False),('extra_info',valid[:2]+[valid[0]],False),('malformed_state',[b'INFObad',valid[1],b'OKAY'],False)]:
        device=Fake(replies,short)
        try:query_state(device)
        except (ValueError,RuntimeError,IOError):pass
        else:raise AssertionError('Accepted '+name)
        assert len(device.writes)==1;cases.append('reject_'+name+'_without_resend')
    save_json(output,dict(status='DARWIN_FIXED_HOST_QUERY_PASSED',case_count=len(cases),cases=cases,camera_access=False,physical_storage_writes=0,watchdog_control_writes=0,
        adapter_source_sha256=file_sha(Path(__file__).with_name('darwin_fixed_query.py')),test_source_sha256=file_sha(Path(__file__))))
    print(json.dumps(dict(status='DARWIN_FIXED_HOST_QUERY_PASSED',case_count=len(cases))))

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--output',type=Path,required=True);v=a.parse_args();main(v.output)
