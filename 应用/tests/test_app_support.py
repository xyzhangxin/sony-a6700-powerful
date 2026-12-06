"""One-page readiness, failure privacy, and idempotent opt-in usage delivery."""
import json
import io
from pathlib import Path
import tempfile
from threading import Event
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
import uuid
import zipfile

from a6700_unlock.desktop.controller import DesktopController
from a6700_unlock.failure_feedback import build_failure_archive, failure_details, operation_failure, FailureTrace
from a6700_unlock.feedback import auto_failure_enabled, build_feedback, set_auto_failure_enabled, upload_feedback


class AppSupportTests(unittest.TestCase):
    def test_cp_failure_is_classified_and_exported_without_raw_cp(self):
        from a6700_unlock.diagnostic_records import cp_unit_failure_summary
        from a6700_unlock.failure_feedback import subtransaction_files
        for reason,code in [('unsupported-content','guard_mismatch'),('unstable-read','readback_failed')]:
            cp=dict(unit_index=0,unit_bytes=8192,read_consistent=reason=='unsupported-content',reason=reason,
                    actual_sha256='a'*64,second_sha256=('a' if reason=='unsupported-content' else 'b')*64,expected_original_sha256='c'*64,
                    expected_enabled_sha256='d'*64,key='private',raw='private')
            child=dict(action='inspect',status='error',transaction_phase='preflight',cp_unit_failure=cp)
            outcome=dict(fl23_inspection=child)
            trace=FailureTrace();operation=str(uuid.uuid4());trace.begin(operation)
            state=dict(action='inspect',operation_id=operation,result=dict(status='blocked'))
            report=trace.report(state,outcome)
            self.assertEqual(report['error_code'],code)
            self.assertIn('cp_unit_0_'+reason,{e['step_id'] for e in report['events']})
            files=subtransaction_files(outcome)
            result=files['subtransactions/01-fl23_inspection/result.json']
            self.assertEqual(result['cp_unit_failure']['actual_sha256'],'a'*64)
            self.assertEqual(result['cp_unit_failure']['expected_source'],'record')
            self.assertEqual(result['error_code'],code)
            self.assertNotIn('private',json.dumps(files))
            self.assertIsNone(cp_unit_failure_summary(dict(cp,actual_sha256='private')))
            self.assertIsNone(cp_unit_failure_summary(dict(cp,unit_index=True)))

    def test_cp_failure_rejects_contradictions_and_unregistered_unit_shapes(self):
        from importlib.resources import files
        from a6700_unlock.diagnostic_records import cp_unit_failure_summary
        units=json.loads(files('a6700_unlock').joinpath('data/fl23/recipe.json').read_text())['cp_units']
        cp=dict(unit_index=0,unit_bytes=units[0]['bytes'],read_consistent=True,
                reason='unsupported-content',actual_sha256='a'*64,second_sha256='a'*64,
                expected_original_sha256='c'*64,expected_enabled_sha256='d'*64)
        for index,unit in enumerate(units):
            with self.subTest(registered_unit=index):
                result=cp_unit_failure_summary(dict(cp,unit_index=index,unit_bytes=unit['bytes']))
                self.assertEqual(result['unit_index'],index)
                self.assertEqual(result['expected_source'],'record')
        invalid=(
            dict(read_consistent=False),
            dict(second_sha256='b'*64),
            dict(reason='unstable-read'),
            dict(reason='unstable-read',read_consistent=False),
            dict(reason='unstable-read',second_sha256='b'*64),
            dict(actual_sha256='c'*64,second_sha256='c'*64),
            dict(actual_sha256='d'*64,second_sha256='d'*64),
            dict(unit_index=len(units)),
            dict(unit_index=-1),
            dict(unit_bytes=cp['unit_bytes']+1),
            dict(unit_bytes=True),
            dict(read_consistent=1),
            dict(expected_original_sha256='not-a-digest'),
        )
        for change in invalid:
            with self.subTest(change=change):
                self.assertIsNone(cp_unit_failure_summary(dict(cp,**change)))
        # Record metadata never chooses a new recipe or changes the allowed unit shape.
        self.assertIsNone(cp_unit_failure_summary(dict(cp,unit_index=len(units),
            recipe_path='/private/alternate.json',cp_units=[dict(bytes=cp['unit_bytes'])])))
        # Expected digests may be from a historical record; they are explicitly not current policy.
        result=cp_unit_failure_summary(dict(cp,expected_original_sha256='e'*64,
            expected_enabled_sha256='f'*64,expected_source='trusted-package',key='private',raw='private'))
        self.assertEqual(result['expected_source'],'record')
        self.assertNotIn('private',json.dumps(result))

    def test_partial_package_layers_survive_redaction_without_raw_values(self):
        from a6700_unlock.failure_feedback import subtransaction_files
        observation=dict(startup='partial',cp='enabled',native_fl23='disabled',carrier_present=True,
            carrier_flags=7,active_flags=0,owned_mask=1,carrier_revision=12,whole_close_ready=True,
            cp_unit_states=['original','enabled'],menu_state='enabled',
            menu_parts=[dict(part='part-01-append',state='partial',raw='private')],
            raw_sectors='private',path='/private/device',identity='private')
        child=dict(action='inspect',status='error',package_observation=observation,
                   plan=dict(features=[dict(id='fl23',state='partial')]))
        files=subtransaction_files(dict(package_close_preflight=child))
        result=files['subtransactions/01-package_close_preflight/result.json']['package_observation']
        self.assertEqual(result['carrier_flags'],7);self.assertEqual(result['active_flags'],0)
        self.assertEqual(result['cp_unit_states'],['original','enabled'])
        self.assertEqual(result['menu_parts'],[dict(part='part-01-append',state='partial')])
        self.assertNotIn('private',json.dumps(files))

    def test_partial_reinstallation_rejection_is_actionable_before_device_access(self):
        from a6700_unlock.desktop import physical_bridge
        from a6700_unlock.reinstallation import ReinstallationStateError
        with tempfile.TemporaryDirectory() as folder:
            controller=DesktopController(None,mode='physical',physical_state_dir=folder)
            output=io.StringIO()
            with patch.object(physical_bridge,'DesktopController',return_value=controller),\
                 patch.object(controller,'reserve',side_effect=ReinstallationStateError('请先完整关闭共享功能包。本次未写入。')),\
                 patch.object(controller.service,'perform') as camera,\
                 patch('sys.argv',['test','--state-dir',folder]),\
                 patch('sys.stdin',io.StringIO('{"command":"unlock"}\n{"command":"shutdown"}\n')),\
                 patch('sys.stdout',output):physical_bridge.main()
            errors=[json.loads(s) for s in output.getvalue().splitlines() if json.loads(s)['type']=='error']
            self.assertEqual(errors[0]['code'],'package-state-recovery-required')
            self.assertIn('完整关闭',errors[0]['message']);camera.assert_not_called()
            # A rejected shared-package preflight must stop even the unrelated
            # ordinary installer; there must be no "half installed" prefix.
            with patch('a6700_unlock.fl23_package.perform',return_value=dict(
                        status='error',write_attempted=False,error='共享功能包处于部分安装。')) as package,\
                    patch('a6700_unlock.operations._execute_session') as ordinary:
                result=controller.service._perform_combined(None,'unlock',Path(folder),lambda _:None,
                    ['ftp','fl23','creative_look_names','custom_shutter_sound'])
            self.assertFalse(result['write_attempted']);self.assertFalse(result['plan']['compatible'])
            self.assertTrue(package.call_args.kwargs['validate_unlock']);ordinary.assert_not_called()
    def test_package_caught_exception_retains_diagnostic_site_without_raw_error(self):
        from types import SimpleNamespace
        from a6700_unlock import fl23_package
        from a6700_unlock.device_protocol import DeviceError
        from a6700_unlock.host_diagnostics import host_diagnostics
        package = SimpleNamespace(carriers={}, profile=SimpleNamespace(digest='a' * 64))
        with tempfile.TemporaryDirectory() as folder, host_diagnostics() as evidence, \
             patch.object(fl23_package, 'service_files', side_effect=DeviceError('private body state')):
            outcome = fl23_package.perform_options(package, None, 'close', Path(folder), lambda _: None)
        self.assertEqual(outcome['status'], 'error')
        self.assertFalse(outcome['write_attempted'])
        self.assertEqual(evidence['exception_chain'][0]['site'], 'fl23_package.perform_options')
        self.assertNotIn('private body state', json.dumps(evidence))

    def test_close_failure_attachment_carries_safe_settings_reasons_and_native_status(self):
        operation = str(uuid.uuid4())
        trace = FailureTrace(); trace.begin(operation)
        trace.progress('正在检查关闭前的机身设置和运行状态…')
        prep = dict(status='required', ready=False, settings_write_attempted=False,
                    planned=['sound', 'private'], completed=[],
                    checks=[dict(id='sound', status='blocked', current='electronic-only', saved='on',
                                 target='on', automatic=True, reason_code='saved_mismatch', reason='/private/secret'),
                            dict(id='ftp', status='unknown', current='private-password', reason_code='ftp_release_unknown')],
                    observation=dict(reason='native_rejected', native_status=5, payload='private-secret'),
                    error='private-secret')
        state = dict(action='close', operation_id=operation,
                     result=dict(status='close-preparation-required', error='unknown'))
        outcome = dict(close_preparation=prep, ordinary_close_preflight=dict(status='close-preparation-required'))
        report = trace.report(state, outcome)
        events = {r['step_id'] for r in build_feedback(report)['diagnostic']['events']}
        self.assertTrue({'close_saved_mismatch', 'close_ftp_release_unknown', 'close_observer_native_rejected_5'} <= events)
        files = failure_details(report, outcome, state)
        saved = files['result.json']['close_preparation']
        self.assertEqual(saved['planned'], ['sound'])
        self.assertEqual(saved['checks'][0]['saved'], 'on')
        self.assertNotIn('current', saved['checks'][1])
        self.assertTrue(any('ordinary_close_preflight' in key for key in files))
        self.assertNotIn(b'private', build_failure_archive(report, files))

    def test_fl23_guard_diagnostic_reaches_export_without_sector_bytes(self):
        from a6700_unlock.diagnostic_records import safe_fl23_transaction_failure
        recipe=json.loads((Path(__file__).resolve().parents[1]/'src/a6700_unlock/data/fl23/recipe.json').read_text())
        row=recipe['guards'][645]
        failure=dict(phase='preflight',request_type='writer',comparison='guard',guard_index=645,
                     entry_index=None,device=recipe['devices'][row['device']],device_offset=row['device_offset'],
                     expected_sha256=row['sha256'],actual_sha256='a'*64,actual_raw_sha256='b'*64,
                     hash_scope='normalized',sectors='PRIVATE-SECTORS',serial='PRIVATE-SERIAL')
        operation=str(uuid.uuid4());trace=FailureTrace();trace.begin(operation)
        state=dict(action='inspect',operation_id=operation,result=dict(status='blocked',error='preimage changed'))
        outcome=dict(fl23_inspection=dict(status='error',transaction_failure=failure))
        report=trace.report(state,outcome)
        files=failure_details(report,outcome,state)
        self.assertEqual(report['error_code'],'guard_mismatch')
        saved=files['result.json']['fl23_transaction_failure']
        self.assertEqual(saved['guard_index'],645)
        self.assertEqual(saved['actual_raw_sha256'],'b'*64)
        self.assertNotIn(b'PRIVATE',build_failure_archive(report,files))
        from a6700_unlock.failure_feedback import subtransaction_files
        nested=subtransaction_files(dict(components=[dict(name='fl23',result=dict(status='error',transaction_failure=failure))]))
        self.assertTrue(any(v.get('fl23_transaction_failure')==saved for v in nested.values()))
        failure['device_offset']+=512
        self.assertIsNone(safe_fl23_transaction_failure(failure))

    def test_empty_plan_is_not_guard_mismatch_but_actual_guard_still_blocks(self):
        operation = str(uuid.uuid4())
        trace = FailureTrace(); trace.begin(operation)
        trace.progress('正在读取目标…')
        state = dict(action='inspect', operation_id=operation, result=dict(status='blocked', error='读取 timeout'))
        report = trace.report(state, dict(plan=dict(issues=[])))
        self.assertEqual(report['error_code'], 'usb_timeout')
        state['result']['compatibility_checks'] = ['structure']
        report = trace.report(state, dict(plan=dict(issues=[dict(kind='sector-guard-mismatch', index=0, role='guard')])))
        self.assertEqual(report['error_code'], 'guard_mismatch')

    def test_host_connection_reports_observations_and_exception_without_identifiers(self):
        from a6700_unlock import host_diagnostics as host
        from a6700_unlock.device_protocol import DeviceError

        operation = str(uuid.uuid4())
        trace = FailureTrace()
        trace.begin(operation)
        trace.progress('正在寻找唯一的 MSC 相机')
        with host.host_diagnostics() as evidence:
            host.observe_usb_ids([])
            host.observe_usb_ids([0x0e76, 0x0ec2, 0xffaa])
            host.observe_usb_ids([], libusb=True)
            host.observe_msc_driver([dict(service='usbstor')], [dict(service='winusb'), dict(service='private-driver')])
            try:
                try:
                    raise PermissionError(13, '/private/serial-and-filename')
                except PermissionError as exc:
                    raise DeviceError('private raw message') from exc
            except DeviceError as exc:
                host.observe_exception(exc)
        state = dict(action='inspect', operation_id=operation, result=dict(status='error', error='private raw message'))
        report = trace.report(state, host_evidence=evidence)
        events = {e['step_id'] for e in build_feedback(report)['diagnostic']['events']}
        self.assertTrue({'os_inventory_msc', 'os_inventory_audio_receiver', 'libusb_inventory_none',
                         'host_msc_driver_usbstor', 'host_msc_registered_winusb', 'os_inventory_msc_count_changed', 'host_errno_13'} <= events)
        archive = build_failure_archive(report, failure_details(report, {}, state))
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            record = json.loads(z.read('result.json'))['host_connection']
        self.assertEqual(record['os_inventory']['first']['msc'], 0)
        self.assertEqual(record['os_inventory']['last']['msc'], 1)
        self.assertEqual(record['os_inventory']['last']['other_product_ids'], [0xffaa])
        self.assertEqual(record['msc_driver']['last']['registered'], ['other', 'winusb'])
        self.assertEqual(record['exception_chain'][-1], dict(type='PermissionError', errno=13))
        self.assertNotIn(b'private', archive)
        with host.host_diagnostics() as next_evidence:
            self.assertEqual(next_evidence, {})
        self.assertNotIn('host_connection', trace.report(state, host_evidence=next_evidence))

    def test_opaque_usb_exception_is_classified_by_its_backend_error_number(self):
        from usb.core import USBError
        from a6700_unlock.host_diagnostics import host_diagnostics, observe_exception
        operation = str(uuid.uuid4())
        trace = FailureTrace()
        trace.begin(operation)
        with host_diagnostics() as evidence:
            observe_exception(USBError('private OS detail', error_code=-6, errno=16))
        state = dict(action='inspect', operation_id=operation, result=dict(status='error', error='unknown'))
        report = trace.report(state, host_evidence=evidence)
        self.assertEqual(report['error_code'], 'device_busy')
        events = {e['step_id'] for e in build_feedback(report)['diagnostic']['events']}
        self.assertTrue({'host_backend_error_code_-6', 'host_errno_16'} <= events)

    def test_missing_transaction_receipt_is_not_reported_as_no_write(self):
        operation = str(uuid.uuid4())
        trace = FailureTrace()
        trace.begin(operation)
        state = dict(action='unlock', operation_id=operation, result=dict(status='error', write_attempted=False))
        outcome = dict(write_attempted=None)
        report = trace.report(state, outcome)
        steps = {event['step_id'] for event in report['events']}
        self.assertIn('write_attempted_unknown', steps)
        self.assertNotIn('write_attempted_no', steps)
        self.assertNotIn('write_attempted', failure_details(report, outcome, state)['result.json'])

    def test_package_inspection_timeout_is_distinguishable_from_content_mismatch(self):
        operation = str(uuid.uuid4())
        trace = FailureTrace()
        trace.begin(operation)
        state = dict(action='inspect', operation_id=operation, result=dict(status='blocked'))
        outcome = dict(plan=dict(issues=[], read_sectors=10), fl23_inspection=dict(status='error', error='timed out'))
        report = trace.report(state, outcome)
        self.assertEqual(report['error_code'], 'usb_timeout')
        self.assertIn('inspection_package_check_failed', [event['step_id'] for event in report['events']])
        self.assertEqual(failure_details(report, outcome, state)['plan.json']['read_sectors'], 10)

    def test_merged_declaration_requires_both_confirmations_and_environment(self):
        with tempfile.TemporaryDirectory() as folder:
            controller = DesktopController(folder)
            controller.check_environment()
            for notice, prepared in ((False, True), (True, False), (True, None)):
                with self.assertRaises(ValueError):
                    controller.prepare_and_reserve(notice, prepared)
                self.assertFalse(controller.busy)
            controller.prepare_and_reserve(True, True)
            self.assertTrue(controller.busy)
            self.assertEqual(controller.action, 'inspect')
            with self.assertRaises(ValueError):
                controller.prepare_and_reserve(True, True)
        with tempfile.TemporaryDirectory() as folder:
            controller = DesktopController(folder, environment_provider=lambda: dict(ready=False, checks=[], device_access=False))
            controller.check_environment()
            with self.assertRaises(ValueError):
                controller.prepare_and_reserve(True, True)
            self.assertFalse(controller.busy)

    def test_failure_feedback_is_allowlisted_without_connecting(self):
        snapshot = dict(simulation=False, busy=False, operation_id=uuid.uuid4().hex,
                        action='inspect', result=dict(status='error', error='文件写入失败，状态：04000010 ftp://user:secret@192.0.2.1/private'))
        failure = operation_failure(snapshot)
        report = build_feedback(failure)
        self.assertEqual(report['diagnostic']['action'], 'inspect')
        self.assertEqual(report['diagnostic']['events'][0]['step_id'], 'camera_status_04000010')
        for private in ('secret', '192.0.2.1', '/private', 'ftp://'):
            self.assertNotIn(private, json.dumps(report))
        self.assertIsNone(operation_failure(dict(snapshot, simulation=True)))
        self.assertIsNone(operation_failure(dict(snapshot, result=dict(status='cancelled'))))
        update = operation_failure(dict(snapshot, action='update_exposure'))
        self.assertEqual(build_feedback(update)['diagnostic']['action'], 'update')

    def test_exposure_close_feedback_keeps_only_fixed_key_guard_reason(self):
        from a6700_unlock.failure_feedback import safe_close_preparation
        for code, status in (('exposure_keys_bound', 'blocked'), ('exposure_keys_unknown', 'unknown')):
            with self.subTest(code=code):
                value = safe_close_preparation(dict(status='required', checks=[dict(
                    id='exposure', status=status, reason_code=code, reason='private key history')]))
                self.assertEqual(value['checks'], [dict(id='exposure', status=status, reason_code=code)])

    def test_failure_trace_never_keeps_raw_progress(self):
        identity = str(uuid.uuid4())
        trace = FailureTrace();trace.begin(identity)
        trace.progress('正在认证相机 USB 服务模式 /Users/private/token')
        trace.progress('正在读取目标 ftp://secret@example')
        trace.progress('正在独立回读 secret')
        report = trace.report(dict(simulation=False, operation_id=identity, action='unlock',
                                   result=dict(status='verification-failed',error='private')))
        self.assertEqual([event['step_id'] for event in report['events'] if event['phase'] != 'environment'],
                         ['authenticate','read_targets','readback','operation_result'])
        self.assertEqual(report['stage_id'],'verify')
        self.assertNotIn('secret',json.dumps(report))
        self.assertNotIn('/Users',json.dumps(report))

    def test_blocked_inspection_reports_compatibility_categories_without_raw_values(self):
        with tempfile.TemporaryDirectory() as folder:
            controller = DesktopController(
                None, mode='physical', physical_state_dir=folder,
                environment_provider=lambda: dict(ready=True, checks=[], device_access=False))
            controller.check_environment()
            controller.prepare_and_reserve(True, True)
            reserved = controller.snapshot()
            issues = [
                dict(kind='sector-guard-mismatch', role='guard', index=0, device='/private/location', offset=174735,
                     superblock_difference='runtime_fields_only', actual_sha256='f' * 64),
                dict(kind='sector-guard-mismatch', role='target', index=67),
                dict(kind='unknown-field', edit_id='private-field', actual='deadbeef'),
                dict(kind='unknown-field', edit_id='repeat'),
                dict(kind='unreviewed', actual='secret'),
            ]
            outcome = dict(status='blocked', device_access=True, write_attempted=False,
                           settings_write_attempted=False, verified=False,
                           plan=dict(compatible=False, issues=issues, profile_sha256='a' * 64))
            trace = FailureTrace()
            with patch('a6700_unlock.failure_feedback.sys.platform', 'win32'), \
                    patch('a6700_unlock.failure_feedback.platform.win32_ver',
                          return_value=('10', '10.0.19045', '', '')):
                trace.begin(reserved['operation_id'], reserved)
            with patch.object(controller.service, 'perform', return_value=outcome):
                state = controller.run_reserved()
            self.assertEqual(state['phase'], 'result')
            self.assertFalse(state['compatible'])
            self.assertFalse(state['write_attempted'])
            self.assertIn('本次未写入', state['result']['detail'])
            report = trace.report(state, outcome)
            diagnostic = build_feedback(report)['diagnostic']
            self.assertEqual(diagnostic['stage_id'], 'inspect')
            self.assertEqual(diagnostic['error_code'], 'guard_mismatch')
            self.assertEqual([event['step_id'] for event in diagnostic['events'] if
                              event['step_id'].startswith(('windows_', 'compatibility_'))],
                             ['windows_10.0.19045', 'compatibility_structure',
                              'compatibility_target-content', 'compatibility_unknown-feature-state'])
            steps = {event['step_id'] for event in diagnostic['events']}
            self.assertTrue({'check_guard_0', 'check_target_67', 'superblock_runtime_fields_only',
                             'settings_write_attempted_no'} <= steps)
            files = failure_details(report, outcome, state)
            self.assertEqual(files['plan.json']['issues'][0], dict(
                kind='sector-guard-mismatch', check_index=0, role='guard',
                superblock_difference='runtime_fields_only'))
            self.assertEqual(files['plan.json']['profile_sha256'], 'a' * 64)
            archive = build_failure_archive(report, files)
            self.assertEqual(archive, build_failure_archive(report, files))
            for private in ('/private/location', '174735', 'private-field', 'deadbeef', 'secret', 'f' * 64):
                self.assertNotIn(private, json.dumps(diagnostic))
                self.assertNotIn(private.encode(), archive)

    def test_macos_authorization_and_interface_capture_have_distinct_stages(self):
        identity = str(uuid.uuid4())
        trace = FailureTrace()
        trace.begin(identity)
        trace.progress('首次接管需要 macOS 授权')
        trace.progress('正在接管相机 MSC 接口…')
        snapshot = dict(simulation=False, operation_id=identity, action='inspect',
                        result=dict(status='error', error='管理员授权后仍未找到唯一 Sony MSC 相机'))
        report = trace.report(snapshot)
        self.assertEqual(report['error_code'], 'device_missing')
        self.assertEqual([event['step_id'] for event in report['events'] if event['phase'] == 'connect'],
                         ['request_macos_authorization', 'claim_interface', 'operation_result'])

    def test_edited_failure_description_retains_separate_pending_identity(self):
        failure=operation_failure(dict(simulation=False,operation_id=str(uuid.uuid4()),
                                      action='inspect',result=dict(status='error')))
        with tempfile.TemporaryDirectory() as folder:
            def offline(*args, **kwargs):raise OSError('synthetic')
            with patch('a6700_unlock.feedback.time.sleep'):
                upload_feedback(failure,'first',state_dir=folder,opener=offline)
                upload_feedback(failure,'edited',state_dir=folder,opener=offline)
            rows=[json.loads(path.read_text(encoding='utf-8')) for path in Path(folder,'feedback-pending').glob('*.json')]
            self.assertEqual(len(rows),2)
            self.assertEqual({row['payload']['description'] for row in rows},{'first','edited'})
            self.assertEqual(len({row['payload']['feedback_id'] for row in rows}),2)

    def test_optional_contact_preserves_existing_feedback_fields(self):
        failure = operation_failure(dict(simulation=False, operation_id=str(uuid.uuid4()),
                                         action='inspect', result=dict(status='error')))
        anon = build_feedback(failure, '连接后报错')
        contact = build_feedback(failure, '连接后报错', email=' test@example.com ')
        self.assertEqual(set(anon), set(contact))
        self.assertEqual(anon['diagnostic'], contact['diagnostic'])
        self.assertEqual(contact['description'], '连接后报错\n\n联系邮箱：test@example.com')
        with self.assertRaises(ValueError):
            build_feedback(failure, email='test@example.com\nprivate')

    def test_failure_bridge_requires_preview_and_keeps_network_outside_camera(self):
        from a6700_unlock.desktop import physical_bridge
        with tempfile.TemporaryDirectory() as folder:
            controller=DesktopController(None,mode='physical',physical_state_dir=folder)
            controller.action='inspect';controller.phase='result'
            controller.result=dict(status='error',error='状态：04000010 private',success=False)
            identity=str(uuid.UUID(controller.operation_id));output=io.StringIO()
            commands=[dict(command='upload_failure_feedback',operation_id=identity,confirmed=True),
                      dict(command='preview_failure_feedback'),
                      dict(command='upload_failure_feedback',operation_id=str(uuid.uuid4()),confirmed=True),
                      dict(command='upload_failure_feedback',operation_id=identity,confirmed=True,description='synthetic'),
                      dict(command='shutdown')]
            with patch.object(physical_bridge,'DesktopController',return_value=controller), \
                    patch('a6700_unlock.feedback.recover_diagnostic',return_value=None), \
                    patch('a6700_unlock.diagnostics.load_unfinished_recorder',return_value=None), \
                    patch('a6700_unlock.feedback.upload_feedback',return_value=dict(status='received',feedback_id='synthetic')) as upload, \
                    patch.object(controller.service,'perform') as camera, \
                    patch('sys.argv',['test','--state-dir',folder]), \
                    patch('sys.stdin',io.StringIO(''.join(json.dumps(command)+'\n' for command in commands))), \
                    patch('sys.stdout',output):
                physical_bridge.main()
            messages=[json.loads(line) for line in output.getvalue().splitlines()]
            self.assertEqual(len([row for row in messages if row['type']=='error']),2)
            self.assertEqual(len([row for row in messages if row['type']=='failure-feedback-preview']),1)
            upload.assert_called_once();camera.assert_not_called()
            self.assertFalse(upload.call_args.kwargs['include_artifact'])
            self.assertTrue(upload.call_args.kwargs['failure_archive'].startswith(b'PK\x03\x04'))
            self.assertNotIn('private',json.dumps(upload.call_args.args[0]))

    def test_failure_archive_is_allowlisted_and_reuses_the_same_feedback_receipt(self):
        identity = str(uuid.uuid4())
        snapshot = dict(operation_id=identity, action='inspect', result=dict(status='blocked'))
        local = dict(run_directory='/private/run', verified=False, write_attempted=False,
                     plan=dict(compatible=False, issues=[
                         dict(kind='unknown-field', edit_id='approved', offset=54321, actual='deadbeef'),
                         dict(kind='unknown-field', edit_id='/unreviewed/value', actual='badvalue'),
                         dict(kind='sector-guard-mismatch', role='target', index=128, device='/private/device'),
                         dict(kind='sector-guard-mismatch', role='guard', index=0,
                              superblock_difference='runtime_fields_only', actual_sha256='f' * 64),
                         dict(kind='sector-guard-mismatch', role='guard', index=67, known_ftp_variant=True),
                     ]))
        trace = FailureTrace()
        trace.begin(identity)
        report = trace.report(snapshot, local)
        steps = {event['step_id'] for event in build_feedback(report)['diagnostic']['events']}
        self.assertTrue({'check_guard_0', 'check_guard_67', 'superblock_runtime_fields_only',
                         'check_known_ftp_variant_67', 'write_attempted_no'} <= steps)
        files = failure_details(report, local, snapshot, {'approved'})
        blob = build_failure_archive(report, files)
        self.assertEqual(blob, build_failure_archive(report, files))
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            self.assertEqual(set(archive.namelist()), {'report.json', 'plan.json', 'result.json'})
            issues = json.loads(archive.read('plan.json'))['issues']
            self.assertEqual(issues, [
                dict(kind='unknown-field', check_id='approved'),
                dict(kind='unknown-field'),
                dict(kind='sector-guard-mismatch', role='target', check_index=128),
                dict(kind='sector-guard-mismatch', role='guard', check_index=0,
                     superblock_difference='runtime_fields_only'),
                dict(kind='sector-guard-mismatch', role='guard', check_index=67, known_ftp_variant=True),
            ])
            for name in archive.namelist():
                for private in ('/private', '/unreviewed', '54321', 'deadbeef', 'badvalue', 'f' * 64):
                    self.assertNotIn(private, archive.read(name).decode())

        requests = []
        class Accepted:
            status = 201
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def read(self):
                return b'{"status":"received"}'

        def opener(request, timeout):
            requests.append(request)
            if len(requests) == 2:
                raise HTTPError(request.full_url, 503, 'storage', {},
                                io.BytesIO(b'{"error":{"code":"storage_unavailable"}}'))
            return Accepted()

        with tempfile.TemporaryDirectory() as folder, patch('a6700_unlock.feedback.time.sleep'):
            first = upload_feedback(report, state_dir=folder, opener=opener, failure_archive=blob)
            retry = upload_feedback(report, state_dir=folder, opener=opener, failure_archive=blob)
        self.assertEqual(first['status'], 'received')
        self.assertEqual(first['feedback_id'], retry['feedback_id'])
        attachment = '/v1/feedback/' + first['feedback_id'] + '/artifact'
        self.assertEqual([r.full_url.endswith(attachment) for r in requests], [False, True, True, True])
        self.assertEqual([r.data for r in requests[1:]], [blob, blob, blob])
        self.assertEqual(len({r.get_header('X-delete-token') for r in requests}), 1)

    def test_package_timeout_report_uses_current_child_and_drops_private_artifacts(self):
        identity = str(uuid.uuid4())
        snapshot = dict(operation_id=identity, action='unlock',
                        result=dict(status='partial', error='USB timed out'))
        acknowledged = dict(sequence=17, phase='startup_pause', operation='writer',
                            request='attempted', reply='accepted', native_status=0)
        missing_reply = dict(sequence=18, phase='carrier_replace', operation='carrier_chunk',
                             request='attempted', reply='not_observed', transport_stage='fetch_reply',
                             chunk_index=1, request_hex='private-request', nonce='private-nonce')
        child = dict(action='unlock', status='uncertain', transaction_phase='carrier_replace',
                     write_attempted=True, verified=False, service_restore_verified=False,
                     error='USB timed out /private/path', run_directory='/private/path',
                     request_steps=[dict(acknowledged, sequence=i) for i in range(1, 17)]
                     + [acknowledged, missing_reply],
                     write_intent=dict(action='unlock', before_flags=3, after_flags=7,
                         installed_revision=6, target_revision=6, changed_bytes=14,
                         selected_features=['custom_shutter_sound', '/private/path'],
                         carrier_sha256='private-hash', preimages=['private-preimage']))
        outcome = dict(status='partial', components=[
            dict(name='ordinary', result=dict(status='no-op', write_attempted=False)),
            dict(name='fl23', result=child),
            dict(name='/private/path', result=dict(status='error'))
        ])

        trace = FailureTrace()
        trace.begin(identity)
        trace.progress('正在读取创意外观与自定义快门声载荷、参数和菜单状态…')
        report = trace.report(snapshot, outcome)
        payload = build_feedback(report)['diagnostic']
        self.assertEqual(payload['stage_id'], 'execute')
        self.assertIn('package_carrier_replace_carrier_chunk_fetch_reply_not_observed',
                      [event['step_id'] for event in payload['events']])

        archive_bytes = build_failure_archive(report, failure_details(report, outcome, snapshot))
        prefix = 'subtransactions/02-fl23/'
        with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
            result = json.loads(archive.read(prefix + 'result.json'))
            self.assertEqual(result['error_code'], 'usb_timeout')
            self.assertTrue(result['write_attempted'])
            self.assertFalse(result['service_restore_verified'])
            intent = json.loads(archive.read(prefix + 'write-intent.json'))
            self.assertEqual((intent['before_flags'], intent['after_flags']), (3, 7))
            self.assertEqual(intent['selected_features'], ['custom_shutter_sound'])
            steps = json.loads(archive.read(prefix + 'requests.json'))['steps']
            self.assertEqual(len(steps), 12)
            self.assertEqual(steps[-2], acknowledged)
            self.assertEqual((steps[-1]['reply'], steps[-1]['transport_stage']),
                             ('not_observed', 'fetch_reply'))
            for member in archive.namelist():
                self.assertNotIn(b'private', archive.read(member))
                self.assertNotIn('private', member)

    def test_automatic_failure_preference_preserves_explicit_off(self):
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder)
            self.assertTrue(auto_failure_enabled(state))
            set_auto_failure_enabled(state, False)
            self.assertFalse(auto_failure_enabled(state))
            set_auto_failure_enabled(state, True)
            self.assertTrue(auto_failure_enabled(state))
            (state / 'automatic-failure-feedback.json').write_text('{"enabled":1}', encoding='utf-8')
            self.assertFalse(auto_failure_enabled(state))

    def test_automatic_failure_upload_defaults_on_and_sends_no_email(self):
        from a6700_unlock.desktop import physical_bridge
        for preference in (None, False, True):
            enabled = preference is not False
            with self.subTest(preference=preference), tempfile.TemporaryDirectory() as folder:
                controller = DesktopController(None, mode='physical', physical_state_dir=folder,
                    environment_provider=lambda: dict(ready=True, checks=[], device_access=False))
                controller.check_environment()
                output = io.StringIO()
                uploaded = Event()

                def upload(*args, **kwargs):
                    uploaded.set()
                    return dict(status='received', feedback_id='synthetic')

                def commands():
                    yield json.dumps(dict(command='set_usage', enabled=False))
                    if preference is not None:
                        yield json.dumps(dict(command='set_automatic_failure_feedback', enabled=preference))
                    yield json.dumps(dict(command='start_usage'))
                    yield json.dumps(dict(command='prepare_and_inspect', acknowledged=True, prepared=True))
                    if enabled:
                        self.assertTrue(uploaded.wait(5))
                    else:
                        self.assertFalse(uploaded.wait(0.15))
                    yield json.dumps(dict(command='shutdown'))

                with patch.object(physical_bridge, 'DesktopController', return_value=controller), \
                     patch.object(controller.service, 'perform', return_value=dict(status='blocked', plan=dict(
                         compatible=False, issues=[dict(kind='unknown-field')]))), \
                     patch('a6700_unlock.feedback.recover_diagnostic', return_value=None), \
                     patch('a6700_unlock.diagnostics.load_unfinished_recorder', return_value=None), \
                     patch('a6700_unlock.feedback.upload_feedback', side_effect=upload) as send, \
                     patch('sys.argv', ['test', '--state-dir', folder]), \
                     patch('sys.stdin', commands()), patch('sys.stdout', output):
                    physical_bridge.main()

                self.assertEqual(send.call_count, int(enabled))
                self.assertNotIn('failure-feedback-result', output.getvalue())
                if enabled:
                    self.assertEqual(send.call_args.kwargs['email'], '')
                    with zipfile.ZipFile(io.BytesIO(send.call_args.kwargs['failure_archive'])) as archive:
                        self.assertIn('plan.json', archive.namelist())

    def test_custom_sound_diagnostic_records_and_failure_details_stay_allowlisted(self):
        from a6700_unlock.diagnostic_records import collect

        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder)
            run = state / 'runs' / ('looks-' + 'a' * 32)
            run.mkdir(parents=True)
            (run / 'result.json').write_text(json.dumps(dict(
                action='inspect', status='inspected', verified=True, device_access=True,
                write_attempted=False, selected_features=['custom_shutter_sound'],
                final_features=[dict(id='custom_shutter_sound', state='error')],
                plan=dict(features=[dict(id='custom_shutter_sound', state='error')]),
            )), encoding='utf-8')
            (run / 'fl23-inspect-result.json').write_text(json.dumps(dict(
                status='inspected',
                plan=dict(features=[dict(id='fl23', state='enabled'),
                                    dict(id='custom_shutter_sound', state='enabled')]),
                custom_sound_runtime=dict(
                    status='error',
                    error='/private/raw-error-text boot=deadbeef',
                    native_status=8,
                    diagnostic=dict(
                        category='autoload-pending-blocked',
                        recovery_mode='close-custom-sound',
                        boot_socket=True,
                        boot_page_matches=1,
                        autoload_present=True,
                        autoload_step=2,
                        autoload_status=-17,
                        boot_id='01234567-secret-boot-id',
                        bias='0x19000000',
                    ),
                ),
            )), encoding='utf-8')
            collected = collect(state)
            self.assertEqual(len(collected['records']), 1)
            rec = collected['records'][0]
            self.assertEqual(rec['selected_features'], ['custom_shutter_sound'])
            self.assertEqual(rec['final_features'], [dict(id='custom_shutter_sound', state='error')])
            self.assertEqual(rec['fl23_features'][1], dict(id='custom_shutter_sound', state='enabled'))
            self.assertEqual(rec['custom_sound_runtime']['diagnostic']['category'], 'autoload-pending-blocked')
            self.assertEqual(rec['custom_sound_runtime']['diagnostic']['autoload_status'], -17)
            for forbidden in ('/private', 'deadbeef', '01234567-secret', '0x19000000', 'raw-error-text'):
                self.assertNotIn(forbidden, json.dumps(collected))

        identity = str(uuid.uuid4())
        trace = FailureTrace()
        trace.begin(identity)
        outcome = dict(
            status='blocked', write_attempted=False, settings_write_attempted=False, verified=False,
            fl23_inspection=dict(custom_sound_runtime=dict(
                status='error',
                error='secret path /tmp/x',
                native_status=8,
                diagnostic=dict(
                    category='no-boot-context',
                    recovery_mode='power-cycle-wait',
                    boot_socket=False,
                    bias=0x19000000,
                ),
            )),
            plan=dict(compatible=False, issues=[], features=[dict(id='custom_shutter_sound', state='error')]),
        )
        snapshot = dict(operation_id=identity, action='inspect', result=dict(status='blocked'))
        report = trace.report(snapshot, outcome)
        files = failure_details(report, outcome, snapshot)
        self.assertEqual(files['result.json']['custom_sound_runtime']['diagnostic']['category'], 'no-boot-context')
        self.assertEqual(files['plan.json']['features'], [dict(id='custom_shutter_sound', state='error')])
        self.assertNotIn('/tmp/x', json.dumps(files))
        self.assertNotIn(str(0x19000000), json.dumps(files))
        self.assertNotIn('bias', json.dumps(files))


if __name__ == '__main__':
    unittest.main()
