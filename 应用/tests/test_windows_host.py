"""Windows host boundaries. Temporary records and fake DLL only; no USB access."""
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from a6700_unlock.host_io import open_exclusive
from a6700_unlock import operations


class WindowsHostTests(unittest.TestCase):
    def test_exclusive_records_are_byte_exact_and_never_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'前态记录.dat'
            data = bytes(range(256))*4
            with os.fdopen(open_exclusive(path), 'wb') as out:
                out.write(data); out.flush(); os.fsync(out.fileno())
            self.assertEqual(path.read_bytes(), data)
            with self.assertRaises(FileExistsError):
                open_exclusive(path)
            self.assertEqual(path.read_bytes(), data)

    def test_localappdata_redirect_keeps_same_host_lock_across_state_directories(self):
        with tempfile.TemporaryDirectory() as folder, patch('sys.platform', 'win32'), \
                patch.dict(os.environ, LOCALAPPDATA=folder):
            self.assertEqual(operations.default_state_dir(), Path(folder)/'a6700-unlock')
            self.assertEqual(operations.host_lock_path(), Path(folder)/'sony-a6700-ftp/.assistant.lock')

    @unittest.skipUnless(importlib.util.find_spec('usb'), 'PyUSB required')
    def test_windows_dll_loader_does_not_enumerate_or_fall_back_to_mac_paths(self):
        from a6700_unlock.usb import legacy
        with tempfile.TemporaryDirectory() as folder:
            library = Path(folder)/'libusb-1.0.dll'; library.write_bytes(b'synthetic')
            fake = SimpleNamespace(get_library_path=lambda: str(library))
            with patch('sys.platform', 'win32'), patch.dict(sys.modules, libusb_package=fake), \
                 patch('a6700_unlock.bundled.resource', return_value=None), \
                 patch.object(legacy.usb.core, 'find', side_effect=AssertionError('USB enumeration')), \
                 patch.object(legacy.libusb1, 'get_backend', side_effect=AssertionError('USB context')):
                self.assertEqual(legacy.libusb_library_path(), str(library))
                library.unlink()
                with self.assertRaisesRegex(legacy.ProbeError, 'DLL'):
                    legacy.libusb_library_path()

    def test_libwdi_binary_and_source_match_reviewed_pins(self):
        import hashlib,json
        root=Path(__file__).resolve().parents[1]
        pin=json.loads((root/'desktop/runtime-dependencies.json').read_text(encoding='utf-8'))['libwdi']
        self.assertEqual(hashlib.sha256((root/'desktop/windows/driver/wdi-simple.exe').read_bytes()).hexdigest(),pin['binary_sha256'])
        source=root/'desktop/windows/driver/libwdi-1.5.0.tar.gz'
        # The source ZIP intentionally carries build instructions and hashes;
        # the corresponding source archive is added to binary deliveries.
        if source.exists():
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),pin['source_sha256'])

    def test_windows_packaging_collects_stdlib_and_signature_dependencies(self):
        root = Path(__file__).resolve().parents[1]
        script = (root/'scripts/build_windows_app.py').read_text(encoding='utf-8')
        self.assertIn("'--hidden-import','plistlib'", script)
        self.assertIn("默认音频", script)
        for mod in ('audio_market', 'market_views'):
            self.assertIn(f"'--hidden-import','{mod}'", script)
        for package in ('cryptography', 'cffi', 'pycparser'):
            self.assertIn(f"'--collect-all','{package}'", script)

    def test_windows_bundled_default_wavs_and_smoke_contract(self):
        root = Path(__file__).resolve().parents[1]
        wav_dir = root/'desktop/macos/默认音频'
        for name in ('coin.wav', 'slap.wav', 'duck.wav', 'beep.wav'):
            self.assertTrue((wav_dir/name).is_file(), name)
        smoke_text = (root/'desktop/windows/smoke.py').read_text(encoding='utf-8')
        self.assertIn('feature-status-right-aligned-and-market-button-left', smoke_text)
        self.assertIn('custom-shutter-sound-market-seven-defaults-trim-dedup-and-demo-install', smoke_text)

    def test_failed_record_flush_blocks_writer_after_directory_setup(self):
        from test_operations import sparse_fixture, Backend
        profile, sectors = sparse_fixture()
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder); backend = Backend(sectors, directory)
            calls = []
            real = operations.save_json
            def save(path, value):
                calls.append(Path(path).name)
                if Path(path).name == 'write-intent.json':
                    raise OSError('synthetic persistent storage failure')
                return real(path, value)
            with patch.object(operations, 'host_lock_path', return_value=directory/'host.lock'), \
                 patch.object(operations, 'save_json', side_effect=save):
                result = operations.execute(profile, backend, 'unlock', directory)
            self.assertIn('write-intent.json', calls)
            self.assertEqual(backend.writes, 0)
            self.assertFalse(result['write_attempted'])
            self.assertEqual(result['status'], 'error')

    def test_doctor_accepts_win32_platform(self):
        from a6700_unlock.doctor import diagnose
        from a6700_unlock.catalog import load_catalog
        from a6700_unlock.device_profile import load_device_profile
        import a6700_unlock.usb.legacy
        profile = load_device_profile(load_catalog())
        with patch('a6700_unlock.doctor.sys.platform', 'win32'), \
             patch('a6700_unlock.doctor.find_spec', return_value=object()), \
             patch('a6700_unlock.usb.legacy.check_libusb_library', return_value=True):
            report = diagnose(profile)
        plat = next(item for item in report['checks'] if item['id'] == 'platform')
        self.assertTrue(plat['ok'], plat)
        self.assertTrue(report['ready'], report)

    def test_mkdir_private_omits_0700_on_windows_to_preserve_user_acl_inheritance(self):
        from a6700_unlock import host_io
        calls = []
        class _FakePath:
            def __init__(self, name):
                self.name = name
            def mkdir(self, mode=0o777, parents=False, exist_ok=False):
                calls.append((self.name, mode, parents, exist_ok))
        with patch.object(host_io.os, 'name', 'nt'), patch.object(host_io, 'Path', return_value=_FakePath('win-dir')):
            host_io.mkdir_private('/tmp/win-dir', parents=True, exist_ok=True)
        self.assertEqual(calls, [('win-dir', 0o777, True, True)])
        calls.clear()
        with patch.object(host_io.os, 'name', 'posix'), patch.object(host_io, 'Path', return_value=_FakePath('posix-dir')):
            host_io.mkdir_private('/tmp/posix-dir')
        self.assertEqual(calls, [('posix-dir', 0o700, False, False)])

    def test_windows_audio_staging_falls_back_when_legacy_elevated_dir_denies_write(self):
        from a6700_unlock.desktop.update_service import DesktopUpdateService
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            locked = base / 'a6700-unlock' / 'audio-candidates'
            locked.mkdir(parents=True)
            dummy_transport = SimpleNamespace()
            with patch('sys.platform', 'win32'), \
                 patch.dict(os.environ, LOCALAPPDATA=str(base)), \
                 patch('a6700_unlock.desktop.update_service.is_directory_writable',
                       side_effect=lambda p: Path(p) != locked):
                service = DesktopUpdateService(state_dir=None, trusted_keys={}, transport=dummy_transport)
            self.assertEqual(service.audio_root, base / 'Powerful6700' / 'audio-staging')
            self.assertEqual(service.audio_candidates, base / 'Powerful6700' / 'audio-staging' / 'audio-candidates')
            self.assertEqual(service.audio_import_plans, base / 'Powerful6700' / 'audio-staging' / 'audio-import-plans')
            self.assertEqual(service.audio_import_confirmations, base / 'Powerful6700' / 'audio-staging' / 'audio-import-confirmations')
            # When all primary dirs are writable, stay on the default state dir.
            with patch('sys.platform', 'win32'), \
                 patch.dict(os.environ, LOCALAPPDATA=str(base)), \
                 patch('a6700_unlock.desktop.update_service.is_directory_writable', return_value=True):
                writable_service = DesktopUpdateService(state_dir=None, trusted_keys={}, transport=dummy_transport)
            self.assertEqual(writable_service.audio_root, base / 'a6700-unlock')

    def test_windows_package_installation_journal_falls_back_and_guards_both_locations(self):
        from a6700_unlock import package_installation
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            primary_lock = base / 'sony-a6700-ftp' / '.assistant.lock'
            primary_journal = base / 'sony-a6700-ftp' / 'package-installations'
            fallback_journal = base / 'Powerful6700' / 'package-installations'
            primary_journal.mkdir(parents=True)
            with patch('sys.platform', 'win32'), \
                 patch.dict(os.environ, LOCALAPPDATA=str(base)), \
                 patch.object(operations, 'host_lock_path', return_value=primary_lock), \
                 patch.object(operations.host_io, 'is_directory_writable',
                              side_effect=lambda p: Path(p) != primary_journal):
                run = package_installation.create_installation_journal(
                    {'schema': 'test'}, 'a' * 64, {'part': b'before'})
                self.assertEqual(run.parent, fallback_journal)
                # Unclosed transaction in fallback MUST still block new writes.
                with self.assertRaises(package_installation.InstallationPlanError):
                    package_installation.guard_pending_package_installation()
                # Closing fallback journal restores normal operation.
                operations.save_json(run / 'result.json', {'status': 'verified', 'plan_sha256': 'a' * 64})
                package_installation.guard_pending_package_installation()


if __name__ == '__main__':
    unittest.main()
