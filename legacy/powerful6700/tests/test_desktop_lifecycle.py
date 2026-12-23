"""Camera-free coverage for worker draining and interrupted transaction evidence."""
import io
import json
import tempfile
import unittest
from unittest.mock import patch

from a6700_unlock.desktop.controller import DesktopController
from a6700_unlock.desktop import physical_bridge


class DesktopLifecycleTests(unittest.TestCase):
    def test_oversized_desktop_request_is_rejected_locally_with_matching_id(self):
        from test_windows_client_transport import client_module
        from types import SimpleNamespace
        stream = io.StringIO()
        client = client_module.ServiceClient()
        client.process = SimpleNamespace(poll=lambda: None, stdin=stream)
        client._accepting_requests = True
        rows = []
        client.event.connect(lambda generation, value: rows.append(value))
        # Character count is under the limit; UTF-8 JSON bytes are over it.
        client.send('upload_feedback', request_id='large-feedback', description='汉' * 3000, images=[])
        self.assertEqual(stream.getvalue(), '')
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['type'], 'error')
        self.assertEqual(rows[0]['request_id'], 'large-feedback')
        self.assertTrue(client._accepting_requests)
        self.assertFalse(stream.closed)
        client.send('inspect', request_id='next')
        self.assertEqual(json.loads(stream.getvalue())['request_id'], 'next')

    def test_slot_reader_excludes_new_device_operations(self):
        operations = {
            'prepare_and_inspect': 'prepare_and_reserve',
            'takeover': 'reserve_takeover',
            'inspect': 'reserve', 'unlock': 'reserve', 'close': 'reserve',
            'backup': 'reserve', 'restore': 'reserve',
            'update_fl23': 'reserve_update', 'update_ftp': 'reserve_ftp_update',
            'update_exposure': 'reserve_exposure_update',
            'recover_custom_sound': 'reserve_custom_sound_recovery',
            'environment': 'check_environment', 'restart_preparation': 'restart_preparation',
        }
        for command, method in operations.items():
            with self.subTest(command=command), tempfile.TemporaryDirectory() as folder:
                workers = []
                class PendingThread:
                    def __init__(self, target, args=(), **kwargs):
                        self.active = False
                        workers.append(self)
                    def start(self): self.active = True
                    def is_alive(self): return self.active
                    def join(self, timeout=None): self.active = False
                controller = DesktopController(None, mode='physical', physical_state_dir=folder)
                output = io.StringIO()
                requests = [dict(command='refresh_audio_slots', request_id='slots'),
                            dict(command=command, request_id='next')]
                with patch.object(physical_bridge, 'DesktopController', return_value=controller), \
                     patch.object(physical_bridge, 'Thread', PendingThread), \
                     patch.object(controller, method) as reserve, \
                     patch.object(controller.service, 'close_session'), \
                     patch('a6700_unlock.usb.backend.close_capture_session'), \
                     patch('sys.argv', ['test', '--state-dir', folder]), \
                     patch('sys.stdin', io.StringIO(''.join(json.dumps(x) + '\n' for x in requests))), \
                     patch('sys.stdout', output):
                    physical_bridge.main()
                reserve.assert_not_called()
                self.assertEqual(len(workers), 1)
                rows = [json.loads(line) for line in output.getvalue().splitlines()]
                self.assertTrue(any(x['type'] == 'error' and x.get('request_id') == 'next' for x in rows))

    def test_device_gate_releases_only_after_audio_worker_finishes_and_keeps_control_paths(self):
        workers = []
        class PendingThread:
            def __init__(self, target, args=(), **kwargs):
                self.target, self.active = target.__name__, False
                workers.append(self)
            def start(self): self.active = True
            def is_alive(self): return self.active
            def join(self, timeout=None): self.active = False
        def requests():
            for command, identifier in (('refresh_audio_slots', 'slots'),
                                        ('check_app_update', 'network'),
                                        ('cancel', 'cancel'), ('unlock', 'blocked')):
                yield json.dumps(dict(command=command, request_id=identifier)) + '\n'
            workers[0].active = False
            yield '{"command":"unlock","request_id":"accepted"}\n'
            yield '{"command":"refresh_audio_slots","request_id":"reverse-blocked"}\n'
        with tempfile.TemporaryDirectory() as folder:
            controller = DesktopController(None, mode='physical', physical_state_dir=folder)
            output = io.StringIO()
            with patch.object(physical_bridge, 'DesktopController', return_value=controller), \
                 patch.object(physical_bridge, 'Thread', PendingThread), \
                 patch.object(controller, 'reserve') as reserve, \
                 patch.object(controller.service, 'close_session'), \
                 patch('a6700_unlock.usb.backend.close_capture_session'), \
                 patch('sys.argv', ['test', '--state-dir', folder]), \
                 patch('sys.stdin', requests()), patch('sys.stdout', output):
                physical_bridge.main()
            self.assertEqual(reserve.call_count, 1)
            self.assertEqual([worker.target for worker in workers], ['run_audio_slots', 'run_app_update', 'run'])
            rows = [json.loads(line) for line in output.getvalue().splitlines()]
            self.assertEqual({row.get('request_id') for row in rows if row['type'] == 'error'},
                             {'blocked', 'reverse-blocked'})
            self.assertTrue(any(row['type'] == 'state' and row.get('request_id') == 'cancel' for row in rows))

    def test_eof_drains_operation_before_releasing_camera_session(self):
        active = []
        order = []
        class PendingThread:
            def __init__(self, target, args=(), **kwargs):
                self.active = False
                active.append(self)
            def start(self): self.active = True
            def is_alive(self): return self.active
            def join(self, timeout=None):
                order.append(('join', timeout))
                # A device transaction may outlive any arbitrary grace period.
                if timeout is None: self.active = False
        with tempfile.TemporaryDirectory() as folder:
            controller = DesktopController(None, mode='physical', physical_state_dir=folder)
            def release():
                self.assertFalse(any(t.active for t in active))
                order.append(('session-closed', None))
            def capture():
                self.assertFalse(any(t.active for t in active))
                self.assertTrue(controller.cancel.is_set())
                self.assertIn(('session-closed', None), order)
                order.append(('capture-closed', None))
            with patch.object(physical_bridge, 'DesktopController', return_value=controller), \
                 patch.object(physical_bridge, 'Thread', PendingThread), \
                 patch.object(controller, 'reserve'), \
                 patch.object(controller.service, 'close_session', side_effect=release), \
                 patch('a6700_unlock.usb.backend.close_capture_session', side_effect=capture), \
                 patch('sys.argv', ['test', '--state-dir', folder]), \
                 patch('sys.stdin', io.StringIO('{"command":"unlock"}\n')), \
                 patch('sys.stdout', io.StringIO()):
                physical_bridge.main()
        self.assertEqual(order, [('join', None), ('session-closed', None), ('capture-closed', None)])

    def test_shutdown_waits_for_slot_reader_before_closing_session(self):
        active = []
        class PendingThread:
            def __init__(self, target, args=(), **kwargs):
                self.active = False
                active.append(self)
            def start(self): self.active = True
            def is_alive(self): return self.active
            def join(self, timeout=None):
                self.assert_timeout = timeout
                if timeout is None: self.active = False
        with tempfile.TemporaryDirectory() as folder:
            controller = DesktopController(None, mode='physical', physical_state_dir=folder)
            def release(): self.assertFalse(any(t.active for t in active))
            with patch.object(physical_bridge, 'DesktopController', return_value=controller), \
                 patch.object(physical_bridge, 'Thread', PendingThread), \
                 patch.object(controller.service, 'close_session', side_effect=release), \
                 patch('a6700_unlock.usb.backend.close_capture_session'), \
                 patch('sys.argv', ['test', '--state-dir', folder]), \
                 patch('sys.stdin', io.StringIO('{"command":"refresh_audio_slots"}\n{"command":"shutdown"}\n')), \
                 patch('sys.stdout', io.StringIO()):
                physical_bridge.main()
        self.assertTrue(active)
        self.assertFalse(any(t.active for t in active))

    def test_closed_ui_pipe_does_not_interrupt_worker_cleanup(self):
        class ClosedOutput:
            def write(self, value): raise BrokenPipeError('synthetic closed GUI')
            def flush(self): pass
        with tempfile.TemporaryDirectory() as folder:
            controller = DesktopController(None, mode='physical', physical_state_dir=folder)
            with patch.object(physical_bridge, 'DesktopController', return_value=controller), \
                 patch.object(controller.service, 'close_session') as close, \
                 patch('a6700_unlock.usb.backend.close_capture_session') as capture, \
                 patch('sys.argv', ['test', '--state-dir', folder]), \
                 patch('sys.stdin', io.StringIO('')), patch('sys.stdout', ClosedOutput()):
                physical_bridge.main()
            close.assert_called_once_with()
            capture.assert_called_once_with()

    def test_unhandled_write_failure_is_explicitly_unknown_in_ui(self):
        class ImmediateThread:
            def __init__(self, target, args=(), **kwargs): self.target, self.args = target, args
            def start(self): self.target(*self.args)
            def is_alive(self): return False
            def join(self, timeout=None): pass
        with tempfile.TemporaryDirectory() as folder:
            controller = DesktopController(None, mode='physical', physical_state_dir=folder)
            controller.action = 'unlock'
            output = io.StringIO()
            with patch.object(physical_bridge, 'DesktopController', return_value=controller), \
                 patch.object(physical_bridge, 'Thread', ImmediateThread), \
                 patch.object(controller, 'reserve'), \
                 patch.object(controller, 'run_reserved', side_effect=RuntimeError('synthetic worker failure')), \
                 patch.object(physical_bridge.failure_feedback, 'auto_failure_enabled', return_value=False), \
                 patch('sys.argv', ['test', '--state-dir', folder]), \
                 patch('sys.stdin', io.StringIO('{"command":"unlock","request_id":"write"}\n')), \
                 patch('sys.stdout', output):
                physical_bridge.main()
            rows = [json.loads(line) for line in output.getvalue().splitlines()]
            terminal = next(x['state'] for x in rows if x['type'] == 'state' and x.get('request_id') == 'write' and x['state']['result'])
            self.assertFalse(terminal['busy'])
            self.assertTrue(terminal['result']['write_status_unknown'])
            self.assertIn('待核实', terminal['result']['title'])
            self.assertIn('不要重复写入', terminal['result']['detail'])
