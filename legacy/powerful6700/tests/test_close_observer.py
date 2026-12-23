"""Packaged observer and USB service-file lifecycle; no camera accesses."""
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid
import zipfile

from a6700_unlock.close_preparation import prepare_close
from a6700_unlock.close_state import observer_assets,observer_request,parse_observer,read_ftp_state
from a6700_unlock.device_protocol import DeviceError
from a6700_unlock.failure_feedback import FailureTrace, build_failure_archive, failure_details


def reply(nonce,manifest):
    body=bytearray(1024)
    meta=[1,534,1354,0x7000000000,2,len(manifest['fields']),len(manifest['guards']),0,
          0x7100000000,0xd4a000,2,0xd49000,0xd4aa00,2,0xd4b000,1,
          0xd4c004,0xd4c004,0xd4d000,0xd4d000]+[0]*12
    struct.pack_into('<32Q',body,0,*meta)
    values={0x5a5:1,0x265:1,0xe1a:1,0x93e:10}
    for i,field in enumerate(manifest['fields']):
        at=256+i*16;struct.pack_into('<II',body,at,field['id'],field['width'])
        value=values.get(field['id'],0).to_bytes(field['width'],'little')
        body[at+8:at+8+field['width']*2]=value*2
    for i in range(2):struct.pack_into('<IIQ',body,768+i*32,i,0,0)
    return struct.pack('<4sI16sIIQI',b'A67B',1,bytes.fromhex(nonce),0,75,0,1024)+body


