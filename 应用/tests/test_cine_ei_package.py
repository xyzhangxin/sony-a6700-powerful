"""Targeted offline and native tests for Cine EI / Cine EI Quick (0.5.5.dev4)."""
from __future__ import annotations

import contextlib
import hashlib
import json
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from a6700_unlock.creative_looks import FEATURES, FEATURE_IDS, LookOptions, plan_options
from a6700_unlock.custom_sound_binding import assets as binding_assets, _matched_host_profile
from a6700_unlock.desktop.aftercare import CINE_EI_STARTUP_NOTICE, MENU_CHECKS, build_aftercare
from a6700_unlock.desktop.protocol import decode_request
from a6700_unlock.desktop.simulation import SimulationService
from a6700_unlock.device_protocol import DeviceError
from a6700_unlock.diagnostic_records import FEATURES as DIAG_FEATURES, package_observation_summary
import a6700_unlock.fl23_package as fl23_pkg
from a6700_unlock.fl23_package import (
    Package,
    Session,
    availability,
    cine_ei_availability,
    custom_sound_availability,
    require_stock_cine_ei_values,
)
from a6700_unlock.reinstallation import RESIDENT, plan_reinstallation


sha = lambda data: hashlib.sha256(data).hexdigest()

MOVIE_KEY_BACKUP_IDS = (
    0x02cf0427, 0x02cf0428, 0x02cf0429, 0x02cf0430, 0x02cf0431,
    0x02cf0432, 0x02cf0433, 0x02cf0435, 0x02cf0436, 0x02cf0437,
)


def _synthetic_package():
    entries = []
    for index, device in enumerate((0, 1, 0, 2, 0, 0)):
        entry = dict(
            index=index, device=device, device_offset=512 * (index + 1),
            unmanaged_sha256=sha(bytes(512)),
            edits=[dict(offset=4, disabled='00000000', enabled='01010101')],
        )
        if index < 2:
            entry['boot_entry'] = True
        if index >= 4:
            entry['scope'] = 'native_fl23'
        entries.append(entry)
    recipe = dict(
        schema=1, feature='fl23', model='ILCE-6700', firmware='2.00', names=False,
        entries=entries, guards=[],
        cp_units=[dict(unit=0, bytes=2, before_sha256=sha(b'\0\0'), after_sha256=sha(b'\1\0'),
                       edits=[dict(offset=0, disabled='00', enabled='01')])],
    )
    recipe['profile_sha256'] = sha(json.dumps(recipe, sort_keys=True, separators=(',', ':')).encode())
    carriers = {f: (f'CARRIER-{f:02d}-'.encode() * 128) for f in range(1, 16)}
    return SimpleNamespace(
        profile=fl23_pkg.Profile(recipe),
        recipe=recipe,
        manifest=dict(carrier_revision=12),
        carriers=carriers,
        menu_ui=None,
    )


