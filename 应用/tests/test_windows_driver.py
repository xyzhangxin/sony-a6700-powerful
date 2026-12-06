"""Camera-free Windows driver preparation tests; no SetupAPI or USB writes."""
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch

from a6700_unlock.device_protocol import DeviceError
from a6700_unlock import windows_driver as driver


class WindowsDriverTests(unittest.TestCase):
    def test_only_fixed_camera_pids_and_winusb_are_allowed(self):
        with patch.object(driver, 'wdi_path', return_value=Path('wdi-simple.exe')):
            command = driver.driver_arguments(0x0E76, Path('destination'))
        self.assertEqual(command[1:7], ['--vid', '0x054C', '--pid', '0x0E76', '--type', '0'])
        with self.assertRaises(ValueError):
            driver.driver_arguments(0x1234, Path('destination'))

    def test_bind_verifies_result_independently(self):
        completed = SimpleNamespace(returncode=0)
        with patch.object(driver, 'driver_arguments', return_value=['fixed-wdi']), \
             patch.object(driver.subprocess, 'run', return_value=completed) as run, \
             patch.object(driver, 'driver_state', return_value=dict(winusb=True)):
            with tempfile.TemporaryDirectory() as folder:
                driver.bind(0x0E76, folder)
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0], ['fixed-wdi'])

    def test_prepare_is_silent_when_both_identities_are_ready(self):
        def state(pid):
            return dict(pid=pid, present_count=int(pid == 0x0E76), present=pid == 0x0E76, winusb=True)
        with patch('sys.platform', 'win32'), patch.object(driver, 'driver_state', side_effect=state), \
             patch.object(driver, 'DriverSession', side_effect=AssertionError('unexpected UAC')):
            self.assertIsNone(driver.prepare(Path('unused')))

    def test_prepare_starts_one_driver_only_elevated_session(self):
        def state(pid):
            return dict(pid=pid, present_count=int(pid == 0x0E76), present=pid == 0x0E76, winusb=pid == 0x0E76)
        session = Mock(); session.start.return_value = session
        with patch('sys.platform', 'win32'), patch.object(driver, 'driver_state', side_effect=state), \
             patch.object(driver, 'service_staged', return_value=False), \
             patch.object(driver, 'DriverSession', return_value=session) as factory:
            result = driver.prepare(Path('state'))
        self.assertIs(result, session)
        factory.assert_called_once()
        session.start.assert_called_once_with()

    def test_driver_session_accepts_initial_or_service_ready_without_timeout(self):
        for stage in ('initial_ready','service_ready'):
            with tempfile.TemporaryDirectory() as folder:
                session=driver.DriverSession(folder)
                session.status.write_text(json.dumps(dict(stage=stage,pid=0x0336)), encoding='utf-8')
                with patch.object(driver, '_runas', return_value=123), \
                     patch.object(driver, '_current_msc', return_value=dict(winusb=True)):
                    self.assertIs(session.start(), session)

    def test_staged_service_waits_for_current_msc_binding(self):
        with tempfile.TemporaryDirectory() as folder:
            session = driver.DriverSession(folder)
            with patch.object(driver, '_runas', return_value=123), \
                 patch.object(driver, '_current_msc', side_effect=[dict(winusb=False), dict(winusb=True)]), \
                 patch.object(session, '_exit_code', return_value=None), \
                 patch.object(driver, 'driver_state', return_value=dict(winusb=False)), \
                 patch.object(driver, 'service_staged', return_value=True), \
                 patch.object(driver.time, 'sleep') as wait:
                self.assertIs(session.start(), session)
                wait.assert_called_once()

    def test_installer_failure_keeps_exit_code_without_capturing_output(self):
        with patch.object(driver, 'driver_arguments', return_value=['fixed-wdi']), \
             patch.object(driver.subprocess, 'run', return_value=SimpleNamespace(returncode=-9, stdout='private details')):
            with tempfile.TemporaryDirectory() as folder:
                with self.assertRaises(DeviceError) as caught:
                    driver.bind(0x0e76, folder)
        self.assertEqual(driver._failure_details(caught.exception, 'msc-bind'),
                         dict(phase='msc-bind', reason='installer-exit', exit_code=-9))

    def test_worker_failure_survives_status_file_and_primary_feedback_redaction(self):
        from a6700_unlock.host_diagnostics import host_diagnostics, host_events
        from a6700_unlock.failure_feedback import FailureTrace
        from a6700_unlock.feedback import build_feedback
        import uuid
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); status = root/'status.json'; request = root/'request.json'
            request.write_text(json.dumps(dict(schema=1, status_path=str(status),
                stop_path=str(root/'stop'), destination=str(root/'wdi'))), encoding='utf-8')
            failure = driver._driver_error('private installer path', 'installer-exit', exit_code=5)
            with patch.object(driver, 'is_admin', return_value=True), \
                 patch.object(driver, '_current_msc', return_value=dict(pid=0x0e76, winusb=False)), \
                 patch.object(driver, 'bind', side_effect=failure):
                self.assertEqual(driver.run_worker(request), 1)
            frame = json.loads(status.read_text(encoding='utf-8'))
            self.assertEqual(frame['failure'], dict(phase='msc-bind', reason='installer-exit', exit_code=5))
            frame['failure']['private_field'] = 'private identifier'
            session = driver.DriverSession(root)
            with host_diagnostics() as evidence, \
                 patch.object(driver, '_runas', return_value=123), \
                 patch.object(session, '_status', return_value=frame):
                with self.assertRaises(DeviceError):session.start()
            self.assertNotIn('private', str(evidence))
            trace = FailureTrace(); operation = str(uuid.uuid4()); trace.begin(operation)
            state = dict(action='inspect', operation_id=operation, result=dict(status='error', error='unknown'))
            report = trace.report(state, host_evidence=evidence)
            events = {e['step_id'] for e in build_feedback(report)['diagnostic']['events']}
            self.assertTrue({'host_driver_msc-bind_installer-exit', 'host_driver_exit_code_5'} <= events)
            self.assertNotIn('private', str(report))

    def test_driver_failure_evidence_rejects_unbounded_or_unapproved_fields(self):
        from a6700_unlock.host_diagnostics import safe_driver_failure
        self.assertIsNone(safe_driver_failure(dict(phase='private path', reason='worker-error')))
        self.assertIsNone(safe_driver_failure(dict(phase=[], reason='worker-error')))
        self.assertIsNone(safe_driver_failure(dict(phase='helper-wait', reason='raw exception')))
        self.assertEqual(safe_driver_failure(dict(phase='helper-wait', reason='helper-exited',
            exit_code=True, errno=2**40, winerror=5, raw='private')),
            dict(phase='helper-wait', reason='helper-exited', winerror=5))

    def test_helper_exit_observer_preserves_native_handle_and_exit_code(self):
        with tempfile.TemporaryDirectory() as folder:
            session = driver.DriverSession(folder)
            session.handle = 0x1234567812345678
            kernel = Mock()
            def read_code(handle, output):
                self.assertEqual(handle.value, session.handle)
                output._obj.value = native_code
                return 1
            kernel.GetExitCodeProcess.side_effect = read_code
            with patch.object(driver.ctypes, 'WinDLL', return_value=kernel, create=True):
                for native_code, expected in ((259, None), (0, 0), (1, 1)):
                    self.assertEqual(session._exit_code(), expected)
                self.assertEqual(kernel.GetExitCodeProcess.argtypes[0], driver.wintypes.HANDLE)
            kernel.CloseHandle.assert_not_called()
            with self.assertRaises(DeviceError):
                session.handle = None
                session._exit_code()

    def test_driver_helper_exit_without_ready_status_fails_without_full_timeout(self):
        for code in (0, 1, 0xc0000005):
            with self.subTest(code=code), tempfile.TemporaryDirectory() as folder:
                session = driver.DriverSession(folder)
                with patch.object(driver, '_runas', return_value=123), \
                     patch.object(driver, '_current_msc', return_value=None), \
                     patch.object(session, '_exit_code', return_value=code, create=True), \
                     patch.object(driver.time, 'monotonic', side_effect=[0, 0, 361]), \
                     patch.object(driver.time, 'sleep') as sleep:
                    with self.assertRaisesRegex(DeviceError, '驱动助手已退出'):
                        session.start()
                sleep.assert_not_called()

    def test_completed_ready_helper_allows_msc_reenumeration_before_return(self):
        with tempfile.TemporaryDirectory() as folder:
            session = driver.DriverSession(folder)
            with patch.object(driver, '_runas', return_value=123), \
                 patch.object(session, '_status', return_value={'stage':'service_ready'}), \
                 patch.object(driver, '_current_msc', side_effect=[None, dict(winusb=True)]), \
                 patch.object(session, '_exit_code', side_effect=AssertionError('ready helper must not be treated as a crash')), \
                 patch.object(driver.time, 'sleep') as sleep:
                self.assertIs(session.start(), session)
                sleep.assert_called_once_with(.25)

    def test_driver_helper_final_status_race_is_read_before_reporting_exit(self):
        with tempfile.TemporaryDirectory() as folder:
            session = driver.DriverSession(folder)
            with patch.object(driver, '_runas', return_value=123), \
                 patch.object(driver, '_current_msc', return_value=dict(winusb=True)), \
                 patch.object(driver, 'driver_state', return_value=dict(winusb=False)), \
                 patch.object(driver, 'service_staged', return_value=False), \
                 patch.object(session, '_exit_code', return_value=0), \
                 patch.object(session, '_status', side_effect=[{}, {'stage':'service_ready'}, {'stage':'service_ready'}]), \
                 patch.object(driver.time, 'sleep') as sleep:
                self.assertIs(session.start(), session)
                sleep.assert_not_called()

    def test_helper_error_wins_over_staged_driver_and_closes_session(self):
        with tempfile.TemporaryDirectory() as folder:
            session = driver.DriverSession(folder)
            session.status.write_text(json.dumps(dict(stage='error', error='fixture')))
            with patch('sys.platform', 'win32'), patch.object(driver, 'DriverSession', return_value=session), \
                 patch.object(driver, '_runas', return_value=None), \
                 patch.object(driver, '_current_msc', return_value=dict(winusb=False)), \
                 patch.object(driver, 'service_staged', return_value=True):
                with self.assertRaisesRegex(DeviceError, 'fixture'):
                    driver.prepare(folder)
            self.assertTrue(session.stop.exists())

    def test_driver_state_prefers_present_port_and_rejects_duplicate_camera(self):
        old = dict(pid=0x0e76, service='winusb')
        current = dict(pid=0x0e76, service='usbstor')
        with patch.object(driver, 'devices', side_effect=[[old, current], [current]]):
            self.assertFalse(driver.driver_state(0x0e76)['winusb'])
        with patch.object(driver, 'devices', side_effect=[[old], []]):
            self.assertFalse(driver.driver_state(0x0e76)['winusb'])
        with patch.object(driver, 'devices', return_value=[current, old]):
            with self.assertRaisesRegex(DeviceError, '多台'):
                driver._current_msc()

    def test_prepare_waits_for_newly_enumerated_msc_before_driver_decision(self):
        current = dict(pid=0x0e76, winusb=False)
        with patch('sys.platform', 'win32'), patch.object(driver, '_current_msc', side_effect=[None, current]), \
             patch.object(driver, 'devices', side_effect=[[], [dict(pid=0x0e76)]]), \
             patch.object(driver.time, 'sleep') as wait, patch.object(driver, 'DriverSession') as session:
            self.assertIs(driver.prepare(Path('unused')), session.return_value.start.return_value)
            wait.assert_called_once_with(.5)
            session.return_value.start.assert_called_once()

    def test_prepare_without_msc_explains_known_modes_and_preserves_unknown_fallback(self):
        for pids, message in (([], '数据线|数据传输'), ([0x0ec2], '数据传输'),
                              ([0x0ec3, 0x0e78], '电脑遥控'), ([0x04ef], '供电'),
                              ([0xabcd], None)):
            with self.subTest(pids=pids), patch('sys.platform', 'win32'), \
                 patch.object(driver, '_current_msc', return_value=None), \
                 patch.object(driver, 'devices', return_value=[dict(pid=p) for p in pids]), \
                 patch.object(driver.time, 'sleep') as sleep, patch.object(driver, 'DriverSession') as session:
                if message:
                    with self.assertRaisesRegex(DeviceError, message):
                        driver.prepare(Path('unused'))
                else:
                    self.assertIsNone(driver.prepare(Path('unused')))
                self.assertLessEqual(sleep.call_count, 8)
                session.assert_not_called()

    def test_worker_binds_msc_then_service_with_one_process(self):
        calls = []
        def state(pid):
            present = pid != 0x047D and (pid != 0x0336 or 0x0336 in calls)
            return dict(pid=pid, present_count=int(present), present=present, winusb=pid in calls)
        def bind(pid, destination):
            calls.append(pid)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); status = root/'status.json'
            request = root/'request.json'
            request.write_text(json.dumps(dict(schema=1, status_path=str(status),
                stop_path=str(root/'stop'), destination=str(root/'wdi'), wait_seconds=1)), encoding='utf-8')
            with patch.object(driver, 'is_admin', return_value=True), \
                 patch.object(driver, 'driver_state', side_effect=state), \
                 patch.object(driver, 'bind', side_effect=bind):
                self.assertEqual(driver.run_worker(request), 0)
            self.assertEqual(json.loads(status.read_text(encoding='utf-8'))['stage'], 'service_ready')
        self.assertEqual(calls, [0x0E76, 0x0336])

    def test_utf16_inf_is_accepted_for_staging_and_driver_store_scan(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); inf=root/'usb_device.inf'
            text='DeviceID   = "VID_054C&PID_0336"\nAddService = WinUSB,0x00000002,WinUSB_ServiceInstall\n'
            inf.write_bytes(b'\xff\xfe'+text.encode('utf-16le'))
            completed=SimpleNamespace(returncode=0)
            with patch.object(driver.subprocess,'run',return_value=completed),                  patch.object(driver,'service_staged',return_value=True):
                self.assertTrue(driver.stage_service(root))
            (root/'oem1.inf').write_bytes(inf.read_bytes())
            with patch.object(driver,'_driver_store',return_value=root),                  patch('sys.platform','win32'):
                self.assertTrue(driver.service_staged())

    def test_stage_service_accepts_only_exact_inf_and_verifies_driver_store(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder); inf=root/'usb_device.inf'
            inf.write_text('DeviceID   = "VID_054C&PID_0336"\nAddService = WinUSB,0x00000002,WinUSB_ServiceInstall\n', encoding='utf-8')
            completed=SimpleNamespace(returncode=0)
            with patch.object(driver.subprocess,'run',return_value=completed) as run,                  patch.object(driver,'service_staged',return_value=True):
                self.assertTrue(driver.stage_service(root))
            self.assertEqual(run.call_args.args[0][0],'pnputil.exe')
            inf.write_text('DeviceID   = "VID_054C&PID_9999"', encoding='utf-8')
            with self.assertRaises(DeviceError):driver.stage_service(root)

    def test_worker_requires_elevation_and_never_falls_back_to_main_app(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); status = root/'status.json'; request = root/'request.json'
            request.write_text(json.dumps(dict(schema=1, status_path=str(status),
                stop_path=str(root/'stop'), destination=str(root/'wdi'))), encoding='utf-8')
            with patch.object(driver, 'is_admin', return_value=False), \
                 patch.object(driver, 'bind', side_effect=AssertionError('unexpected installer')):
                self.assertEqual(driver.run_worker(request), 1)
            self.assertEqual(json.loads(status.read_text(encoding='utf-8'))['stage'], 'error')

    def test_backend_closes_driver_helper_after_success_or_failure(self):
        from a6700_unlock.usb.backend import UsbBackend
        # The patch target below resolves through the package attribute, which
        # only exists once the submodule has been imported; that import needs
        # PyUSB, so hosts without it skip instead of erroring.
        try:
            from a6700_unlock.usb import legacy  # noqa: F401
        except ImportError:
            self.skipTest('PyUSB required for backend patch target')
        for error in (None, DeviceError('synthetic auth failure')):
            session = Mock()
            with patch('sys.platform', 'win32'), \
                 patch('a6700_unlock.usb.backend.payloads', return_value={}), \
                 patch('a6700_unlock.windows_driver.prepare', return_value=session), \
                 patch('a6700_unlock.usb.legacy.get_libusb_backend'), \
                 patch('a6700_unlock.usb.legacy.run_authentication',
                       **({'side_effect': error} if error else {'return_value': (Mock(), Mock())})) as authenticate:
                backend = UsbBackend(SimpleNamespace())
                if error:
                    with self.assertRaises(DeviceError): backend.__enter__()
                else:
                    self.assertIs(backend.__enter__(), backend)
                self.assertEqual(authenticate.call_args.args[2], 45.0)
                session.close.assert_called_once_with()


if __name__ == '__main__':
    unittest.main()