class ObserverTests(unittest.TestCase):
    def setUp(self):
        self.binary,self.manifest=observer_assets()
        self.nonce='ab'*16
    def test_source_bound_parser_and_request(self):
        cfg=observer_request(self.nonce)
        self.assertEqual(len(cfg),40)
        r=parse_observer(reply(self.nonce,self.manifest),self.nonce,self.manifest)
        self.assertEqual(len(r['ftp_channels']),2)
        self.assertEqual(r['ftp_read_queue']['first'],r['ftp_read_queue']['last'])
    def test_reply_mutation_and_error_are_rejected(self):
        original=reply(self.nonce,self.manifest)
        for offset in (0,4,8,24,28,32,40,44,300,304,828,900):
            bad=bytearray(original);bad[offset]^=1
            with self.subTest(offset=offset),self.assertRaises(DeviceError):
                parse_observer(bad,self.nonce,self.manifest)
    def test_oversized_field_list_is_rejected_before_parsing(self):
        m=deepcopy(self.manifest);m['fields']*=2
        with self.assertRaises(DeviceError):parse_observer(reply(self.nonce,self.manifest),self.nonce,m)
    def test_corrupt_assets_fail_before_service_upload(self):
        original=Path(__file__).resolve().parents[1]/'src/a6700_unlock'
        for damage in ('close-state.elf','close-state-source.c','close-state-profile.h'):
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);(root/'data/native').mkdir(parents=True);(root/'native').mkdir()
                for name in ('close-state.json','close-state.elf',*self.manifest['sources']):
                    (root/'data/native'/name).write_bytes((original/'data/native'/name).read_bytes())
                (root/'native/close_state.c').write_bytes((original/'native/close_state.c').read_bytes())
                (root/'data/native'/damage).write_bytes(b'bad')
                with patch('a6700_unlock.close_state.files',return_value=root),self.assertRaises(DeviceError):observer_assets()
    def test_service_restores_before_returning_safe_result(self):
        events=[]
        @contextmanager
        def service(backend,directory,**kwargs):
            events.append('open')
            try:yield lambda binary,cfg:reply(cfg[8:24].hex(),self.manifest)
            finally:events.append('restored')
        def send(category,cfg):
            self.assertEqual((category,cfg),(0x40,struct.pack('<HHI',0x603,1,0x02cf03e0)))
            events.append('saved-read');return 0,b'\x01'
        backend=SimpleNamespace(channel=SimpleNamespace(send=send))
        with tempfile.TemporaryDirectory() as tmp,patch('a6700_unlock.operations.default_state_dir',return_value=Path(tmp)),patch('a6700_unlock.fl23_package.service_files',service),patch('a6700_unlock.choice_state.observe',return_value=dict(camera_idle=True,features={},custom_keys_released=True)):
            state=read_ftp_state(backend,self.nonce)
            report=json.loads(next(Path(tmp).glob('runs/*/result.json')).read_text(encoding='utf-8'))
        self.assertTrue(state['features']['ftp']['media_released'])
        self.assertEqual(events,['open','saved-read','saved-read','restored'])
        self.assertTrue(report['service_restore_verified'])
        self.assertFalse(report['write_attempted'])
    def test_saved_read_failure_marks_uncertain_transport_without_retry(self):
        calls=[]
        @contextmanager
        def service(*_,**kwargs):yield lambda binary,cfg:reply(cfg[8:24].hex(),self.manifest)
        def fail(*_):calls.append(1);raise OSError('lost response')
        backend=SimpleNamespace(channel=SimpleNamespace(send=fail))
        with tempfile.TemporaryDirectory() as tmp,patch('a6700_unlock.operations.default_state_dir',return_value=Path(tmp)),patch('a6700_unlock.fl23_package.service_files',service):
            with self.assertRaises(OSError):read_ftp_state(backend,self.nonce)
        self.assertTrue(backend._fl23_transport_uncertain)
        self.assertEqual(calls,[1])
    def test_reinstallation_archive_keeps_failed_observer_and_its_request_timeline(self):
        from a6700_unlock.close_state import read_close_state

        def observe(binary, config):
            raw = bytearray(reply(config[8:24].hex(), self.manifest))
            index = next(i for i, row in enumerate(self.manifest['fields']) if row['id'] == 0x18)
            shadow_offset = 300 + index * 16 + 8 + self.manifest['fields'][index]['width']
            raw[shadow_offset] = 2
            return raw

        @contextmanager
        def service(backend, directory, *, trace):
            with trace.attempt('prepare_service') as step:
                step['reply'] = 'accepted'
            yield observe
            with trace.attempt('restore_service') as step:
                step['reply'] = 'accepted'

        backend = SimpleNamespace(channel=SimpleNamespace(send=lambda *_: (0, b'\x01')))
        backend.read_close_state = lambda ids, nonce: read_close_state(backend, ids, nonce)
        with tempfile.TemporaryDirectory() as tmp, \
                patch('a6700_unlock.operations.default_state_dir', return_value=Path(tmp)), \
                patch('a6700_unlock.fl23_package.service_files', service):
            preparation = prepare_close(backend, ['sound'], Path(tmp), apply=False)
            local = json.loads(next(Path(tmp).glob('runs/*/result.json')).read_text(encoding='utf-8'))

        self.assertEqual(preparation['status'], 'required')
        self.assertEqual(local['observation'], dict(reason='shadow_mismatch', field='movie_recording_status_2nd',
                                                    current=0, shadow=2))
        preparation['observation_result'].update(run_directory='/private/path', nonce='private-nonce')
        preflight = dict(action='close', status='close-preparation-required', close_preparation=preparation,
                         write_attempted=False, plan=dict(compatible=True))
        outcome = dict(components=[dict(action='close', result=dict(
            status='close-preparation-required', ordinary_close_preflight=preflight))], close_preparation=preparation)
        identity = str(uuid.uuid4())
        snapshot = dict(action='unlock', operation_id=identity, result=dict(status='close-preparation-required'))
        trace = FailureTrace()
        trace.begin(identity)
        report = trace.report(snapshot, outcome)
        self.assertIn('close_observer_shadow_mismatch_movie_recording_status_2nd',
                      {row['step_id'] for row in report['events']})
        files = failure_details(report, outcome, snapshot)
        with zipfile.ZipFile(io.BytesIO(build_failure_archive(report, files))) as archive:
            prefix = 'subtransactions/01-reinstall_close/subtransactions/01-ordinary_close_preflight/'
            result = json.loads(archive.read(prefix + 'close-observation/result.json'))
            self.assertEqual(result['observation'], local['observation'])
            self.assertTrue(result['service_restore_verified'])
            self.assertFalse(result['settings_write_attempted'])
            requests = json.loads(archive.read(prefix + 'close-observation/requests.json'))['steps']
            self.assertEqual([(row['operation'], row['reply']) for row in requests],
                             [('prepare_service', 'accepted'), ('observe_settings', 'accepted'),
                              ('read_saved_setting', 'accepted'), ('read_saved_setting', 'accepted'),
                              ('restore_service', 'accepted')])
            self.assertIn(prefix + 'plan.json', archive.namelist())
            for name in archive.namelist():
                self.assertNotIn(b'private', archive.read(name))

    def test_service_restore_failure_does_not_return_success(self):
        @contextmanager
        def service(*_,**kwargs):
            yield lambda binary,cfg:reply(cfg[8:24].hex(),self.manifest)
            raise DeviceError('restore failed')
        backend=SimpleNamespace(channel=SimpleNamespace(send=lambda *_:(0,b'\x01')))
        with tempfile.TemporaryDirectory() as tmp,patch('a6700_unlock.operations.default_state_dir',return_value=Path(tmp)),patch('a6700_unlock.fl23_package.service_files',service):
            with self.assertRaises(DeviceError):read_ftp_state(backend,self.nonce)


if __name__=='__main__':unittest.main()
