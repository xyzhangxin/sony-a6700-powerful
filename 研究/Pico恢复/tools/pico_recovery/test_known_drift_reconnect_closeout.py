"""Evidence fault cases for post-write cold equality and owner acceptance."""
import argparse,copy,json
from pathlib import Path
from prepare import save_json,file_sha
from known_drift_restore import load,SOURCE,PRIOR
import close_known_drift_reconnect as host


def main(p,out):
    p=Path(p).resolve();ref=load(p/SOURCE/'manifest.json');write=load(p/PRIOR/'result.json')
    proof=dict(status='FULL_COLD_COMPARE_COMPLETE',compared_bytes=1962934272,verified_raw_bytes=1962934272,cold_boots=1,
               storage_data_writes=0,watchdog_control_writes=0,USB_released=True,literal_byte_comparison_complete=True,
               independent_all_byte_comparison_complete=True,changed_chunks=[],chunks=copy.deepcopy(ref['chunks']),
               started_utc='2026-11-25T00:00:00+00:00',merged_user_area=ref['merged_user_area'])
    cases=[];host.check_cold(proof,ref,write);cases.append('complete_exact_postwrite_cold_proof')
    for key,value in [('status','FULL_COLD_COMPARE_DIFFERENCES_FOUND'),('compared_bytes',512),('verified_raw_bytes',512),
                      ('cold_boots',2),('storage_data_writes',1),('watchdog_control_writes',1),('USB_released',False),
                      ('literal_byte_comparison_complete',False),('independent_all_byte_comparison_complete',False),
                      ('changed_chunks',[{}]),('chunks',proof['chunks'][:-1]),('started_utc','2020-01-01T00:00:00+00:00')]:
        bad=copy.deepcopy(proof);bad[key]=value
        try:host.check_cold(bad,ref,write)
        except ValueError:cases.append('reject_cold_'+key)
        else:raise AssertionError('Accepted '+key)
    for mode in ('duplicate_interval','wrong_chunk_hash','missing_double_read','missing_stored_verification'):
        bad=copy.deepcopy(proof)
        if mode=='duplicate_interval':bad['chunks'][1]=bad['chunks'][0]
        if mode=='wrong_chunk_hash':bad['chunks'][0]['sha256']='0'*64
        if mode=='missing_double_read':bad['chunks'][0]['double_read_match']=False
        if mode=='missing_stored_verification':bad['chunks'][0]['stored_file_verified']=False
        try:host.check_cold(bad,ref,write)
        except ValueError:cases.append('reject_'+mode)
        else:raise AssertionError('Accepted '+mode)
    fields=('menu','photo_saved','playback','final_normal_shutdown','test_board_disconnected','no_normal_OS_during_cold_acquisition')
    physical=dict(status='OWNER_CONFIRMED_PASSED',**{k:True for k in fields});host.check_physical(physical);cases.append('complete_owner_acceptance')
    for key in fields:
        bad=dict(physical);bad[key]=False
        try:host.check_physical(bad)
        except ValueError:cases.append('reject_missing_owner_'+key)
        else:raise AssertionError('Accepted missing '+key)
    result=dict(status='KNOWN_DRIFT_CLOSEOUT_FAULT_QUALIFICATION_PASSED',case_count=len(cases),cases=cases,
                camera_access=False,physical_storage_writes=0,closeout_source_sha256=file_sha(Path(host.__file__)),test_source_sha256=file_sha(Path(__file__)))
    save_json(out,result);print(json.dumps(dict(status=result['status'],case_count=len(cases))))


if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--preparation',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    v=a.parse_args();main(v.preparation,v.output)
