import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from a6700_unlock.reinstallation import plan_reinstallation
from a6700_unlock.desktop.physical import PhysicalService


def rows(flags=7, revision=7):
    result = [dict(id='sound', name='电子快门声音', state='enabled')]
    for bit, identifier in ((1, 'fl23'), (2, 'creative_look_names'), (4, 'custom_shutter_sound')):
        result.append(dict(id=identifier, name=identifier,
                           state='enabled' if flags & bit else 'disabled',
                           observed_carrier_revision=revision if flags & bit else None,
                           reinstall_required=bool(flags & bit and revision < 12)))
    return result


class ReinstallationTests(unittest.TestCase):
    def test_every_registered_history_and_latest_combination(self):
        manifest = json.loads((Path(__file__).parents[1] / 'src/a6700_unlock/data/fl23/manifest.json').read_text())
        cases = list(manifest['legacy_carriers'].values())
        cases += [dict(flags=flags, revision=revision) for revision in (8, 9, 10, 11, 12) for flags in range(1, 8)]
        for case in cases:
            observed = rows(case['flags'], case['revision'])
            for feature in observed[1:]:
                with self.subTest(case=case, feature=feature['id']):
                    plan = plan_reinstallation(observed, [feature['id']])
                    if not any(row.get('reinstall_required') for row in observed):
                        self.assertIsNone(plan)
                        continue
                    enabled = sorted(row['id'] for row in observed if row['state'] == 'enabled')
                    self.assertEqual(plan['close_features'], enabled)
                    self.assertEqual(plan['install_features'], sorted(set(enabled) | {feature['id']}))
                    self.assertEqual(plan['clears_audio'], bool(case['flags'] & 4))

    def test_new_install_and_known_partial_and_changed_scope(self):
        observed = rows(0, 12)
        observed[0]['state'] = 'disabled'
        self.assertIsNone(plan_reinstallation(observed, ['fl23', 'custom_shutter_sound']))
        observed = rows(7, 12)
        observed[1].update(state='partial', reinstallable=True, reinstall_required=True)
        plan = plan_reinstallation(observed, ['fl23'])
        self.assertTrue(plan['clears_audio'])
        observed[1]['reinstallable'] = False
        with self.assertRaises(ValueError):
            plan_reinstallation(observed, ['fl23'])
        changed = rows(5, 7)
        self.assertNotEqual(plan['confirmation'], plan_reinstallation(changed, ['fl23'])['confirmation'])

    def test_failed_close_prevents_install_and_stale_confirmation_prevents_writes(self):
        observed = rows()
        plan = plan_reinstallation(observed, ['fl23'])
        service = object.__new__(PhysicalService)
        service.profile = SimpleNamespace()
        ordinary = dict(status='inspected', plan=dict(features=observed[:1]))
        package = dict(status='inspected', plan=dict(features=observed[1:]))
        with tempfile.TemporaryDirectory() as directory,                 patch('a6700_unlock.operations._execute_session', return_value=ordinary),                 patch('a6700_unlock.fl23_package.perform', return_value=package),                 patch.object(service, '_perform_combined') as perform:
            preparation = dict(status='required', ready=False, settings_write_attempted=True)
            perform.return_value = dict(status='close-preparation-required', verified=False,
                write_attempted=False, settings_write_attempted=True, close_preparation=preparation, error='close failed')
            result = service._perform_reinstallation(None, directory, lambda _: None, ['fl23'], plan['confirmation'])
            self.assertFalse(result['verified'])
            self.assertTrue(result['settings_write_attempted'])
            self.assertEqual(result['close_preparation'], preparation)
            self.assertEqual(perform.call_count, 1)
            self.assertEqual(perform.call_args.args[1], 'close')
            perform.reset_mock()
            result = service._perform_reinstallation(None, directory, lambda _: None, ['fl23'], '0' * 64)
            perform.assert_not_called()
            self.assertFalse(result['write_attempted'])

    def test_close_then_install_and_failure_result(self):
        observed = rows()
        plan = plan_reinstallation(observed, ['fl23'])
        service = object.__new__(PhysicalService)
        service.profile = SimpleNamespace()
        with tempfile.TemporaryDirectory() as directory,                 patch('a6700_unlock.operations._execute_session', return_value=dict(status='inspected', plan=dict(features=observed[:1]))),                 patch('a6700_unlock.fl23_package.perform', return_value=dict(status='inspected', plan=dict(features=observed[1:]))),                 patch.object(service, '_perform_combined') as perform:
            closed = dict(status='completed', verified=True, write_attempted=True)
            installed = dict(status='completed', verified=True, write_attempted=True, final_features=rows(7, 12))
            perform.side_effect = [closed, installed]
            result = service._perform_reinstallation(None, directory, lambda _: None, ['fl23'], plan['confirmation'])
            self.assertTrue(result['verified'])
            self.assertEqual([call.args[1] for call in perform.call_args_list], ['close', 'unlock'])
            self.assertEqual(result['final_features'], installed['final_features'])

    def test_snapshot_exposes_reinstallation_error_for_non_reinstallable_partial(self):
        from a6700_unlock.desktop.controller import DesktopController
        with tempfile.TemporaryDirectory() as directory:
            controller = DesktopController(directory)
            controller.reset('enabled')
            controller.check_environment()
            controller.acknowledge_notice(True)
            controller.begin_preparation()
            controller.confirm_preparation(True)
            controller.operate('inspect')
            controller.features.extend([
                dict(id='fl23', name='FL2／FL3 创意外观', state='partial', available=True,
                     reinstallable=False, reinstall_required=False, update_available=False),
                dict(id='creative_look_names', name='创意外观中文名称', state='enabled', available=True,
                     observed_carrier_revision=11, reinstall_required=True, update_available=True),
            ])
            controller.selected_features = {'creative_look_names'}
            snap = controller.snapshot()
            self.assertIsNone(snap['reinstallation'])
            self.assertIsInstance(snap['reinstallation_error'], str)
            self.assertIn('共享功能包处于部分安装', snap['reinstallation_error'])

    def test_physical_perform_passes_requested_features_to_reinstallation(self):
        from a6700_unlock.desktop.physical import PhysicalService
        with tempfile.TemporaryDirectory() as directory:
            service = PhysicalService(state_dir=directory)
            service.fl23_available = True
            service.names_available = True
            service.custom_sound_available = True
            service._session_backend = SimpleNamespace(progress=lambda _: None)
            service.connected = True
            seen = {}
            def fake_reinstall(backend, target_dir, progress, features, confirmation):
                seen['features'] = list(features)
                seen['confirmation'] = confirmation
                return dict(action='unlock', status='completed', verified=True,
                            write_attempted=False, run_directory=directory, final_features=[])
            with patch.object(service, '_perform_reinstallation', side_effect=fake_reinstall), \
                 patch.object(service, 'close_session'):
                result = service.perform('unlock', features=['custom_shutter_sound'],
                                         reinstall_confirmation='a' * 64)
            self.assertEqual(result['status'], 'completed')
            # Must receive the original selected feature list (not expanded with 'sound')
            # so plan_reinstallation confirmation matches controller.snapshot() identically.
            self.assertEqual(seen['features'], ['custom_shutter_sound'])
            self.assertEqual(seen['confirmation'], 'a' * 64)
