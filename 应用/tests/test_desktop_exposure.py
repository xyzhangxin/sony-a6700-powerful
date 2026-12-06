"""Exposure-only desktop update and close rules over synthetic device data."""
import json
import io
import tempfile
import unittest
from unittest.mock import patch

from a6700_unlock.desktop.controller import DesktopController
from a6700_unlock.desktop.protocol import capabilities, decode_request
from a6700_unlock.desktop import bridge


class DesktopExposureTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.controller = DesktopController(self.folder.name)

    def inspect(self, scenario='exposure-legacy'):
        controller = self.controller
        controller.reset(scenario)
        controller.check_environment()
        controller.acknowledge_notice(True)
        controller.begin_preparation()
        controller.confirm_preparation(True)
        return controller.operate('inspect')

    def refresh(self):
        self.controller.restart_preparation()
        self.controller.confirm_preparation(True)
        return self.controller.operate('inspect')

    def test_fixed_command_is_advertised_and_cannot_name_other_features(self):
        request = dict(command='update_exposure', request_id='exposure-only')
        self.assertEqual(decode_request(json.dumps(request)), request)
        for mode in ('physical', 'simulation'):
            self.assertIn('update_exposure', capabilities(mode)['commands'])
        for extra in ({'feature_id': 'ftp'}, {'features': ['exposure', 'ftp']},
                      {'reinstall_confirmation': 'a' * 64}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                decode_request(json.dumps(dict(request, **extra)))
        with self.assertRaises(ValueError):
            decode_request('{"command":"update_fl23","feature_id":"exposure"}')

    def test_registered_old_revision_updates_only_exposure_and_invalidates_inspection(self):
        state = self.inspect()
        row = next(row for row in state['features'] if row['id'] == 'exposure')
        self.assertEqual((row['state'], row['installed_revision'], row['target_revision']), ('enabled', 1, 2))
        self.assertTrue(row['update_available'])
        self.controller.select_features('all')
        before = list(self.controller.service.backend.sectors)
        self.controller.reserve_exposure_update()
        self.assertEqual(self.controller.selected_features, {'exposure'})
        self.assertEqual(self.controller.action, 'update_exposure')
        self.assertTrue(self.controller.busy)
        with self.assertRaises(ValueError): self.controller.reserve_exposure_update()
        result = self.controller.run_reserved()
        report = self.controller.last_report
        self.assertEqual(report['status'], 'completed')
        self.assertEqual(report['plan']['selected_features'], ['exposure'])
        self.assertEqual(report['plan']['requested_action'], 'update')
        self.assertEqual(report['plan']['changed_bytes'], 2)
        after = self.controller.service.backend.sectors
        self.assertEqual([(i, at) for i, (left, right) in enumerate(zip(before, after))
                          for at, (a, b) in enumerate(zip(left, right)) if a != b], [(1, 30), (1, 31)])
        self.assertFalse(result['compatible'])
        self.assertFalse(result['busy'])
        self.assertEqual(result['phase'], 'result')
        self.assertIn('灵活曝光更新完成', result['result']['title'])
        self.assertNotIn('reinstallation', report)
        with self.assertRaises(ValueError): self.controller.reserve_exposure_update()
        current = self.refresh()
        self.assertFalse(next(row for row in current['features'] if row['id'] == 'exposure')['update_available'])
        with self.assertRaises(ValueError): self.controller.reserve_exposure_update()

    def test_cancel_before_update_does_not_write_or_reinstall(self):
        self.inspect()
        self.controller.reserve_exposure_update()
        before = list(self.controller.service.backend.sectors)
        self.controller.cancel_operation()
        result = self.controller.run_reserved()
        self.assertEqual(result['result']['status'], 'cancelled')
        self.assertFalse(result['busy'])
        self.assertEqual(self.controller.service.backend.writes, 0)
        self.assertEqual(self.controller.service.backend.sectors, before)

    def test_fresh_preflight_never_unlocks_a_base_removed_after_inspection(self):
        self.inspect()
        self.controller.reserve_exposure_update()
        backend = self.controller.service.backend
        block = bytearray(backend.sectors[0]); block[30] = 0; backend.sectors[0] = bytes(block)
        before = list(backend.sectors)
        result = self.controller.run_reserved()
        self.assertEqual(result['result']['status'], 'blocked')
        self.assertEqual(backend.writes, 0)
        self.assertEqual(backend.sectors, before)

    def test_known_partial_delta_completes_and_unknown_delta_cannot_reserve(self):
        self.inspect()
        backend = self.controller.service.backend
        block = bytearray(backend.sectors[1]); block[30] = 1; backend.sectors[1] = bytes(block)
        state = self.refresh()
        row = next(row for row in state['features'] if row['id'] == 'exposure')
        self.assertEqual(row['update_state'], 'incomplete')
        self.controller.reserve_exposure_update()
        self.controller.run_reserved()
        self.assertEqual(self.controller.last_report['plan']['changed_bytes'], 1)
        block = bytearray(backend.sectors[1]); block[30] = 0x7f; backend.sectors[1] = bytes(block)
        self.refresh()
        with self.assertRaises(ValueError): self.controller.reserve_exposure_update()

    def test_service_update_rejects_other_or_expanded_feature_scope(self):
        self.inspect()
        for selected in (None, ['ftp'], ['exposure', 'ftp'], []):
            with self.subTest(selected=selected), self.assertRaises(ValueError):
                self.controller.service.perform('update', features=selected)
        self.assertEqual(self.controller.service.backend.writes, 0)

    def test_json_worker_routes_update_without_fl23_confirmation(self):
        self.inspect()
        output = io.StringIO()
        class ImmediateThread:
            def __init__(self, target, args=(), **kwargs): self.target, self.args = target, args
            def start(self): self.target(*self.args)
            def join(self, timeout=None): pass
        with patch.object(bridge, 'DesktopController', return_value=self.controller), \
             patch.object(bridge, 'Thread', ImmediateThread), \
             patch.object(self.controller.cancel, 'wait', return_value=False), \
             patch('sys.stdin', io.StringIO('{"command":"update_exposure","request_id":"exact-update"}\n')), \
             patch('sys.stdout', output):
            bridge.main()
        events = [json.loads(line) for line in output.getvalue().splitlines()]
        final = next(event['state'] for event in events if event['type'] == 'state'
                     and event.get('request_id') == 'exact-update' and event['state'].get('result'))
        self.assertEqual(final['action'], 'update_exposure')
        self.assertEqual(final['result']['status'], 'completed')
        self.assertEqual(self.controller.last_report['plan']['selected_features'], ['exposure'])
        self.assertFalse(final['device_access'])

    def test_main_unlock_button_with_only_exposure_selected_routes_to_update_exposure(self):
        self.inspect()
        self.controller.select_features('none', action='unlock')
        self.controller.set_feature_selection('exposure', True, action='unlock')
        before = list(self.controller.service.backend.sectors)
        self.controller.reserve('unlock')
        self.assertEqual(self.controller.action, 'update_exposure')
        result = self.controller.run_reserved()
        report = self.controller.last_report
        self.assertEqual(report['status'], 'completed')
        self.assertEqual(report['plan']['selected_features'], ['exposure'])
        self.assertEqual(report['plan']['requested_action'], 'update')
        self.assertEqual(report['plan']['changed_bytes'], 2)
        self.assertIn('灵活曝光更新完成', result['result']['title'])
        after = self.controller.service.backend.sectors
        self.assertEqual([(i, at) for i, (left, right) in enumerate(zip(before, after))
                          for at, (a, b) in enumerate(zip(left, right)) if a != b], [(1, 30), (1, 31)])

    def test_main_unlock_button_updates_exposure_together_with_disabled_feature(self):
        self.inspect()
        backend = self.controller.service.backend
        # Clear shutter bit so shutter is disabled while exposure is rev 1.
        block = bytearray(backend.sectors[0]); block[20] = 0; backend.sectors[0] = bytes(block)
        self.refresh()
        self.controller.select_features('none', action='unlock')
        self.controller.set_feature_selection('exposure', True, action='unlock')
        self.controller.set_feature_selection('shutter', True, action='unlock')
        self.controller.reserve('unlock')
        self.assertEqual(self.controller.action, 'unlock')
        result = self.controller.run_reserved()
        self.assertEqual(result['result']['status'], 'completed')
        final = {row['id']: row for row in self.controller.last_report['final_features']}
        self.assertEqual(final['exposure']['installed_revision'], 2)
        self.assertFalse(final['exposure']['update_available'])
        self.assertEqual(final['shutter']['state'], 'enabled')

    def test_main_unlock_button_handles_pure_update_title_and_simulation_reinstall(self):
        self.inspect('enabled')
        ftp = next(row for row in self.controller.features if row['id'] == 'ftp')
        ftp.update(update_available=True, installed_revision=1, target_revision=3)
        self.controller.select_features('none', action='unlock')
        self.controller.set_feature_selection('ftp', True, action='unlock')
        # Re-open one FTP byte so simulation executes an actual write instead of no-op.
        backend = self.controller.service.backend
        block = bytearray(backend.sectors[0]); block[10] = 0; backend.sectors[0] = bytes(block)
        self.controller.reserve('unlock')
        self.assertEqual(self.controller.action, 'unlock')
        result = self.controller.run_reserved()
        self.assertEqual(result['result']['status'], 'completed')
        self.assertEqual(result['result']['title'], '模拟功能更新完成')

        # SimulationService.perform accepts reinstall_confirmation cleanly without TypeError.
        self.refresh()
        sound = next(row for row in self.controller.features if row['id'] == 'sound')
        sound['state'] = 'partial'
        self.controller.select_features('none', action='unlock')
        self.controller.set_feature_selection('sound', True, action='unlock')
        snap = self.controller.snapshot()
        self.assertIsNotNone(snap['reinstallation'])
        self.assertIsNone(snap['reinstallation_error'])
        self.controller.reserve('unlock', reinstall_confirmation=snap['reinstallation']['confirmation'])
        reinstalled = self.controller.run_reserved()
        self.assertEqual(reinstalled['result']['status'], 'completed')
        self.assertTrue(reinstalled['result']['reinstalled'])

    def test_exposure_close_requires_custom_keys_to_be_released(self):
        for released, reason in ((False, 'exposure_keys_bound'), (None, 'exposure_keys_unknown')):
            with self.subTest(released=released):
                self.inspect('enabled')
                self.controller.select_features('none')
                self.controller.set_feature_selection('exposure', True)
                backend = self.controller.service.backend
                backend.close_settings['exposure']['custom_keys_released'] = released
                before = list(backend.sectors)
                result = self.controller.operate('close')
                self.assertEqual(result['result']['status'], 'close-preparation-required')
                check = next(check for check in result['result']['close_preparation']['checks'] if check['id'] == 'exposure')
                self.assertEqual(check['reason_code'], reason)
                self.assertEqual(backend.writes, 0)
                self.assertEqual(backend.close_setting_writes, [])
                self.assertEqual(backend.sectors, before)
                backend.close_settings['exposure']['custom_keys_released'] = True
                self.refresh()
                self.controller.select_features('none')
                self.controller.set_feature_selection('exposure', True)
                self.assertEqual(self.controller.operate('close')['result']['status'], 'completed')


if __name__ == '__main__': unittest.main()