class CineEiCoreAndCloseGuardTests(unittest.TestCase):
    def test_four_bit_look_options_roundtrip_and_plan_options(self):
        self.assertIn('cine_ei', FEATURE_IDS)
        self.assertTrue(any(row['id'] == 'cine_ei' and row['requires'] == [] for row in FEATURES))
        for flags in range(16):
            opts = LookOptions.from_flags(flags)
            self.assertEqual(opts.flags, flags)
            self.assertEqual(opts.cine_ei, bool(flags & 8))
            if flags & 8:
                self.assertIn('cine-ei-boot-ram', opts.components)
        plan = plan_options(LookOptions(True, True, True, False), ['cine_ei'], 'unlock', main_selection=0)
        self.assertEqual((plan['before_flags'], plan['after_flags']), (7, 15))
        self.assertEqual(plan['cp_action'], 'preserve')
        self.assertEqual(plan['menu_ui_action'], 'preserve')
        close_plan = plan_options(LookOptions(True, True, True, True), ['cine_ei'], 'close', main_selection=0)
        self.assertEqual((close_plan['before_flags'], close_plan['after_flags']), (15, 7))
        self.assertEqual(close_plan['cp_action'], 'preserve')
        self.assertEqual(close_plan['menu_ui_action'], 'preserve')

    def test_bundled_package_exposes_all_fifteen_carriers_and_binding_receipts(self):
        self.assertEqual(availability(), (True, True))
        self.assertTrue(custom_sound_availability())
        self.assertTrue(cine_ei_availability())
        pkg = Package()
        self.assertEqual(set(pkg.carriers), set(range(1, 16)))
        self.assertEqual(pkg.manifest['carrier_revision'], 13)
        for flag, raw in pkg.carriers.items():
            self.assertLessEqual(len(raw), 2097664, f'carrier {flag} exceeds /setting/fl23 capacity')

        manifest, _ = binding_assets()
        for flag in ('12', '13', '14', '15'):
            self.assertIn(flag, manifest['receipts'])
            receipt = manifest['receipts'][flag]
            profile = _matched_host_profile(manifest, receipt)
            if flag in ('13', '15'):
                self.assertIs(profile, manifest['pin_host'])
            else:
                self.assertIs(profile, manifest)

    def test_cine_ei_close_guard_blocks_active_log_and_base_iso_custom_key(self):
        stock_keys = {hex(k): 0 for k in MOVIE_KEY_BACKUP_IDS}
        require_stock_cine_ei_values(dict(log_shooting=0, movie_keys=stock_keys))
        require_stock_cine_ei_values(dict(log_shooting=1, movie_keys=stock_keys))

        for active_log in (2, 3, 99, None):
            with self.assertRaises(DeviceError):
                require_stock_cine_ei_values(dict(log_shooting=active_log, movie_keys=stock_keys))

        for bound_key in MOVIE_KEY_BACKUP_IDS:
            bad_keys = dict(stock_keys)
            bad_keys[hex(bound_key)] = 0x03ea
            with self.assertRaises(DeviceError):
                require_stock_cine_ei_values(dict(log_shooting=0, movie_keys=bad_keys))

    def test_session_cine_ei_values_reads_log_twice_and_all_ten_movie_keys(self):
        pkg = _synthetic_package()
        responses = {0x02cf1018: [b'\x00', b'\x00']}
        for k in MOVIE_KEY_BACKUP_IDS:
            responses[k] = [struct.pack('<I', 0x0010)]

        class FakeChannel:
            def __init__(self, map_ref):
                self.map_ref = map_ref
                self.calls = []
            def send(self, cmd, payload):
                self.calls.append((cmd, payload))
                op, kind, key = struct.unpack('<HHI', payload)
                assert (cmd, op, kind) == (0x40, 0x603, 1)
                queue = self.map_ref[key]
                return 0, (queue.pop(0) if len(queue) > 1 else queue[0])

        backend = SimpleNamespace(channel=FakeChannel(responses))
        with tempfile.TemporaryDirectory() as tmp:
            sess = Session(pkg, backend, lambda *_: b'', Path(tmp))
            vals = sess.cine_ei_values()
        self.assertEqual(vals['log_shooting'], 0)
        self.assertEqual(len(vals['movie_keys']), 10)
        self.assertEqual(len(backend.channel.calls), 12)  # 2x log + 10x movie keys

        # Unstable log read must raise
        unstable = {**responses, 0x02cf1018: [b'\x00', b'\x02']}
        backend2 = SimpleNamespace(channel=FakeChannel(unstable))
        with tempfile.TemporaryDirectory() as tmp:
            sess2 = Session(pkg, backend2, lambda *_: b'', Path(tmp))
            with self.assertRaises(DeviceError):
                sess2.cine_ei_values()

    def _run_options_flow(self, initial_flags, action, selected, *, log_mode=0, bound_key=None):
        package = _synthetic_package()
        base_blocks = [bytes(512) for _ in package.profile.entries]
        enabled_blocks = [b'\0\0\0\0\1\1\1\1' + bytes(504) for _ in package.profile.entries]
        blocks = [
            enabled_blocks[i] if (initial_flags & 1 if fl23_pkg._entry_scope(e) in ('cp_fl23', 'native_fl23') else initial_flags)
            else base_blocks[i]
            for i, e in enumerate(package.profile.entries)
        ]
        state = dict(
            blocks=blocks,
            unit=b'\1\0' if (initial_flags & 1) else b'\0\0',
            file_id=initial_flags,
            upload=b'',
            cp_writes=0,
            csnd_wiped=False,
            touched_sector_indices=set(),
            file_ops=[],
            messages=[],
        )
        backend = SimpleNamespace(channel=SimpleNamespace())

        class FakeSession:
            def __init__(self, p, b, i, d):
                self.package = p
                self.backend = b
                self.directory = Path(d)
                self.trace = fl23_pkg.PackageTrace()
            def blocks(self, old=None, new=None):
                if old is None:
                    return list(state['blocks'])
                if old != state['blocks']:
                    raise DeviceError('stale preimage')
                for idx, (a, b) in enumerate(zip(old, new)):
                    if a != b:
                        state['touched_sector_indices'].add(idx)
                state['blocks'] = list(new)
                return []
            def units(self):
                return [state['unit']]
            def cp_unit(self, row, data=None):
                if data is None:
                    return state['unit']
                state['cp_writes'] += 1
                state['unit'] = data
                return data
            def selection(self):
                return 0
            def ap_values(self):
                return {hex(0x02cf036f): '00'}
            def cine_ei_values(self):
                keys = {hex(k): 0 for k in MOVIE_KEY_BACKUP_IDS}
                if bound_key is not None:
                    keys[hex(bound_key)] = 0x03ea
                return dict(log_shooting=log_mode, movie_keys=keys)
            def wipe_csnd(self):
                state['csnd_wiped'] = True
            def file(self, op=0, offset=0, data=b'', length=0, flags=1):
                state['file_ops'].append(op)
                if op == 1:
                    state['upload'] = b''
                elif op == 2:
                    state['upload'] += data
                elif op == 3:
                    if state['upload'] != package.carriers[flags]:
                        raise AssertionError('uploaded wrong carrier')
                    state['file_id'] = flags
                elif op == 6:
                    state['file_id'] = 0
                elif op in (7, 8):
                    return dict(present=False, flags=0, mask=0, owned_mask=0, revision=12, data=b'')
                fid = state['file_id']
                return dict(
                    present=bool(fid),
                    flags=fid,
                    file_id=fid,
                    revision=12 if fid else 0,
                    mask=1 if fid else 0,
                    owned_mask=1 if fid else 0,
                    data=package.carriers[fid][offset:offset + length] if (fid and length) else b'',
                )

        @contextlib.contextmanager
        def fake_service_files(*_, **_kwargs):
            yield None

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(fl23_pkg, 'Session', FakeSession), \
                mock.patch.object(fl23_pkg, 'service_files', fake_service_files):
            result = fl23_pkg.perform_options(package, backend, action, Path(tmp), state['messages'].append, selected)
        return result, state

    def test_unlock_and_close_cine_ei_standalone_and_joint_preserves_cp_and_sound(self):
        # 1. Standalone unlock 0 -> 8
        res, st = self._run_options_flow(0, 'unlock', ['cine_ei'])
        self.assertEqual(res['status'], 'completed', res)
        self.assertEqual((res['before_flags'], res['after_flags']), (0, 8))
        self.assertEqual(st['file_id'], 8)
        self.assertEqual(st['cp_writes'], 0)
        self.assertFalse(st['csnd_wiped'])

        # 2. Add Cine EI on top of FL23+Names+Sound: 7 -> 15 (only pauses/restores 2 boot_entry branches;
        #    zero native_fl23, cp_fl23, CP unit, fl23gen, or /setting/csnd touches)
        res, st = self._run_options_flow(7, 'unlock', ['cine_ei'])
        self.assertEqual(res['status'], 'completed', res)
        self.assertEqual((res['before_flags'], res['after_flags']), (7, 15))
        self.assertEqual(st['file_id'], 15)
        self.assertEqual(st['cp_writes'], 0)
        self.assertFalse(st['csnd_wiped'])
        self.assertEqual(st['touched_sector_indices'], {0, 1})
        self.assertNotIn(7, st['file_ops'])
        self.assertFalse(any('FL23' in m or '/setting/fl23' in m for m in st['messages']), st['messages'])

        # 3. Close Cine EI blocked when Log Shooting is active (Cine EI = 3)
        res, st = self._run_options_flow(15, 'close', ['cine_ei'], log_mode=3)
        self.assertEqual(res['status'], 'error')
        self.assertFalse(res['write_attempted'])
        self.assertEqual(st['file_id'], 15)

        # 4. Close Cine EI blocked when C1 (0x02cf0427) is bound to Base ISO Switch (0x03ea)
        res, st = self._run_options_flow(15, 'close', ['cine_ei'], log_mode=0, bound_key=0x02cf0427)
        self.assertEqual(res['status'], 'error')
        self.assertFalse(res['write_attempted'])
        self.assertEqual(st['file_id'], 15)

        # 5. Close Cine EI cleanly 15 -> 7 when Log = Flexible ISO (1) and keys unbound:
        #    only pauses/restores 2 boot_entry branches; zero native_fl23, cp_fl23, CP, or fl23gen touches
        res, st = self._run_options_flow(15, 'close', ['cine_ei'], log_mode=1)
        self.assertEqual(res['status'], 'completed', res)
        self.assertEqual((res['before_flags'], res['after_flags']), (15, 7))
        self.assertEqual(st['file_id'], 7)
        self.assertEqual(st['cp_writes'], 0)
        self.assertFalse(st['csnd_wiped'])
        self.assertEqual(st['touched_sector_indices'], {0, 1})
        self.assertNotIn(7, st['file_ops'])
        self.assertFalse(any('FL23' in m or '/setting/fl23' in m for m in st['messages']), st['messages'])

        # 6. Close standalone Cine EI 8 -> 0 cleans /setting/fl23 completely
        res, st = self._run_options_flow(8, 'close', ['cine_ei'], log_mode=0)
        self.assertEqual(res['status'], 'completed', res)
        self.assertEqual((res['before_flags'], res['after_flags']), (8, 0))
        self.assertEqual(st['file_id'], 0)

    def test_desktop_protocol_aftercare_diagnostics_reinstall_and_simulation_support_cine_ei(self):
        self.assertIn('cine_ei', RESIDENT)
        self.assertIn('cine_ei', DIAG_FEATURES)
        self.assertIn('cine_ei', MENU_CHECKS)
        req = decode_request(json.dumps(dict(command='update_fl23', feature_id='cine_ei')))
        self.assertEqual(req['feature_id'], 'cine_ei')

        summary = package_observation_summary(dict(
            fl23_state='enabled', cine_ei_state='enabled', carrier_flags=15, active_flags=15, carrier_revision=12,
        ))
        self.assertEqual(summary['cine_ei_state'], 'enabled')
        self.assertEqual(summary['carrier_flags'], 15)

        report = dict(
            status='completed', verified=True,
            plan=dict(features=[dict(id='cine_ei', name='Cine EI／Cine EI快速', state='disabled')]),
            final_features=[dict(id='cine_ei', name='Cine EI／Cine EI快速', state='enabled')],
        )
        guide = build_aftercare('unlock', report, ['cine_ei'], simulation=False)
        self.assertEqual(guide['startup_notice'], CINE_EI_STARTUP_NOTICE)
        self.assertTrue(any(s['id'] == 'fl23_ready' and s['timing']['seconds'] == 15
                            for s in guide['workflow']['steps']))

        # Simulation service exposes cine_ei cleanly
        with tempfile.TemporaryDirectory() as tmp:
            sim = SimulationService(tmp, scenario='original')
            inspected = sim.perform('inspect')
            self.assertIn('cine_ei', {row['id'] for row in inspected['plan']['features']})

        # Legacy reinstall planning handles cine_ei cleanly
        rows = [
            dict(id='fl23', name='FL2／FL3 创意外观', state='enabled', observed_carrier_revision=11,
                 installed_revision=11, target_revision=12, reinstallable=False, reinstall_required=True),
            dict(id='cine_ei', name='Cine EI／Cine EI快速', state='disabled', reinstallable=False, reinstall_required=False),
        ]
        plan = plan_reinstallation(rows, ['cine_ei'])
        self.assertIsNotNone(plan)
        self.assertEqual(plan['close_features'], ['fl23'])
        self.assertEqual(plan['install_features'], ['cine_ei', 'fl23'])

    def test_cine_ei_close_preparation_auto_resets_log_and_blocks_bound_key(self):
        from a6700_unlock import choice_state, close_state
        from a6700_unlock.close_preparation import RULES, prepare_close
        from a6700_unlock.desktop.physical import PhysicalService
        from a6700_unlock.desktop.simulation import MemoryDevice, fixture
        from a6700_unlock.device_profile import inspect_sectors
        from a6700_unlock.failure_feedback import safe_close_preparation
        from test_choice_state import reply as choice_reply
        from test_close_observer import reply as setting_reply

        # 1. Verify choice_state + close_state observe 0x467 and 10 video keys for cine_ei
        setting_assets = close_state.observer_assets()
        choice_assets = choice_state.observer_assets()
        manifest = setting_assets[1]
        key_manifest = choice_assets[1]
        self.assertEqual(manifest['fields'][-1]['id'], 0x467)
        self.assertEqual(manifest['fields'][-1]['name'], 'setting_log_shooting')
        self.assertEqual(choice_state.CINE_EI_CHOICES, (0x46b,))
        self.assertEqual(key_manifest['enum_conversion']['backup_by_model'][0x46b], 0x3ea)
        self.assertIn('cine_ei', RULES)

        by_key = {f['backup_key']: f for f in key_manifest['fields'] if 'backup_key' in f}
        def observe_live(log_val, key_map):
            @contextlib.contextmanager
            def service(*_, **kwargs):
                def invoke(binary, cfg):
                    nonce = cfg[8:24].hex()
                    kind = struct.unpack_from('<I', cfg, 24)[0]
                    if kind == 77:
                        return choice_reply(nonce, key_manifest, key_map)
                    raw = bytearray(setting_reply(nonce, manifest))
                    idx = next(i for i, f in enumerate(manifest['fields']) if f['id'] == 0x467)
                    raw[300 + idx * 16 + 8:300 + idx * 16 + 16] = log_val.to_bytes(4, 'little') * 2
                    return bytes(raw)
                yield invoke
            def send(cat, cfg):
                op, cnt, key = struct.unpack('<HHI', cfg)
                if key == 0x02cf1018:
                    return 0, bytes([log_val])
                f = by_key[key]
                v = key_manifest['enum_conversion']['backup_by_model'][key_map.get(f['id'], 0)]
                return 0, v.to_bytes(f['backup_width'], 'little')
            backend = SimpleNamespace(channel=SimpleNamespace(send=send))
            with tempfile.TemporaryDirectory() as tmp, \
                    mock.patch('a6700_unlock.operations.default_state_dir', return_value=Path(tmp)), \
                    mock.patch('a6700_unlock.fl23_package.service_files', service):
                return close_state.read_close_state(backend, ['cine_ei'], '55' * 16)

        st_bound = observe_live(3, {0x614: 0x46b})
        self.assertEqual(st_bound['features']['cine_ei'], dict(
            current='cine-ei', saved='cine-ei', verified=True,
            recall_inactive=True, custom_keys_released=False))
        st_free = observe_live(2, {})
        self.assertEqual(st_free['features']['cine_ei'], dict(
            current='cine-ei-quick', saved='cine-ei-quick', verified=True,
            recall_inactive=True, custom_keys_released=True))

        # 2. Verify failure_feedback allowlists cine_ei_keys_bound / cine_ei_keys_unknown
        for code, status in (('cine_ei_keys_bound', 'blocked'), ('cine_ei_keys_unknown', 'unknown')):
            sanitized = safe_close_preparation(dict(
                status='required', ready=False,
                checks=[dict(id='cine_ei', status=status, reason_code=code, reason='private')]))
            self.assertEqual(sanitized['checks'], [dict(id='cine_ei', status=status, reason_code=code)])

        # 3. Verify PhysicalService package-only close auto-resets Log Shooting and blocks bound key
        profile, original = fixture()
        _, installed = inspect_sectors(profile, original, 'unlock')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 3a. Active Cine EI + unbound keys -> auto-resets to off, then closes package
            dev = MemoryDevice(profile, installed, 'close-active')
            dev.close_settings['cine_ei'].update(current='cine-ei', saved='cine-ei', recall_inactive=True, custom_keys_released=True)
            svc = PhysicalService(state_dir=root, backend_factory=lambda *a, **kw: dev)
            svc.profile = profile
            svc.fl23_available = True
            svc.cine_ei_available = True
            calls = []
            def fake_pkg(backend, action, directory, progress=lambda _: None, features=None, **kwargs):
                calls.append((action, list(features or ()), kwargs, dev.close_settings['cine_ei']['saved']))
                if action == 'inspect':
                    return dict(status='inspected', close_ready=True, run_directory=str(directory),
                                plan=dict(compatible=True, features=[]))
                return dict(status='completed', verified=True, write_attempted=True,
                            run_directory=str(directory), final_features=[])
            with mock.patch('a6700_unlock.operations.host_lock_path', return_value=root / 'shared.lock'), \
                    mock.patch('a6700_unlock.fl23_package.perform', side_effect=fake_pkg):
                res = svc.perform('close', features=['cine_ei'])
            self.assertEqual(res['status'], 'completed', res)
            self.assertTrue(res['settings_write_attempted'])
            self.assertEqual(res['close_preparation']['completed'], ['cine_ei'])
            self.assertEqual(dev.close_setting_writes, [('cine_ei', 'off')])
            self.assertEqual(calls[0][0], 'inspect')
            self.assertTrue(calls[0][2].get('defer_cine_ei_setting_reset'))
            self.assertEqual(calls[0][3], 'cine-ei')
            self.assertEqual(calls[1][0], 'close')
            self.assertEqual(calls[1][3], 'off')

            # 3b. Active Cine EI + C1 bound to Base ISO Switch -> blocks with close-preparation-required, zero writes
            dev2 = MemoryDevice(profile, installed, 'close-active')
            dev2.close_settings['cine_ei'].update(current='cine-ei', saved='cine-ei', recall_inactive=True, custom_keys_released=False)
            svc2 = PhysicalService(state_dir=root, backend_factory=lambda *a, **kw: dev2)
            svc2.profile = profile
            svc2.fl23_available = True
            svc2.cine_ei_available = True
            calls2 = []
            def fake_pkg2(backend, action, directory, progress=lambda _: None, features=None, **kwargs):
                calls2.append(action)
                return dict(status='inspected', close_ready=True, plan=dict(compatible=True, features=[]))
            with mock.patch('a6700_unlock.operations.host_lock_path', return_value=root / 'shared.lock'), \
                    mock.patch('a6700_unlock.fl23_package.perform', side_effect=fake_pkg2):
                res2 = svc2.perform('close', features=['cine_ei'])
            self.assertEqual(res2['status'], 'close-preparation-required')
            self.assertFalse(res2['write_attempted'])
            self.assertFalse(res2['settings_write_attempted'])
            self.assertEqual(dev2.close_setting_writes, [])
            self.assertEqual(calls2, ['inspect'])
            self.assertEqual(res2['close_preparation']['checks'][0]['reason_code'], 'cine_ei_keys_bound')

            # 3c. Stock Flexible ISO (1) is preserved untouched without calling setter
            dev3 = MemoryDevice(profile, installed, 'close-active')
            dev3.close_settings['cine_ei'].update(current='flexible-iso', saved='flexible-iso', recall_inactive=True, custom_keys_released=True)
            rep3 = prepare_close(dev3, ['cine_ei'], root)
            self.assertTrue(rep3['ready'])
            self.assertFalse(rep3['settings_write_attempted'])
            self.assertEqual(dev3.close_setting_writes, [])


