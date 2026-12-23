"""Pending-setting diagnostics must explain failures without relaxing guards."""
import hashlib
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import uuid
import zipfile

from a6700_unlock.close_setting import guard_pending_settings, setting_request
from a6700_unlock.device_protocol import DeviceError
from a6700_unlock.failure_feedback import FailureTrace, failure_details, build_failure_archive
from a6700_unlock.feedback import build_feedback
from a6700_unlock.host_diagnostics import host_diagnostics, observe_exception
from a6700_unlock.setting_diagnostics import setting_transaction_summary, safe_setting_transaction


class SettingDiagnosticsTests(unittest.TestCase):
    def fixture(self, root):
        run = root/'runs'/('close-setting-' + 'a'*24)
        run.mkdir(parents=True)
        cfg = setting_request('sound', 'except-shutter', b'b'*16)
        intent = dict(feature='sound', target='on', request_sha256=hashlib.sha256(cfg).hexdigest(),
                      before={'private': 'private-identity'}, payload_sha256='private-payload')
        result = dict(feature='sound', target='on', status='SETTING_RESET_UNCONFIRMED',
                      settings_write_attempted=True, service_restore_verified=False,
                      error='private-error', transport_steps=[dict(operation='reset_setting',
                      request='attempted', reply='invalid', transport_stage='fetch_reply', path='private-path')])
        (run/'intent.json').write_text(json.dumps(intent), encoding='utf-8')
        (run/'result.json').write_text(json.dumps(result), encoding='utf-8')
        (run/'request.bin').write_bytes(cfg)
        reply = struct.pack('<4sI16sIIQI', b'A67B',1,cfg[8:24],8,76,
                            int.from_bytes(cfg[28:36],'little'),1024) + bytes(1024)
        (run/'reply.bin').write_bytes(reply)
        (run/'service-2.before').write_bytes(b'private-service-library')
        return run

    def test_pending_native_rejection_reaches_primary_and_attachment_without_mutation(self):
        with tempfile.TemporaryDirectory() as tmp, patch('a6700_unlock.operations.default_state_dir', return_value=Path(tmp)):
            root=Path(tmp);run=self.fixture(root)
            before={p.name:p.read_bytes() for p in run.iterdir()}
            with host_diagnostics() as evidence:
                try: guard_pending_settings(root, observe_returned=True)
                except DeviceError as exc: observe_exception(exc)
                else: self.fail('Pending receipt must continue blocking')
            self.assertEqual(before,{p.name:p.read_bytes() for p in run.iterdir()})
            row=evidence['setting_transactions'][0]
            self.assertEqual(row['native_status'],8)
            self.assertFalse(row['native_reply_valid'])
            self.assertTrue(row['request_bound'])
            self.assertFalse(row['setter_entered'])
            self.assertFalse(row['setter_returned'])
            self.assertEqual(row['receipt_outcome'], 'unknown')  # Unknown payload stays untrusted.
            operation=str(uuid.uuid4());trace=FailureTrace();trace.begin(operation)
            state=dict(action='inspect',operation_id=operation,result=dict(status='error',error='private-path'))
            report=trace.report(state,host_evidence=evidence)
            events={e['step_id'] for e in build_feedback(report)['diagnostic']['events']}
            self.assertTrue({'setting_native_status_8','setting_native_reply_valid_no',
                             'setting_reset_setting_fetch_reply_invalid','setting_setter_entered_no',
                             'setting_setter_returned_no','setting_outcome_unknown'} <= events)
            archive=build_failure_archive(report,failure_details(report,{},state))
            with zipfile.ZipFile(io.BytesIO(archive)) as z:
                exported=z.read('result.json')
                self.assertEqual(json.loads(exported)['host_connection']['setting_transactions'],[row])
                self.assertFalse(any(n.endswith(('.bin','.before')) for n in z.namelist()))
            self.assertNotIn(b'private-',exported)
            self.assertNotIn(b'request_sha256',exported)
            self.assertNotIn(str(root).encode(),exported)

    def test_absent_oversized_invalid_and_symlink_records_are_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            run=self.fixture(Path(tmp))
            (run/'result.json').unlink()
            (run/'reply.bin').write_bytes(b'x'*1069)
            (run/'verification.json').write_text('[]',encoding='utf-8')
            try: (run/'restart.json').symlink_to(run/'service-2.before')
            except OSError: pass  # Windows may not grant symlink creation.
            row=setting_transaction_summary(run,'pending_guard')
            self.assertEqual(row['records']['result'],'missing')
            self.assertEqual(row['records']['reply'],'invalid')
            self.assertEqual(row['records']['verification'],'invalid')
            if (run/'restart.json').is_symlink(): self.assertEqual(row['records']['restart'],'invalid')
            self.assertNotIn('native_status',row)

    def test_wrong_nonce_has_no_attributed_native_error_and_corrupt_values_do_not_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            run=self.fixture(Path(tmp));raw=bytearray((run/'reply.bin').read_bytes());raw[8]^=1
            (run/'reply.bin').write_bytes(raw)
            row=setting_transaction_summary(run,'reset')
            self.assertFalse(row['native_reply_valid']);self.assertNotIn('native_status',row)
        self.assertEqual(safe_setting_transaction(dict(phase='reset',feature=[],status={},
                        records={'reply':[]},transport_steps=[{'operation':{}}])),
                         dict(phase='reset',records={},transport_steps=[]))

    def test_unreadable_record_and_failed_collector_do_not_unblock(self):
        with tempfile.TemporaryDirectory() as tmp,patch('a6700_unlock.operations.default_state_dir',return_value=Path(tmp)):
            run=self.fixture(Path(tmp))
            with patch('a6700_unlock.setting_diagnostics.os.open',side_effect=PermissionError(13,'private-path')):
                row=setting_transaction_summary(run,'pending_guard')
                self.assertEqual(row['records']['intent'],'unreadable')
            with patch('a6700_unlock.setting_diagnostics.setting_transaction_summary',side_effect=RuntimeError):
                with self.assertRaises(DeviceError):guard_pending_settings(Path(tmp))


if __name__ == '__main__': unittest.main()