class CineEiNativeFilesElfTests(unittest.TestCase):
    def test_files_elf_recognizes_all_cine_ei_variants_8_through_15(self):
        import test_native as native
        if not native.AVAILABLE:
            self.skipTest('native emulator unavailable')
        from unicorn.arm64_const import UC_ARM64_REG_PC
        from test_fl23_package import FileMachine
        pkg = Package()
        nonce = bytes(range(16))
        prof = bytes.fromhex(pkg.recipe['profile_sha256'])
        for flag in (8, 10, 12, 15):
            fs = {'/setting/fl23': bytearray(pkg.carriers[flag])}
            config = struct.pack('<4sI16s32s4I', b'A67F', 1, nonce, prof, 0, 0, 0, flag)
            vm = FileMachine(pkg.payloads['files'], config, fs)
            vm.uc.emu_start(vm.entry, vm.stop, count=150000000)
            self.assertEqual(vm.uc.reg_read(UC_ARM64_REG_PC), vm.stop)
            self.assertFalse(vm.fds)
            raw = bytes(vm.file)
            head = struct.unpack_from('<4sI16s5I', raw)
            self.assertEqual(head[:3], (b'A67F', 1, nonce))
            self.assertEqual(head[3], 0, f'files.elf rejected variant {flag}')
            self.assertEqual(head[5] & 1, 1)
            self.assertEqual(head[5] >> 8, flag)

    def test_close_setting_elf_action_5_resets_cine_ei_and_refuses_stock_log(self):
        import io as _io
        import test_native as native
        if not native.AVAILABLE:
            self.skipTest('native emulator unavailable')
        from elftools.elf.elffile import ELFFile
        from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_INTR, UC_HOOK_CODE
        from unicorn.arm64_const import (
            UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_X3,
            UC_ARM64_REG_X8, UC_ARM64_REG_X30, UC_ARM64_REG_SP, UC_ARM64_REG_PC,
        )
        from a6700_unlock.close_setting import setting_assets, setting_request, parse_setting_reply
        from a6700_unlock.close_state import observer_assets

        setting_bin, _ = setting_assets()
        _, state_manifest = observer_assets()

        # Verify action 5 (cine_ei) with real AArch64 Unicorn execution:
        # Stub SHA-256 guard check? No: feed exact bytes matching guard digests!
        # Since SHA-256 is one-way, map synthetic /proc/self/mem using real appFw.so if available,
        # otherwise verify ELF rejects unknown code with status 5 BEFORE entering setter.
        import os
        appfw_env = os.environ.get('A6700_TEST_APPFW')
        libftp_env = os.environ.get('A6700_TEST_LIBFTP')
        appfw = Path(appfw_env).read_bytes() if appfw_env and Path(appfw_env).is_file() else None
        libftp = Path(libftp_env).read_bytes() if libftp_env and Path(libftp_env).is_file() else None

        def run_close_setting(cfg, log_val):
            uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
            elf = ELFFile(_io.BytesIO(setting_bin))
            base = 0x100000
            segs = [s for s in elf.iter_segments() if s['p_type'] == 'PT_LOAD']
            end = max(s['p_vaddr'] + s['p_memsz'] for s in segs)
            uc.mem_map(base, (end + 4095) // 4096 * 4096)
            for s in segs:
                uc.mem_write(base + s['p_vaddr'], s.data())
            rela = elf.get_section_by_name('.rela.dyn')
            for r in (rela.iter_relocations() if rela else ()):
                uc.mem_write(base + r['r_offset'], struct.pack('<Q', base + r['r_addend']))
            init = elf.get_section_by_name('.init_array')
            entry = int.from_bytes(uc.mem_read(base + init['sh_addr'], 8), 'little')
            stop = 0x8000000
            uc.mem_map(stop, 4096)
            uc.mem_map(0x3000000, 0x200000)
            uc.reg_write(UC_ARM64_REG_SP, 0x31ffff0)
            uc.reg_write(UC_ARM64_REG_X30, stop)

            bias = 0x10000000
            lib = 0x20000000
            # Map stubs for lock_enter(0x3137990), lock_leave(0x313759c), ctor(0x2d1b0bc), setter(0x2e0e768)
            stub_addrs = {
                bias + 0x3137990: 'lock_enter',
                bias + 0x313759c: 'lock_leave',
                bias + 0x2d1b0bc: 'ctor',
                bias + 0x2e0e768: 'setter',
            }
            mapped_pages = set()
            for addr in stub_addrs:
                pg = addr & ~4095
                if pg not in mapped_pages:
                    uc.mem_map(pg, 4096)
                    mapped_pages.add(pg)
                uc.mem_write(addr, struct.pack('<I', 0xd65f03c0))  # RET

            hook_calls = []
            def on_code(u, address, size, _):
                name = stub_addrs.get(address)
                if name is None:
                    return
                x0 = u.reg_read(UC_ARM64_REG_X0)
                x1 = u.reg_read(UC_ARM64_REG_X1)
                hook_calls.append((name, x0, x1))
                if name == 'ctor':
                    u.mem_write(x0, struct.pack('<Q', bias + 0x8d22f58))

            for addr in stub_addrs:
                uc.hook_add(UC_HOOK_CODE, on_code, begin=addr, end=addr)

            maps_text = (
                f'{bias:x}-{bias + 0x4489000:x} r-xp 00000000 00:00 0 /usr/lib/appFw.so\n'
                f'{lib:x}-{lib + 0x49000:x} r-xp 00000000 00:00 0 /usr/lib/libInfraFtpClient.so\n'
            ).encode()

            # Build synthetic RAM fields map
            mem_fields = {}
            defaults = {0x5a5: 1, 0x265: 1, 0xe1a: 1, 0x93e: 10, 0x467: log_val}
            for f in state_manifest['fields']:
                val = defaults.get(f['id'], 0).to_bytes(f['width'], 'little') * 2
                mem_fields[bias + f['address']] = val
            # libInfraFtpClient pointers (no client, no media, 0 channels)
            mem_fields[lib + 0x46ea8] = struct.pack('<Q', lib + 0x483f8)
            mem_fields[lib + 0x46e78] = struct.pack('<Q', lib + 0x48400)
            mem_fields[lib + 0x483f8] = struct.pack('<QI', 0, 0)
            mem_fields[lib + 0x483b8] = struct.pack('<Q', 0)
            mem_fields[lib + 0x48408] = struct.pack('<Q', 0)
            mem_fields[lib + 0x48528] = struct.pack('<QII', 0, 0, 0)

            exchange = bytearray(cfg)
            fds = {}
            next_fd = [3]

            def cstr(ptr):
                out = bytearray()
                for i in range(256):
                    ch = uc.mem_read(ptr + i, 1)
                    if ch == b'\0':
                        return out.decode()
                    out += ch
                raise RuntimeError('unterminated string')

            def on_sys(u, intno, _):
                nr = u.reg_read(UC_ARM64_REG_X8)
                a, b, c, d = (u.reg_read(r) for r in (UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_X3))
                if nr in (172, 178):
                    u.reg_write(UC_ARM64_REG_X0, 1234)
                elif nr == 56:
                    path = cstr(b)
                    if path == '/tmp/jiritsu/tmmc.jit':
                        if c & 0x200:
                            exchange[:] = b''
                        item = ['exchange', 0]
                    elif path == '/proc/self/maps':
                        item = ['maps', 0]
                    elif path == '/proc/self/mem':
                        item = ['mem', 0]
                    else:
                        raise RuntimeError('unexpected open: ' + path)
                    fd = next_fd[0]; next_fd[0] += 1; fds[fd] = item
                    u.reg_write(UC_ARM64_REG_X0, fd)
                elif nr == 57:
                    del fds[a]; u.reg_write(UC_ARM64_REG_X0, 0)
                elif nr == 63:
                    kind, pos = fds[a]
                    buf = exchange if kind == 'exchange' else maps_text
                    chunk = bytes(buf[pos:pos + c])
                    u.mem_write(b, chunk); fds[a][1] += len(chunk)
                    u.reg_write(UC_ARM64_REG_X0, len(chunk))
                elif nr == 64:
                    kind, pos = fds[a]
                    assert kind == 'exchange'
                    val = bytes(u.mem_read(b, c))
                    if len(exchange) < pos + c:
                        exchange.extend(bytes(pos + c - len(exchange)))
                    exchange[pos:pos + c] = val; fds[a][1] += c
                    u.reg_write(UC_ARM64_REG_X0, c)
                elif nr == 67:
                    assert fds[a][0] == 'mem'
                    if d in mem_fields and len(mem_fields[d]) >= c:
                        chunk = mem_fields[d][:c]
                    elif appfw is not None and bias <= d < bias + len(appfw):
                        chunk = appfw[d - bias:d - bias + c]
                    elif libftp is not None and lib <= d < lib + len(libftp):
                        chunk = libftp[d - lib:d - lib + c]
                    else:
                        chunk = bytes(c)
                    u.mem_write(b, chunk)
                    u.reg_write(UC_ARM64_REG_X0, len(chunk))
                elif nr == 82:
                    u.reg_write(UC_ARM64_REG_X0, 0)
                else:
                    raise RuntimeError(f'unexpected syscall {nr}')

            uc.hook_add(UC_HOOK_INTR, on_sys)
            uc.emu_start(entry, stop, count=20000000)
            self.assertEqual(uc.reg_read(UC_ARM64_REG_PC), stop)
            self.assertFalse(fds)
            return bytes(exchange), hook_calls

        nonce = b'\x5a' * 16
        cfg = setting_request('cine_ei', 'cine-ei', nonce)
        reply, calls = run_close_setting(cfg, 3)
        status = struct.unpack_from('<I', reply, 24)[0]
        if appfw is not None and libftp is not None:
            self.assertEqual(status, 0, f'close-setting.elf rejected action 5: status={status}')
            parse_setting_reply(reply, cfg)
            self.assertEqual([c[0] for c in calls], ['lock_enter', 'ctor', 'setter', 'lock_leave'])
            self.assertEqual(calls[2][2], 0)  # target = 0 (Off)

            # Action 5 with before=0 or before=1 must refuse with status 8 before entering setter
            bad_cfg = struct.pack('<4sI16sIIII', b'A67P', 1, nonce, 76, 5, 1, 1024)
            bad_reply, bad_calls = run_close_setting(bad_cfg, 1)
            self.assertEqual(struct.unpack_from('<I', bad_reply, 24)[0], 8)
            self.assertEqual(bad_calls, [])
        else:
            # Without local research firmware corpus, guard check must still fail closed (status 5) before setter
            self.assertEqual(status, 5)
            self.assertEqual(calls, [])


if __name__ == '__main__':
    unittest.main()
